"""Backed-up projects, persistent undo, typed interchange, and safe builds."""

import base64
from bisect import bisect_right
from contextlib import contextmanager, suppress
import csv
import hashlib
import io
from itertools import accumulate
import json
import os
from pathlib import Path
import tempfile
import uuid

from .rom import RomError, RomImage
from . import patches
from .validation import reuse_rom_proofs
from .word_scan import reuse_word_scans


def atomic_write(path, data, *, replace=False):
    path = Path(path)
    if path.is_symlink():
        raise RomError("Output cannot be a symbolic link")
    path = path.resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".gba-", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        if replace:
            os.replace(temporary, path)
        elif os.name == "nt":
            # Windows rename refuses existing destinations, including concurrent creations.
            os.rename(temporary, path)
        else:
            # A hard link installs the complete file without overwriting an existing one.
            os.link(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return path


def _json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


MAX_JOURNAL_BYTES = 128 * 1024 * 1024
RANGE_FIELDS = ("allocations_before", "allocations_after", "recycled_before", "recycled_after")


def journal_entry(manifest, entry):
    """Resolve shared range snapshots without changing the transaction."""
    if manifest["format"] == 1:
        return entry
    snapshots = manifest.get("range_snapshots")
    if manifest["format"] != 2 or not isinstance(snapshots, list):
        raise RomError("Unsupported project journal format or snapshots")
    result = dict(entry)
    for field in RANGE_FIELDS:
        value = result.get(field, [])
        if not isinstance(value, list):
            if type(value) is not int or not 0 <= value < len(snapshots) or not isinstance(snapshots[value], list):
                raise RomError("Invalid project journal snapshot reference")
            result[field] = snapshots[value]
    return result


def encode_journal(manifest):
    """Store repeated range lists once, retaining the transaction and redo order."""
    compact = dict(manifest)
    snapshots = []
    indexes = {}
    for section in ("history", "future"):
        entries = []
        for raw in manifest.get(section, []):
            entry = dict(journal_entry(manifest, raw))
            for field in RANGE_FIELDS:
                ranges = entry.get(field, [])
                if len(ranges) < 2:
                    continue
                key = tuple(map(tuple, ranges))
                if key not in indexes:
                    indexes[key] = len(snapshots)
                    snapshots.append(ranges)
                entry[field] = indexes[key]
            entries.append(entry)
        compact[section] = entries
    compact.pop("range_snapshots", None)
    compact["format"] = 2 if snapshots else 1
    if snapshots:
        compact["range_snapshots"] = snapshots
    data = (json.dumps(compact, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
    if len(data) > MAX_JOURNAL_BYTES:
        raise RomError("Project journal is too large")
    return data


def _read_journal(path):
    with path.open("rb") as stream:
        data = stream.read(MAX_JOURNAL_BYTES + 1)
        if len(data) > MAX_JOURNAL_BYTES:
            raise RomError("Project journal is too large")
        return data


@contextmanager
def _save_lock(directory):
    # A stable file lets OS locks survive manifest replacement and release on process exit.
    with (directory / ".project.lock").open("a+b") as stream:
        try:
            if os.name == "nt":
                import msvcrt
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise RomError("Another editor is saving this project; retry after it finishes") from error
        yield


class Project:
    def __init__(self, directory, rom, source_path):
        from .adapters import detect_adapter
        self.directory = Path(directory).resolve()
        self._journal_digest = None
        self.source_path = Path(source_path).resolve()
        self.rom = rom
        self.adapter = detect_adapter(rom)
        self.free_space_evidence = []
        from .resource_manager import ResourceManager
        self.resources = ResourceManager(rom, self.adapter)
        from .cries import CryManager
        self.cries = CryManager(rom, self.adapter)
        self.item_addition = None
        self.move_addition = None
        self.species_addition = None
        self.ability_addition = None
        self.egg_expansion = None
        self.space_recovery = None
        self.native_move_traits = None
        self.species_native_limits = None
        self.wild_encounters = None
        from .item_addition import ItemAddition, VERIFIED_SHA256
        if getattr(self.adapter, "id", None) == "ultimate-emerald-55" and rom.sha256 == VERIFIED_SHA256:
            rom.authorize(0xBD, 0xBE, "GBA cartridge header checksum")
            self.item_addition = ItemAddition(rom, self.adapter)
            from .native_item_icon_bounds import authorize as authorize_item_icon_bounds
            authorize_item_icon_bounds(rom)
            from .native_compact_item_save import authorize as authorize_compact_item_save
            authorize_compact_item_save(rom)
            from .move_addition import MoveAddition
            self.move_addition = self.adapter.move_addition = MoveAddition(rom, self.adapter)
            from .species_addition import SpeciesAddition
            self.species_addition = self.adapter.species_addition = SpeciesAddition(rom, self.adapter)
            from .ability_addition import AbilityAddition
            self.ability_addition = self.adapter.ability_addition = AbilityAddition(rom, self.adapter)
            from .egg_expansion import EggExpansion
            self.egg_expansion = self.adapter.egg_expansion = EggExpansion(rom)
            from .space_recovery import SourceSpaceRecovery
            self.space_recovery = self.adapter.space_recovery = SourceSpaceRecovery(rom, self.adapter, self.resources)
            for manager in (self.species_addition, self.move_addition, self.ability_addition,
                            self.item_addition, self.egg_expansion):
                manager.space_recovery = self.space_recovery
            # Capacity-era writes must be authorized before journal replay.
            from .capacity import authorize_regions
            authorize_regions(rom)
            from .native_move_traits import NativeMoveTraits
            self.native_move_traits = self.adapter.native_move_traits = NativeMoveTraits(rom)
            from .species_native_limits import SpeciesNativeLimits
            self.species_native_limits = SpeciesNativeLimits(rom)
            from .wild_encounters import WildEncounters
            self.wild_encounters = WildEncounters(rom, self.adapter)
            from .native_trainer_integrity import authorize as authorize_trainer_integrity
            authorize_trainer_integrity(rom)
            from .native_teaching_bounds import authorize as authorize_teaching_bounds
            authorize_teaching_bounds(rom)
            from .greavard_night import authorize
            authorize(rom)
            from .evolution_items import authorize
            authorize(rom)
            from .native_artisan_tea import authorize
            authorize(rom)
            from .native_rare_evolution_forms import authorize
            authorize(rom)
            from .static_icons import authorize
            authorize(rom)
            from .legacy_static_icon_compaction import authorize
            authorize(rom)
            from .legacy_static_icon_compaction2 import authorize
            authorize(rom)
            from .legacy_static_icon_compaction3 import authorize
            authorize(rom)
            from .legacy_static_icon_compaction4 import authorize
            authorize(rom)
            from .legacy_static_icon_compaction5 import authorize
            authorize(rom)
            from .legacy_static_icon_compaction6 import authorize
            authorize(rom)
            from .legacy_icon_padding_recovery6 import authorize
            authorize(rom)
            from .legacy_icon_padding_recovery import authorize
            authorize(rom)
            from .default_instrument_pcm_recovery import authorize
            authorize(rom)
            from .default_instrument_pcm_recovery2 import authorize
            authorize(rom)
            from .default_instrument_pcm_recovery3 import authorize
            authorize(rom)
            from .lossless_sprite_tail_batch import authorize
            authorize(rom, self.resources)
            from .compressed_static_icons import authorize
            authorize(rom)
            from .teaching_extra import authorize
            authorize(rom)
            from .armor_tail import authorize
            authorize(rom)
            from .rocky_payload import authorize
            authorize(rom)
            from .lingering_aroma import authorize
            authorize(rom)
            from .thermal_exchange import authorize
            authorize(rom)
            from .seed_sower import authorize
            authorize(rom)
            from .well_baked_body import authorize
            authorize(rom)
            from .good_as_gold import authorize
            authorize(rom)
            from .guard_dog import authorize
            authorize(rom)
            from .wind_abilities import authorize
            authorize(rom)
            from .native_stat_abilities import authorize
            authorize(rom)
            from .native_ally_abilities import authorize
            authorize(rom)
            from .native_supersweet_syrup import authorize
            authorize(rom)
            from .native_premium_grade import authorize
            authorize(rom)
            from .native_reuse_abilities import authorize
            authorize(rom)
            from .ability_shield import authorize
            authorize(rom)
            from .native_ability_restrictions import authorize
            authorize(rom)
            from .poison_puppeteer import authorize
            authorize(rom)
            from .native_tidy_up import authorize
            authorize(rom)
            from .native_doodle import authorize
            authorize(rom)
            from .native_voice_noise import authorize
            authorize(rom)
            from .native_dragon_cheer import authorize
            authorize(rom)
            from .aura_guard import authorize
            authorize(rom)
            from .purifying_salt_status import authorize, sleep_authorize
            authorize(rom)
            sleep_authorize(rom)
            from .native_shell_bell_heal_block import authorize
            authorize(rom)
            from .dragonize import authorize
            authorize(rom)
            from .gimmighoul_evolution import authorize
            authorize(rom)
            from .native_gimmighoul_coin_cap import authorize
            authorize(rom)
            from .native_primeape_evolution import authorize
            authorize(rom)
            from .native_walking_evolution import authorize
            authorize(rom)
            from .native_bisharp_evolution import authorize
            authorize(rom)
            from .native_basculin_evolution import authorize
            authorize(rom)
            from .coin_shop import authorize
            authorize(rom)
            from .native_temper_flare import authorize
            authorize(rom)
            from .native_hard_press import authorize
            authorize(rom)
            from .native_psyblade import authorize
            authorize(rom)
            from .native_electro_shot import authorize
            authorize(rom)
            from .native_hydro_steam import authorize
            authorize(rom)
            from .mochi import authorize
            authorize(rom)
            from .fresh_mochi import authorize
            authorize(rom)
            from .covert_cloak import authorize
            authorize(rom)
            from .clear_amulet import authorize
            authorize(rom)
            from .loaded_dice import authorize
            authorize(rom)
            from .punching_glove import authorize
            authorize(rom)
            from .loaded_dice_special import authorize
            authorize(rom)
            from .native_population_bomb import authorize
            authorize(rom)
            from .native_guard_reactions import authorize
            authorize(rom)
            from .battle_party_tail import authorize
            authorize(rom)
            from .native_syrup_bomb_storage import authorize
            authorize(rom)
            from .native_last_respects import authorize
            authorize(rom)
            from .native_rage_fist import authorize
            authorize(rom)
            from .native_glaive_rush import authorize
            authorize(rom)
            from .native_snowscape import authorize
            authorize(rom)
            from .native_chilly_reception import authorize
            authorize(rom)
            from .native_salt_cure import authorize
            authorize(rom)
            from .native_syrup_bomb import authorize
            authorize(rom)
            from .native_dynamax_power import authorize
            authorize(rom)
            from .native_shed_tail import authorize
            authorize(rom)
            from .native_revival_blessing import authorize
            authorize(rom)
            from .native_healing_moves import authorize
            authorize(rom)
            from .native_paradox_abilities import authorize
            authorize(rom)
            from .native_paradox_entry import authorize
            authorize(rom)
            from .native_booster_protection import authorize
            authorize(rom)
            from .native_fling_power import authorize
            authorize(rom)
            from .native_screen_break import authorize
            authorize(rom)
            from .native_tauros_form import authorize
            authorize(rom)
            from .native_daycare_form_inheritance import authorize
            authorize(rom)
            from .native_ogerpon_masks import authorize
            authorize(rom)
            from .native_ogerpon_mask_art import authorize
            authorize(rom)
            from .native_ogerpon_mask_summary import authorize
            authorize(rom)
            from .native_oinkologne_visuals import authorize
            authorize(rom)
            from .native_box_form_icons import authorize
            authorize(rom)
            from .native_pc_form_portraits import authorize
            authorize(rom)
            from .native_saved_form_box_icons import authorize
            authorize(rom)
            from .native_saved_form_party_icons import authorize
            authorize(rom)
            from .native_party_icon_motion import authorize
            authorize(rom)
            from .native_partner_light_ball import authorize
            authorize(rom)
            from .native_ivy_cudgel_transform import authorize
            authorize(rom)
            from .native_ogerpon_power import authorize
            authorize(rom)
            from .native_ogerpon_mask_pickup import authorize
            authorize(rom)
            from .native_special_item_pickup import authorize
            authorize(rom)
            from .native_kubfu_encounter import authorize
            authorize(rom)
            from .native_gimmighoul_chest import authorize
            authorize(rom)
            from .native_gimmighoul_chest_sites import authorize
            authorize(rom)
            from .native_paradox_encounters import authorize
            authorize(rom)
            from .native_bloodmoon_encounter import authorize
            authorize(rom)
            from .native_paldean_wooper import authorize
            authorize(rom)
            from .native_paldean_wooper_summary import authorize
            authorize(rom)
            from .native_ogerpon_summary_profile import authorize
            authorize(rom)
            from .native_bloodmoon_ability_items import authorize
            authorize(rom)
            from .native_bloodmoon_ev import authorize
            authorize(rom)
            from .native_bloodmoon_rewards import authorize
            authorize(rom)
            from .native_dex_encounters import authorize
            authorize(rom)
            from .native_dlc_end_encounters import authorize
            authorize(rom)
            from .native_dlc_evolution_sites import authorize
            authorize(rom)
            from .native_charcadet_trade import authorize
            authorize(rom)
            from .native_master_ball import authorize
            authorize(rom)
            from .native_tera_shift import authorize
            authorize(rom)
            from .native_tera_shell import authorize
            authorize(rom)
            from .native_tera_blast_category import authorize
            authorize(rom)
            from .native_terastal import authorize_bundle
            authorize_bundle(rom)
            from .native_bag_quantity import authorize
            authorize(rom)
            from .native_berry_tags import authorize
            authorize(rom)
            from .native_next102_items import authorize
            authorize(rom)
            from .native_terastal_mask import authorize
            authorize(rom)
            from .native_paldea_starters import authorize
            authorize(rom)
            from .native_booster_recovery import authorize
            authorize(rom)
            from .native_griseous_core import authorize
            authorize(rom)
            from .native_booster_pickup import authorize
            authorize(rom)
            from .native_stat_copy import authorize
            authorize(rom)
            from .native_mirror_herb_learning import authorize
            authorize(rom)
            from .native_cud_chew import authorize
            authorize(rom)
            from .native_supreme_overlord import authorize
            authorize(rom)
            from .native_commander import authorize
            authorize(rom)
            from .native_commander_targets import authorize
            authorize(rom)
            from .native_commander_bypass import authorize
            authorize(rom)
            from .native_zero_to_hero import authorize
            authorize(rom)
            from .native_oinkologne_form import authorize
            authorize(rom)
            from .native_squawkabilly_plumage import authorize
            authorize(rom)
            from .native_transform_level_stats import authorize
            authorize(rom)
            from .native_gen9_battle_weights import authorize
            authorize(rom)
            from .native_weight_modifiers import authorize
            authorize(rom)
            from .champions_milk_drink import authorize
            authorize(rom)
            from .native_tandemaus_evolution import authorize
            authorize(rom)
            from .champions_faint_item_effects import authorize
            authorize(rom)
            from .champions_damage_hazards import authorize
            authorize(rom)
            from .champions_healer import authorize
            authorize(rom)
            from .champions_protect_chain import authorize
            authorize(rom)
            from .champions_faint_spin import authorize
            authorize(rom)
            from .native_champions_mega import authorize
            authorize(rom)
            from .champions_speed_swap import authorize
            authorize(rom)
            from .native_mega_feraligatr import authorize
            authorize(rom)
            from .native_champions_mega_pickup import authorize
            authorize(rom)
            from .native_charge_lifecycle import authorize
            authorize(rom)
            from .native_status_cure_on_hit import authorize
            authorize(rom)
            from .native_take_heart import authorize
            authorize(rom)
            from .native_ice_spinner import authorize
            authorize(rom)
            from .native_repeat_limit import authorize
            authorize(rom)
            from .native_metronome_bans import authorize
            authorize(rom)
            from .ruin_abilities import authorize
            authorize(rom)
            from .aqua_step_dancer import authorize
            authorize(rom)
            from .native_axe_kick import authorize
            authorize(rom)
            from .native_comeuppance import authorize
            authorize(rom)
            from .native_fillet_away import authorize
            authorize(rom)
            from .native_upper_hand import authorize
            authorize(rom)
            from .native_spicy_extract import authorize
            authorize(rom)
            from .native_matcha_gotcha import authorize
            authorize(rom)
            from .native_make_it_rain import authorize
            authorize(rom)
            from .native_make_it_rain_payout import authorize
            authorize(rom)
            from .native_mega_sol import authorize
            authorize(rom)
            from .native_mega_sol_accuracy import authorize
            authorize(rom)
            from .native_mega_sol_defense import authorize
            authorize(rom)
            from .native_mega_sol_electro import authorize
            authorize(rom)
            from .native_torque_copy_bans import authorize
            authorize(rom)
            from .native_gen9_move_call_bans import authorize
            authorize(rom)
            from .native_gen9_repeat_call_bans import authorize
            authorize(rom)
            from .champions_encore_priority import authorize
            authorize(rom)
            from .champions_first_turn import authorize
            authorize(rom)
            from .champions_conditional_moves import authorize
            authorize(rom)
            from .champions_stalwart import authorize
            authorize(rom)
            from .champions_flash_fire import authorize
            authorize(rom)
            from .toxic_chain import authorize
            authorize(rom)
            from .spicy_spray import authorize
            authorize(rom)
            from .electromorphosis import authorize
            authorize(rom)
            from .champions_run_away import authorize
            authorize(rom)
            from .champions_paralysis import authorize
            authorize(rom)
            from .champions_freeze import authorize
            authorize(rom)
            from .champions_sleep import authorize
            authorize(rom)
            from .champions_eject_button_pivots import authorize
            authorize(rom)
            from .champions_emergency_exit_pivots import authorize
            authorize(rom)
            from .champions_berserk import authorize
            authorize(rom)
            from .champions_grassy_terrain import authorize
            authorize(rom)
            from .champions_protean_curse import authorize
            authorize(rom)
            from .champions_eject_button_order import authorize
            authorize(rom)
            from .champions_dragon_tail_berry import authorize
            authorize(rom)
            from .champions_howl import authorize
            authorize(rom)
            from .native_champions_protect import authorize
            authorize(rom)
            from .piercing_drill import authorize
            authorize(rom)
            from .native_mortal_spin import authorize
            authorize(rom)
            from .dex_alias_guard import authorize
            authorize(rom)
            from .dex_starter_rows import authorize
            authorize(rom)
            from .malignant_chain_hook import authorize
            authorize(rom)
            from .ruination_hook import authorize
            authorize(rom)
            from .orichalcum_pulse import authorize
            authorize(rom)
            from .native_dex_packed import authorize as authorize_packed_dex
            authorize_packed_dex(rom)
            from .native_dex_number_format import authorize as authorize_dex_number
            authorize_dex_number(rom)
            from .native_dex_list_display import authorize as authorize_dex_list
            authorize_dex_list(rom)
            from .native_dex_overview_counts import authorize as authorize_dex_counts
            authorize_dex_counts(rom)
            from .native_save_dex_count import authorize as authorize_save_dex_count
            authorize_save_dex_count(rom)
            from .native_hp_display import authorize as authorize_hp_display
            authorize_hp_display(rom)
            from .native_dex_capture_forms import authorize as authorize_capture_forms
            authorize_capture_forms(rom)
            from .native_dex_legacy_flags import authorize as authorize_dex_flags
            authorize_dex_flags(rom)

    @classmethod
    @reuse_word_scans()
    def create(cls, rom_path, directory):
        source = Path(rom_path).resolve(strict=True)
        directory = Path(directory).resolve()
        if directory.exists() and any(directory.iterdir()):
            raise RomError("Project directory must be new or empty")
        project = cls(directory, RomImage.from_file(source), source)
        directory.mkdir(parents=True, exist_ok=True)
        atomic_write(directory / "base.gba", project.rom.source)
        project.save()
        return project

    @classmethod
    @reuse_word_scans()
    def open(cls, directory, *, progress=None, use_cache=False):
        directory = Path(directory).resolve(strict=True)
        manifest_path = directory / "project.json"
        data = _read_journal(manifest_path)
        journal_digest = hashlib.sha256(data).digest()
        base_path = directory / "base.gba"
        cache = None
        rom = None
        if use_cache:
            from .startup_cache import ProjectOpenCache

            rom = RomImage.from_file(base_path)
            cache = ProjectOpenCache.create(directory, bytes.fromhex(rom.sha256), journal_digest)
            if cache is not None:
                if progress:
                    progress("正在检查项目启动缓存…")
                saved = cache.load()
                if (type(saved) is cls and saved.directory == directory
                        and saved._journal_digest == journal_digest and saved.rom.sha256 == rom.sha256):
                    return saved
        manifest = json.loads(data)
        del data
        if manifest.get("format") not in (1, 2):
            raise RomError("Unsupported project format")
        if progress:
            progress("正在校验基准 ROM 与可编辑区域…")
        project = cls(directory, rom if rom is not None else RomImage.from_file(base_path), manifest["source_path"])
        project._journal_digest = journal_digest
        if manifest["source_sha256"] != project.rom.sha256:
            raise RomError("Project base backup was changed")
        for region in manifest.get("free_space", []):
            project.approve_free(region["start"], region["end"], region["evidence"])
        project.resources.restore_write_regions(manifest.get("resource_regions", []))
        if getattr(project, "space_recovery", None) is not None:
            project.space_recovery.authorize_owned()
        history = manifest.pop("history", [])
        for index, entry in enumerate(history):
            if progress and index % 10 == 0:
                progress(f"正在重放项目事务（{index}/{len(history)}）…")
            project._replay(journal_entry(manifest, entry))
            history[index] = None
        future = manifest.pop("future", [])
        for index in range(len(future) - 1, -1, -1):
            if progress:
                progress("正在重放可重做的事务…")
            project._replay(journal_entry(manifest, future[index]))
            future[index] = None
        for _ in future:
            project.rom.undo()
        with reuse_rom_proofs(project.rom):
            project._finish_open(manifest, progress)
        if cache is not None:
            if progress:
                progress("正在保存已校验的项目启动缓存…")
            cache.save(project, bytes.fromhex(manifest["working_sha256"]))
        return project

    def fork(self, directory):
        """Copy the saved backup and journal to a new independent project."""
        directory = Path(directory)
        if directory.is_symlink():
            raise RomError("Project fork cannot be a symbolic link")
        directory = directory.resolve()
        if directory == self.directory or self.directory in directory.parents:
            raise RomError("Project fork must be outside the source project")
        journal = _read_journal(self.directory / "project.json")
        if hashlib.sha256(journal).digest() != self._journal_digest:
            raise RomError("Source project was saved again; reopen it before forking")

        directory.mkdir(parents=True)
        backup = directory / "base.gba"
        copied_backup = False
        try:
            atomic_write(backup, self.rom.source)
            copied_backup = True
            atomic_write(directory / "project.json", journal)
        except BaseException:
            with suppress(OSError):
                if copied_backup:
                    backup.unlink()
                directory.rmdir()
            raise
        return directory

    def _finish_open(self, manifest, progress):
        from .official_rules import legacy_view
        with legacy_view(self.rom) as issues:
            errors = [issue["message"] for issue in issues if issue["severity"] == "error"]
            if errors:
                raise RomError("Invalid trainer integrity: " + "; ".join(errors))
            self._finish_open_legacy(progress)
        if progress:
            progress("正在核对工作 ROM 的 SHA-256…")
        actual = hashlib.sha256(self.rom.data).hexdigest()
        if manifest.get("working_sha256") != actual:
            raise RomError("Project journal does not match saved working hash")
        return self

    def _finish_open_legacy(self, progress):
        project = self
        if progress:
            progress("正在校验写入权限与事务记录…")
        project.adapter._sync_layout()
        issues = project.rom.validate()
        from .native_dex_packed import validate as validate_packed_dex
        issues += validate_packed_dex(project)
        from .native_dex_number_format import validate as validate_dex_number
        issues += validate_dex_number(project)
        from .native_dex_list_display import validate as validate_dex_list
        issues += validate_dex_list(project)
        from .native_dex_overview_counts import validate as validate_dex_counts
        issues += validate_dex_counts(project)
        from .native_save_dex_count import validate as validate_save_dex_count
        issues += validate_save_dex_count(project)
        from .native_hp_display import validate as validate_hp_display
        issues += validate_hp_display(project)
        recovery = getattr(project, "space_recovery", None)
        recovery_passed = False
        if recovery is not None:
            if progress:
                recovery_issues = recovery.validate(progress=progress)
            else:
                recovery_issues = recovery.validate()
            issues += recovery_issues
            recovery_passed = not recovery_issues
        if project.wild_encounters is not None:
            if progress:
                progress("正在校验遭遇、图鉴与进化…")
            issues += project.wild_encounters.validate()
            from .native_trainer_integrity import validate as validate_trainer_integrity
            issues += validate_trainer_integrity(project.rom)
            from .native_teaching_bounds import validate as validate_teaching_bounds
            issues += validate_teaching_bounds(project)
            from .native_dex_capture_forms import validate
            issues += validate(project)
            from .greavard_night import validate
            issues += validate(project)
            from .evolution_items import validate
            issues += validate(project)
            from .native_artisan_tea import validate
            issues += validate(project)
            from .native_rare_evolution_forms import validate
            issues += validate(project)
            from .leaders_crest import validate
            issues += validate(project)
            from .kubfu_scrolls import validate
            issues += validate(project)
            if progress:
                progress("正在校验道具、图标和音频…")
            from .item_icons import validate
            issues += validate(project)
            from .static_icons import validate
            issues += validate(project)
            # Source recovery already ran these on the same ROM and resources if it finished successfully.
            if not recovery_passed:
                from .legacy_static_icon_compaction import validate
                issues += validate(project)
                from .legacy_static_icon_compaction2 import validate
                issues += validate(project)
                from .legacy_static_icon_compaction3 import validate
                issues += validate(project)
                from .legacy_static_icon_compaction4 import validate
                issues += validate(project)
                from .legacy_static_icon_compaction5 import validate
                issues += validate(project)
                from .legacy_static_icon_compaction6 import validate
                issues += validate(project)
                from .legacy_icon_padding_recovery6 import validate
                issues += validate(project)
                from .legacy_icon_padding_recovery import validate
                issues += validate(project)
                from .default_instrument_pcm_recovery import validate
                issues += validate(project)
                from .default_instrument_pcm_recovery2 import validate
                issues += validate(project)
                from .default_instrument_pcm_recovery3 import validate
                issues += validate(project)
                from .lossless_sprite_tail_batch import validate
                issues += validate(project)
            from .compressed_static_icons import validate
            issues += validate(project)
            from .native_party_icon_motion import validate
            issues += validate(project)
            from .native_partner_light_ball import validate
            issues += validate(project)
            from .teaching_extra import validate
            issues += validate(project)
            from .armor_tail import validate
            issues += validate(project)
            if progress:
                progress("正在校验特性与对战道具…")
            from .rocky_payload import validate
            issues += validate(project)
            from .lingering_aroma import validate
            issues += validate(project)
            from .thermal_exchange import validate
            issues += validate(project)
            from .seed_sower import validate
            issues += validate(project)
            from .well_baked_body import validate
            issues += validate(project)
            from .good_as_gold import validate
            issues += validate(project)
            from .guard_dog import validate
            issues += validate(project)
            from .wind_abilities import validate
            issues += validate(project)
            from .native_stat_abilities import validate
            issues += validate(project)
            from .native_ally_abilities import validate
            issues += validate(project)
            from .native_supersweet_syrup import validate
            issues += validate(project)
            from .native_premium_grade import validate
            issues += validate(project)
            from .native_reuse_abilities import validate
            issues += validate(project)
            from .ability_shield import validate
            issues += validate(project)
            from .native_ability_restrictions import validate
            issues += validate(project)
            from .poison_puppeteer import validate
            issues += validate(project)
            from .native_tidy_up import validate
            issues += validate(project)
            from .native_doodle import validate
            issues += validate(project)
            from .native_voice_noise import validate
            issues += validate(project)
            from .native_dragon_cheer import validate
            issues += validate(project)
            from .aura_guard import validate
            issues += validate(project)
            from . import purifying_salt_status
            issues += purifying_salt_status.validate(project)
            issues += purifying_salt_status.sleep_validate(project)
            issues += purifying_salt_status.damage_validate(project)
            from .native_shell_bell_heal_block import validate
            issues += validate(project)
            from .dragonize import validate
            issues += validate(project)
            from .gimmighoul_evolution import validate
            issues += validate(project)
            from .native_gimmighoul_coin_cap import validate
            issues += validate(project)
            from .native_item_scope import validate
            issues += validate(project)
            from .native_next102_items import validate
            issues += validate(project)
            from .native_compact_item_save import validate
            issues += validate(project)
            from .native_primeape_evolution import validate
            issues += validate(project)
            from .native_walking_evolution import validate
            issues += validate(project)
            from .native_bisharp_evolution import validate
            issues += validate(project)
            from .native_basculin_evolution import validate
            issues += validate(project)
            from .coin_shop import validate
            issues += validate(project)
            if progress:
                progress("正在校验招式与对战状态…")
            from .native_temper_flare import validate
            issues += validate(project)
            from .native_hard_press import validate
            issues += validate(project)
            from .native_psyblade import validate
            issues += validate(project)
            from .native_electro_shot import validate
            issues += validate(project)
            from .native_hydro_steam import validate
            issues += validate(project)
            from .mochi import validate
            issues += validate(project)
            from .fresh_mochi import validate
            issues += validate(project)
            from .covert_cloak import validate
            issues += validate(project)
            from .clear_amulet import validate
            issues += validate(project)
            from .loaded_dice import validate
            issues += validate(project)
            from .punching_glove import validate
            issues += validate(project)
            from .loaded_dice_special import validate
            issues += validate(project)
            from .native_population_bomb import validate
            issues += validate(project)
            from .native_guard_reactions import validate
            issues += validate(project)
            from .battle_party_tail import validate
            issues += validate(project)
            from .native_syrup_bomb_storage import validate
            issues += validate(project)
            from .native_last_respects import validate
            issues += validate(project)
            from .native_rage_fist import validate
            issues += validate(project)
            from .native_glaive_rush import validate
            issues += validate(project)
            from .native_snowscape import validate
            issues += validate(project)
            from .native_chilly_reception import validate
            issues += validate(project)
            from .native_salt_cure import validate
            issues += validate(project)
            from .native_syrup_bomb import validate
            issues += validate(project)
            from .native_dynamax_power import validate
            issues += validate(project)
            from .native_shed_tail import validate
            issues += validate(project)
            from .native_revival_blessing import validate
            issues += validate(project)
            from .native_healing_moves import validate
            issues += validate(project)
            from .native_paradox_abilities import validate
            issues += validate(project)
            from .native_paradox_entry import validate
            issues += validate(project)
            from .native_booster_protection import validate
            issues += validate(project)
            from .native_fling_power import validate
            issues += validate(project)
            from .native_screen_break import validate
            issues += validate(project)
            if progress:
                progress("正在校验宝可梦形态与捕获事件…")
            from .native_tauros_form import validate
            issues += validate(project)
            from .native_daycare_form_inheritance import validate
            issues += validate(project)
            from .native_ogerpon_masks import validate
            issues += validate(project)
            from .native_ogerpon_mask_art import validate
            issues += validate(project)
            from .native_ogerpon_mask_summary import validate
            issues += validate(project)
            from .native_ogerpon_summary_profile import validate
            issues += validate(project)
            from .native_oinkologne_visuals import validate
            issues += validate(project)
            from .native_box_form_icons import validate
            issues += validate(project)
            from .native_pc_form_portraits import validate
            issues += validate(project)
            from .native_saved_form_box_icons import validate
            issues += validate(project)
            from .native_ivy_cudgel_transform import validate
            issues += validate(project)
            from .native_ogerpon_power import validate
            issues += validate(project)
            from .native_ogerpon_mask_pickup import validate
            issues += validate(project)
            from .native_special_item_pickup import validate
            issues += validate(project)
            from .native_kubfu_encounter import validate
            issues += validate(project)
            from .native_gimmighoul_chest import validate
            issues += validate(project)
            from .native_gimmighoul_chest_sites import validate
            issues += validate(project)
            from .native_gimmighoul_roaming import validate
            issues += validate(project)
            from .native_gourgeist_sizes import validate
            issues += validate(project)
            from .native_bloodmoon_ursaluna import validate
            issues += validate(project)
            from .native_paldean_wooper import validate
            issues += validate(project)
            from .native_paldean_wooper_summary import validate
            issues += validate(project)
            from .native_bloodmoon_ability_items import validate
            issues += validate(project)
            from .native_bloodmoon_ev import validate
            issues += validate(project)
            from .native_bloodmoon_rewards import validate
            issues += validate(project)
            from .native_paradox_encounters import validate
            issues += validate(project)
            from .native_bloodmoon_encounter import validate
            issues += validate(project)
            from .native_dex_encounters import validate
            issues += validate(project)
            from .native_dlc_end_encounters import validate
            issues += validate(project)
            from .native_dlc_evolution_sites import validate
            issues += validate(project)
            from .native_charcadet_trade import validate
            issues += validate(project)
            from .native_master_ball import validate
            issues += validate(project)
            from .native_tera_shift import validate
            issues += validate(project)
            from .native_tera_shell import validate
            issues += validate(project)
            from .native_tera_blast_category import validate
            issues += validate(project)
            from .native_terastal import validate
            issues += validate(project)
            from .native_bag_quantity import validate
            issues += validate(project)
            from .native_berry_tags import validate
            issues += validate(project)
            from .native_terastal_mask import validate
            issues += validate(project)
            from .native_paldea_starters import validate
            issues += validate(project)
            from .native_booster_recovery import validate
            issues += validate(project)
            from .native_griseous_core import validate
            issues += validate(project)
            from .native_booster_pickup import validate
            issues += validate(project)
            from .native_stat_copy import validate
            issues += validate(project)
            from .native_mirror_herb_learning import validate
            issues += validate(project)
            from .native_cud_chew import validate
            issues += validate(project)
            from .native_supreme_overlord import validate
            issues += validate(project)
            from .native_commander import validate
            issues += validate(project)
            from .native_commander_targets import validate
            issues += validate(project)
            from .native_commander_bypass import validate
            issues += validate(project)
            from .native_zero_to_hero import validate
            issues += validate(project)
            from .native_oinkologne_form import validate
            issues += validate(project)
            from .native_squawkabilly_plumage import validate
            issues += validate(project)
            from .native_transform_level_stats import validate
            issues += validate(project)
            from .native_gen9_battle_weights import validate
            issues += validate(project)
            from .native_weight_modifiers import validate
            issues += validate(project)
            if progress:
                progress("正在校验冠军对战与超级进化…")
            from .champions_milk_drink import validate
            issues += validate(project)
            from .native_tandemaus_evolution import validate
            issues += validate(project)
            from .champions_faint_item_effects import validate
            issues += validate(project)
            from .champions_damage_hazards import validate
            issues += validate(project)
            from .champions_healer import validate
            issues += validate(project)
            from .champions_protect_chain import validate
            issues += validate(project)
            from .champions_faint_spin import validate
            issues += validate(project)
            from .native_champions_mega import validate
            issues += validate(project)
            from .champions_speed_swap import validate
            issues += validate(project)
            from .native_mega_feraligatr import validate
            issues += validate(project)
            from .next103_mega_validation import validate
            issues += validate(project)
            from .native_next103_species import validate
            issues += validate(project)
            from .native_champions_mega_pickup import validate
            issues += validate(project)
            from .native_charge_lifecycle import validate
            issues += validate(project)
            from .native_status_cure_on_hit import validate
            issues += validate(project)
            from .native_take_heart import validate
            issues += validate(project)
            from .native_ice_spinner import validate
            issues += validate(project)
            from .native_repeat_limit import validate
            issues += validate(project)
            from .native_metronome_bans import validate
            issues += validate(project)
            if progress:
                progress("正在校验配招与对战机制…")
            from .relocate_ruin_learnsets import validate
            issues += validate(project)
            from .legacy_level_batch import validate
            issues += validate(project)
            from .ruin_abilities import validate
            issues += validate(project)
            from .aqua_step_dancer import validate
            issues += validate(project)
            from .native_axe_kick import validate
            issues += validate(project)
            from .native_comeuppance import validate
            issues += validate(project)
            from .native_double_shock import validate
            issues += validate(project)
            from .native_fillet_away import validate
            issues += validate(project)
            from .native_upper_hand import validate
            issues += validate(project)
            from .native_spicy_extract import validate
            issues += validate(project)
            from .native_matcha_gotcha import validate
            issues += validate(project)
            from .native_make_it_rain import validate
            issues += validate(project)
            from .native_make_it_rain_payout import validate
            issues += validate(project)
            from .native_mega_sol import validate
            issues += validate(project)
            from .native_mega_sol_accuracy import validate
            issues += validate(project)
            from .native_mega_sol_defense import validate
            issues += validate(project)
            from .native_mega_sol_electro import validate
            issues += validate(project)
            from .native_torque_copy_bans import validate
            issues += validate(project)
            from .native_gen9_move_call_bans import validate
            issues += validate(project)
            from .native_gen9_repeat_call_bans import validate
            issues += validate(project)
            if progress:
                progress("正在校验冠军招式与特性…")
            from .champions_encore_priority import validate
            issues += validate(project)
            from .champions_first_turn import validate
            issues += validate(project)
            from .champions_conditional_moves import validate
            issues += validate(project)
            from .champions_stalwart import validate
            issues += validate(project)
            from .champions_flash_fire import validate
            issues += validate(project)
            from .toxic_chain import validate
            issues += validate(project)
            from .spicy_spray import validate
            issues += validate(project)
            from .toxic_debris import validate
            issues += validate(project)
            from .electromorphosis import validate
            issues += validate(project)
            from .champions_run_away import validate
            issues += validate(project)
            from .champions_paralysis import validate
            issues += validate(project)
            from .champions_freeze import validate
            issues += validate(project)
            from .champions_sleep import validate
            issues += validate(project)
            from .champions_eject_button_pivots import validate
            issues += validate(project)
            from .champions_emergency_exit_pivots import validate
            issues += validate(project)
            from .champions_berserk import validate
            issues += validate(project)
            from .champions_grassy_terrain import validate
            issues += validate(project)
            from .champions_protean_curse import validate
            issues += validate(project)
            from .champions_eject_button_order import validate
            issues += validate(project)
            from .champions_dragon_tail_berry import validate
            issues += validate(project)
            from .champions_howl import validate
            issues += validate(project)
            from .native_champions_protect import validate
            issues += validate(project)
            from .piercing_drill import validate
            issues += validate(project)
            from .native_mortal_spin import validate
            issues += validate(project)
            from .dex_alias_guard import validate
            issues += validate(project)
            from .malignant_chain_hook import validate
            issues += validate(project)
            from .ruination_hook import validate
            issues += validate(project)
            from .orichalcum_pulse import validate
            issues += validate(project)
        errors = [issue["message"] for issue in issues if issue["severity"] == "error"]
        if errors:
            raise RomError("Invalid project recovery state: " + "; ".join(errors[:3]))

    def _replay(self, entry):
        if entry["label"].startswith("Official rules: "):
            from .official_rules import authorize_replay
            authorize_replay(self.rom, entry["label"])
        before = [tuple(pair) for pair in entry["allocations_before"]]
        after = [tuple(pair) for pair in entry["allocations_after"]]
        recycled_before = [tuple(pair) for pair in entry.get("recycled_before", [])]
        recycled_after = entry.get("recycled_after", [])
        if before != self.rom.allocations:
            raise RomError("Invalid allocation journal")
        if recycled_before != self.rom.recycled_ranges:
            raise RomError("Invalid recycled-space journal")
        self._check_recycled(recycled_after)
        recycled_after = [tuple(pair) for pair in recycled_after]
        self._check_allocations(after, recycled_after)
        events = entry.get("allocation_events")
        if "allocation_events" in entry:
            if (not isinstance(events, list) or len(events) > 100000
                    or any(not isinstance(event, (list, tuple)) or len(event) != 4
                           or type(event[0]) is not int or not 0 <= event[0] <= len(entry["changes"])
                           or event[1] not in ("allocate", "release", "recycle")
                           or any(type(value) is not int for value in event[2:])
                           for event in events)
                    or any(a[0] > b[0] for a, b in zip(events, events[1:]))):
                raise RomError("Invalid allocation event journal")
        with self.rom.transaction(entry["label"]):
            if entry["label"].startswith("可视编辑 · "):
                from .visual_assets import authorize_replay
                authorize_replay(self, entry)
            # Legacy journals authorize the validated before/after allocation union.
            if events is None:
                self.rom.allocations = sorted({*map(tuple, self.rom.allocations), *after})
            event_index = 0
            for change_index in range(len(entry["changes"]) + 1):
                while events is not None and event_index < len(events) and events[event_index][0] == change_index:
                    _, action, start, end = events[event_index]
                    self.rom._bounds(start, end - start)
                    if action == "allocate":
                        self.rom.allocate(end - start, alignment=1, at=start)
                    else:
                        fill = next((fill for a, b, fill in self.rom.free_ranges
                                     if a <= start < end <= b), 255)
                        if self.rom.read(start, end - start) != bytes([fill]) * (end - start):
                            raise RomError("Allocation event releases uncleared data")
                        if action == "release":
                            self.rom.release(start, end)
                        else:
                            self.rom.recycle(start, end)
                    event_index += 1
                if change_index == len(entry["changes"]):
                    break
                c = entry["changes"][change_index]
                old = base64.b64decode(c["before"], validate=True)
                new = base64.b64decode(c["after"], validate=True)
                if len(old) != len(new) or self.rom.read(c["offset"], len(old)) != old:
                    raise RomError("Invalid ROM change journal")
                self.rom.write(c["offset"], new)
            if events is None:
                self.rom.allocations = after.copy()
                self.rom.recycled_ranges = recycled_after
            elif self.rom.allocations != after or self.rom.recycled_ranges != recycled_after:
                raise RomError("Allocation events do not match the final journal state")

    def _check_recycled(self, after):
        if (not isinstance(after, list) or len(after) > 100000
                or any(not isinstance(pair, (list, tuple)) or len(pair) != 2
                       or any(type(value) is not int for value in pair) for pair in after)):
            raise RomError("Invalid recycled-space state")
        ranges = [tuple(pair) for pair in after]
        if ranges != sorted(ranges):
            raise RomError("Recycled-space ranges must be ordered")
        owners = []
        for start, end, _ in sorted(self.rom.regions):
            if owners and start <= owners[-1][1]:
                owners[-1] = (owners[-1][0], max(owners[-1][1], end))
            else:
                owners.append((start, end))
        starts = [start for start, _ in owners]
        for a, b in ranges:
            self.rom._bounds(a, b - a)
            owner = bisect_right(starts, a) - 1
            if (a >= b or owner < 0 or b > owners[owner][1]
                    or any(a < end and start < b for start, end, _ in self.rom.free_ranges)):
                raise RomError("Recycled space is outside verified owned regions")
        for (_, end), (start, _) in zip(ranges, ranges[1:]):
            if end > start:
                raise RomError("Recycled-space range overlap")
        index = 0
        for a, b in self.rom.recycled_ranges:
            while index < len(ranges) and ranges[index][1] <= a:
                index += 1
            cursor = a
            while index < len(ranges) and ranges[index][0] <= cursor < b:
                cursor = max(cursor, ranges[index][1])
                if cursor >= b:
                    break
                index += 1
            if cursor < b:
                raise RomError("Recycled-space state cannot discard existing retired regions")

    def _check_allocations(self, after, recycled=None):
        if (not isinstance(after, list) or len(after) > 100000
                or any(not isinstance(pair, (list, tuple)) or len(pair) != 2
                       or any(type(value) is not int for value in pair) for pair in after)):
            raise RomError("Invalid allocation state")
        after_set = {tuple(row) for row in after}
        released = [pair for pair in self.rom.allocations if pair not in after_set]
        pools = [(a, b) for a, b, _ in self.rom.free_ranges]
        pools += self.rom.recycled_ranges if recycled is None else recycled
        pools.sort()
        starts = tuple(start for start, _ in pools)
        max_ends = tuple(accumulate((end for _, end in pools), max))

        def in_pool(start, end):
            index = bisect_right(starts, start) - 1
            return index >= 0 and end <= max_ends[index]

        # A relocation legitimately hands its superseded copy back, so removals
        # are allowed - but only into a pool the allocator can verify: approved
        # free space or verified recycled space. Anything else could hide engine
        # data being marked free.
        if any(not in_pool(a, b) for a, b in released):
            raise RomError("Allocation state can only release space into an approved pool")
        for a, b in after:
            self.rom._bounds(a, b - a)
            if a >= b or not in_pool(a, b):
                raise RomError("Journal allocation outside approved free space or verified recycled space")
        for (_, end), (start, _) in zip(sorted(after), sorted(after)[1:]):
            if end > start:
                raise RomError("Journal allocation overlap")

    @staticmethod
    def _serialize(entry):
        result = {"label": entry.label, "allocations_before": entry.allocations_before,
                "allocations_after": entry.allocations_after,
                "recycled_before": entry.recycled_before, "recycled_after": entry.recycled_after,
                "changes": [{"offset": c.offset,
                             "before": base64.b64encode(c.before).decode("ascii"),
                              "after": base64.b64encode(c.after).decode("ascii")} for c in entry.changes]}
        if entry.allocation_events:
            result["allocation_events"] = entry.allocation_events
        return result

    def save(self):
        if self.rom._pending is not None:
            raise RomError("Finish the current transaction before saving the project")
        base = self.directory / "base.gba"
        if not base.exists() or hashlib.sha256(base.read_bytes()).hexdigest() != self.rom.sha256:
            raise RomError("Base backup missing or changed; project cannot be saved")
        manifest = {"format": 1, "source_path": str(self.source_path),
                    "source_sha256": self.rom.sha256,
                    "source_baseline": {"file": "base.gba", "sha256": self.rom.sha256,
                                        "note": "项目实际读取和写入的 ROM 备份；source_path 只记录用户提供的来源路径，"
                                                "两者指纹可能不同（见 rom-profiles 与 artifacts/rom-variant-audit.json）。"},
                    "working_sha256": hashlib.sha256(self.rom.data).hexdigest(),
                    "adapter": self.adapter.name, "free_space": self.free_space_evidence,
                    "resource_regions": self.resources.write_regions,
                    "history": [self._serialize(t) for t in self.rom.history],
                    "future": [self._serialize(t) for t in self.rom.future]}
        destination = self.directory / "project.json"
        journal = encode_journal(manifest)
        with _save_lock(self.directory):
            previous = _read_journal(destination) if destination.exists() else None
            actual = hashlib.sha256(previous).digest() if previous is not None else None
            if actual != self._journal_digest:
                raise RomError("工程已在其他窗口或进程中更改。请重新打开工程后再应用修改。")
            if journal != previous:
                if previous is not None:
                    atomic_write(self.directory / "history" / f"{uuid.uuid4().hex}.json", previous)
                atomic_write(destination, journal, replace=previous is not None)
                self._journal_digest = hashlib.sha256(journal).digest()
        return destination

    def approve_free(self, start, end, evidence):
        if not isinstance(evidence, str) or not evidence.strip():
            raise RomError("Free space needs evidence that this range is unused by the engine")
        self.rom.add_free_range(start, end)
        self.free_space_evidence.append({"start": start, "end": end, "evidence": evidence})

    def copy_record(self, table, source_id, target_id):
        """Copy this table's editable fields to an existing ID, preserving other tables."""
        source = self.adapter.get_record(table, source_id)
        target = self.adapter.get_record(table, target_id)
        fields = {key: source[key] for key in self.adapter.tables[table]["fields"]
                  if source[key] != target[key]}
        with self.rom.transaction(f"Copy {table} {source_id} to {target_id}"):
            self.adapter.update_record(table, target_id, fields)
            errors = [issue for issue in self.adapter.validate() if issue["severity"] == "error"]
            if errors:
                raise RomError("Copied record fails validation: " + str(errors[:3]))
        return self.adapter.get_record(table, target_id)

    def add_item(self, template_id, fields):
        if self.item_addition is None:
            raise RomError("This adapter has no verified item addition rules")
        with self.rom.transaction("Add item 800"):
            self._prepare_addition_space()
            index = self.item_addition.add_item(template_id, fields)
            self.adapter.catalogs.activate_item_slot(index)
            errors = [issue for issue in self.validate() if issue["severity"] == "error"]
            if errors:
                raise RomError("New item fails validation: " + str(errors[:3]))
        return self.adapter.get_record("items", index)

    def add_move(self, template_id, fields):
        if self.move_addition is None:
            raise RomError("This adapter has no verified move addition rules")
        with self.rom.transaction("Add move 938"):
            self._prepare_addition_space()
            index = self.move_addition.add_move(template_id, fields)
            errors = [issue for issue in self.validate() if issue["severity"] == "error"]
            if errors:
                raise RomError("New move fails validation: " + str(errors[:3]))
        return self.adapter.get_record("moves", index)

    def add_species(self, fields):
        if self.species_addition is None:
            raise RomError("This adapter has no verified species addition rules")
        with self.rom.transaction("Add species 1200"):
            self._prepare_addition_space()
            index = self.species_addition.add_species(fields)
            errors = [issue for issue in self.validate() if issue["severity"] == "error"]
            if errors:
                raise RomError("New species fails validation: " + str(errors[:3]))
        return self.adapter.get_record("species", index)

    def add_ability(self, fields):
        if self.ability_addition is None:
            raise RomError("This adapter has no verified ability addition rules")
        with self.rom.transaction("Add ability 342 Earth Eater"):
            self._prepare_addition_space()
            index = self.ability_addition.add_ability(fields)
            self.adapter.catalogs._sync_abilities()
            errors = [issue for issue in self.validate() if issue["severity"] == "error"]
            if errors:
                raise RomError("New ability fails validation: " + str(errors[:3]))
        return self.adapter.get_record("abilities", index)

    def _prepare_addition_space(self):
        recovery = getattr(self, "space_recovery", None)
        if recovery is not None and not self.rom.free_ranges and not recovery.active:
            recovery.activate()

    def free_candidates(self, min_size=256):
        from .analysis import free_space_candidates
        return free_space_candidates(self.rom, min_size,
                                     excluded_ranges=self.resources._source_intervals() + self.cries.sample_ranges)

    def validate(self):
        from .official_rules import legacy_view
        try:
            with legacy_view(self.rom) as issues:
                return self._validate_legacy() + issues
        except RomError as error:
            return [{"severity": "error", "message": str(error)}]

    def _validate_legacy(self):
        self.adapter._sync_layout()
        issues = self.rom.validate() + self.adapter.validate() + self.resources.validate() + self.cries.validate()
        from .native_dex_packed import validate as validate_packed_dex
        issues += validate_packed_dex(self)
        from .native_dex_number_format import validate as validate_dex_number
        issues += validate_dex_number(self)
        from .native_dex_list_display import validate as validate_dex_list
        issues += validate_dex_list(self)
        from .native_dex_overview_counts import validate as validate_dex_counts
        issues += validate_dex_counts(self)
        from .native_save_dex_count import validate as validate_save_dex_count
        issues += validate_save_dex_count(self)
        from .native_hp_display import validate as validate_hp_display
        issues += validate_hp_display(self)
        if self.item_addition is not None:
            issues += self.item_addition.validate()
        if self.move_addition is not None:
            issues += self.move_addition.validate()
        if self.species_addition is not None:
            issues += self.species_addition.validate()
        if self.ability_addition is not None:
            issues += self.ability_addition.validate()
        if self.egg_expansion is not None:
            issues += self.egg_expansion.validate()
        if getattr(self, "space_recovery", None) is not None:
            issues += self.space_recovery.validate()
        if self.native_move_traits is not None:
            issues += self.native_move_traits.validate()
        if self.wild_encounters is not None:
            issues += self.wild_encounters.validate()
            from .native_trainer_integrity import validate as validate_trainer_integrity
            issues += validate_trainer_integrity(self.rom)
            from .native_teaching_bounds import validate as validate_teaching_bounds
            issues += validate_teaching_bounds(self)
            from .native_dex_capture_forms import validate
            issues += validate(self)
            from .greavard_night import validate
            issues += validate(self)
            from .evolution_items import validate
            issues += validate(self)
            from .native_artisan_tea import validate
            issues += validate(self)
            from .native_rare_evolution_forms import validate
            issues += validate(self)
            from .leaders_crest import validate
            issues += validate(self)
            from .kubfu_scrolls import validate
            issues += validate(self)
            from .item_icons import validate
            issues += validate(self)
            from .static_icons import validate
            issues += validate(self)
            from .legacy_static_icon_compaction import validate
            issues += validate(self)
            from .legacy_static_icon_compaction2 import validate
            issues += validate(self)
            from .legacy_static_icon_compaction3 import validate
            issues += validate(self)
            from .legacy_static_icon_compaction4 import validate
            issues += validate(self)
            from .legacy_static_icon_compaction5 import validate
            issues += validate(self)
            from .legacy_static_icon_compaction6 import validate
            issues += validate(self)
            from .legacy_icon_padding_recovery6 import validate
            issues += validate(self)
            from .legacy_icon_padding_recovery import validate
            issues += validate(self)
            from .default_instrument_pcm_recovery import validate
            issues += validate(self)
            from .default_instrument_pcm_recovery2 import validate
            issues += validate(self)
            from .default_instrument_pcm_recovery3 import validate
            issues += validate(self)
            from .lossless_sprite_tail_batch import validate
            issues += validate(self)
            from .compressed_static_icons import validate
            issues += validate(self)
            from .native_party_icon_motion import validate
            issues += validate(self)
            from .native_partner_light_ball import validate
            issues += validate(self)
            from .teaching_extra import validate
            issues += validate(self)
            from .armor_tail import validate
            issues += validate(self)
            from .rocky_payload import validate
            issues += validate(self)
            from .lingering_aroma import validate
            issues += validate(self)
            from .thermal_exchange import validate
            issues += validate(self)
            from .seed_sower import validate
            issues += validate(self)
            from .well_baked_body import validate
            issues += validate(self)
            from .good_as_gold import validate
            issues += validate(self)
            from .guard_dog import validate
            issues += validate(self)
            from .wind_abilities import validate
            issues += validate(self)
            from .native_stat_abilities import validate
            issues += validate(self)
            from .native_ally_abilities import validate
            issues += validate(self)
            from .native_supersweet_syrup import validate
            issues += validate(self)
            from .native_premium_grade import validate
            issues += validate(self)
            from .native_reuse_abilities import validate
            issues += validate(self)
            from .ability_shield import validate
            issues += validate(self)
            from .native_ability_restrictions import validate
            issues += validate(self)
            from .poison_puppeteer import validate
            issues += validate(self)
            from .native_tidy_up import validate
            issues += validate(self)
            from .native_doodle import validate
            issues += validate(self)
            from .native_voice_noise import validate
            issues += validate(self)
            from .native_dragon_cheer import validate
            issues += validate(self)
            from .aura_guard import validate
            issues += validate(self)
            from . import purifying_salt_status
            issues += purifying_salt_status.validate(self)
            issues += purifying_salt_status.sleep_validate(self)
            issues += purifying_salt_status.damage_validate(self)
            from .native_shell_bell_heal_block import validate
            issues += validate(self)
            from .dragonize import validate
            issues += validate(self)
            from .gimmighoul_evolution import validate
            issues += validate(self)
            from .native_gimmighoul_coin_cap import validate
            issues += validate(self)
            from .native_item_scope import validate
            issues += validate(self)
            from .native_next102_items import validate
            issues += validate(self)
            from .native_compact_item_save import validate
            issues += validate(self)
            from .native_primeape_evolution import validate
            issues += validate(self)
            from .native_walking_evolution import validate
            issues += validate(self)
            from .native_bisharp_evolution import validate
            issues += validate(self)
            from .native_basculin_evolution import validate
            issues += validate(self)
            from .coin_shop import validate
            issues += validate(self)
            from .native_temper_flare import validate
            issues += validate(self)
            from .native_hard_press import validate
            issues += validate(self)
            from .native_psyblade import validate
            issues += validate(self)
            from .native_electro_shot import validate
            issues += validate(self)
            from .native_hydro_steam import validate
            issues += validate(self)
            from .mochi import validate
            issues += validate(self)
            from .fresh_mochi import validate
            issues += validate(self)
            from .covert_cloak import validate
            issues += validate(self)
            from .clear_amulet import validate
            issues += validate(self)
            from .loaded_dice import validate
            issues += validate(self)
            from .punching_glove import validate
            issues += validate(self)
            from .loaded_dice_special import validate
            issues += validate(self)
            from .native_population_bomb import validate
            issues += validate(self)
            from .native_guard_reactions import validate
            issues += validate(self)
            from .battle_party_tail import validate
            issues += validate(self)
            from .native_syrup_bomb_storage import validate
            issues += validate(self)
            from .native_last_respects import validate
            issues += validate(self)
            from .native_rage_fist import validate
            issues += validate(self)
            from .native_glaive_rush import validate
            issues += validate(self)
            from .native_snowscape import validate
            issues += validate(self)
            from .native_chilly_reception import validate
            issues += validate(self)
            from .native_salt_cure import validate
            issues += validate(self)
            from .native_syrup_bomb import validate
            issues += validate(self)
            from .native_dynamax_power import validate
            issues += validate(self)
            from .native_shed_tail import validate
            issues += validate(self)
            from .native_revival_blessing import validate
            issues += validate(self)
            from .native_healing_moves import validate
            issues += validate(self)
            from .native_paradox_abilities import validate
            issues += validate(self)
            from .native_paradox_entry import validate
            issues += validate(self)
            from .native_booster_protection import validate
            issues += validate(self)
            from .native_fling_power import validate
            issues += validate(self)
            from .native_screen_break import validate
            issues += validate(self)
            from .native_tauros_form import validate
            issues += validate(self)
            from .native_daycare_form_inheritance import validate
            issues += validate(self)
            from .native_ogerpon_masks import validate
            issues += validate(self)
            from .native_ogerpon_mask_art import validate
            issues += validate(self)
            from .native_ogerpon_mask_summary import validate
            issues += validate(self)
            from .native_ogerpon_summary_profile import validate
            issues += validate(self)
            from .native_oinkologne_visuals import validate
            issues += validate(self)
            from .native_box_form_icons import validate
            issues += validate(self)
            from .native_pc_form_portraits import validate
            issues += validate(self)
            from .native_saved_form_box_icons import validate
            issues += validate(self)
            from .native_ivy_cudgel_transform import validate
            issues += validate(self)
            from .native_ogerpon_power import validate
            issues += validate(self)
            from .native_ogerpon_mask_pickup import validate
            issues += validate(self)
            from .native_special_item_pickup import validate
            issues += validate(self)
            from .native_kubfu_encounter import validate
            issues += validate(self)
            from .native_gimmighoul_chest import validate
            issues += validate(self)
            from .native_gimmighoul_chest_sites import validate
            issues += validate(self)
            from .native_gimmighoul_roaming import validate
            issues += validate(self)
            from .native_gourgeist_sizes import validate
            issues += validate(self)
            from .native_bloodmoon_ursaluna import validate
            issues += validate(self)
            from .native_paldean_wooper import validate
            issues += validate(self)
            from .native_paldean_wooper_summary import validate
            issues += validate(self)
            from .native_bloodmoon_ability_items import validate
            issues += validate(self)
            from .native_bloodmoon_ev import validate
            issues += validate(self)
            from .native_bloodmoon_rewards import validate
            issues += validate(self)
            from .native_paradox_encounters import validate
            issues += validate(self)
            from .native_bloodmoon_encounter import validate
            issues += validate(self)
            from .native_dex_encounters import validate
            issues += validate(self)
            from .native_dlc_end_encounters import validate
            issues += validate(self)
            from .native_dlc_evolution_sites import validate
            issues += validate(self)
            from .native_charcadet_trade import validate
            issues += validate(self)
            from .native_master_ball import validate
            issues += validate(self)
            from .native_tera_shift import validate
            issues += validate(self)
            from .native_tera_shell import validate
            issues += validate(self)
            from .native_tera_blast_category import validate
            issues += validate(self)
            from .native_terastal import validate
            issues += validate(self)
            from .native_bag_quantity import validate
            issues += validate(self)
            from .native_berry_tags import validate
            issues += validate(self)
            from .native_terastal_mask import validate
            issues += validate(self)
            from .native_paldea_starters import validate
            issues += validate(self)
            from .native_booster_recovery import validate
            issues += validate(self)
            from .native_griseous_core import validate
            issues += validate(self)
            from .native_booster_pickup import validate
            issues += validate(self)
            from .native_stat_copy import validate
            issues += validate(self)
            from .native_mirror_herb_learning import validate
            issues += validate(self)
            from .native_cud_chew import validate
            issues += validate(self)
            from .native_supreme_overlord import validate
            issues += validate(self)
            from .native_commander import validate
            issues += validate(self)
            from .native_commander_targets import validate
            issues += validate(self)
            from .native_commander_bypass import validate
            issues += validate(self)
            from .native_zero_to_hero import validate
            issues += validate(self)
            from .native_oinkologne_form import validate
            issues += validate(self)
            from .native_squawkabilly_plumage import validate
            issues += validate(self)
            from .native_transform_level_stats import validate
            issues += validate(self)
            from .native_gen9_battle_weights import validate
            issues += validate(self)
            from .native_weight_modifiers import validate
            issues += validate(self)
            from .champions_milk_drink import validate
            issues += validate(self)
            from .native_tandemaus_evolution import validate
            issues += validate(self)
            from .champions_faint_item_effects import validate
            issues += validate(self)
            from .champions_damage_hazards import validate
            issues += validate(self)
            from .champions_healer import validate
            issues += validate(self)
            from .champions_protect_chain import validate
            issues += validate(self)
            from .champions_faint_spin import validate
            issues += validate(self)
            from .native_champions_mega import validate
            issues += validate(self)
            from .champions_speed_swap import validate
            issues += validate(self)
            from .native_mega_feraligatr import validate
            issues += validate(self)
            from .next103_mega_validation import validate
            issues += validate(self)
            from .native_next103_species import validate
            issues += validate(self)
            from .native_champions_mega_pickup import validate
            issues += validate(self)
            from .native_charge_lifecycle import validate
            issues += validate(self)
            from .native_status_cure_on_hit import validate
            issues += validate(self)
            from .native_take_heart import validate
            issues += validate(self)
            from .native_ice_spinner import validate
            issues += validate(self)
            from .native_repeat_limit import validate
            issues += validate(self)
            from .native_metronome_bans import validate
            issues += validate(self)
            from .relocate_ruin_learnsets import validate
            issues += validate(self)
            from .legacy_level_batch import validate
            issues += validate(self)
            from .ruin_abilities import validate
            issues += validate(self)
            from .aqua_step_dancer import validate
            issues += validate(self)
            from .native_axe_kick import validate
            issues += validate(self)
            from .native_comeuppance import validate
            issues += validate(self)
            from .native_double_shock import validate
            issues += validate(self)
            from .native_fillet_away import validate
            issues += validate(self)
            from .native_upper_hand import validate
            issues += validate(self)
            from .native_spicy_extract import validate
            issues += validate(self)
            from .native_matcha_gotcha import validate
            issues += validate(self)
            from .native_make_it_rain import validate
            issues += validate(self)
            from .native_make_it_rain_payout import validate
            issues += validate(self)
            from .native_mega_sol import validate
            issues += validate(self)
            from .native_mega_sol_accuracy import validate
            issues += validate(self)
            from .native_mega_sol_defense import validate
            issues += validate(self)
            from .native_mega_sol_electro import validate
            issues += validate(self)
            from .native_torque_copy_bans import validate
            issues += validate(self)
            from .native_gen9_move_call_bans import validate
            issues += validate(self)
            from .native_gen9_repeat_call_bans import validate
            issues += validate(self)
            from .champions_encore_priority import validate
            issues += validate(self)
            from .champions_first_turn import validate
            issues += validate(self)
            from .champions_conditional_moves import validate
            issues += validate(self)
            from .champions_stalwart import validate
            issues += validate(self)
            from .champions_flash_fire import validate
            issues += validate(self)
            from .toxic_chain import validate
            issues += validate(self)
            from .spicy_spray import validate
            issues += validate(self)
            from .toxic_debris import validate
            issues += validate(self)
            from .electromorphosis import validate
            issues += validate(self)
            from .champions_run_away import validate
            issues += validate(self)
            from .champions_paralysis import validate
            issues += validate(self)
            from .champions_freeze import validate
            issues += validate(self)
            from .champions_sleep import validate
            issues += validate(self)
            from .champions_eject_button_pivots import validate
            issues += validate(self)
            from .champions_emergency_exit_pivots import validate
            issues += validate(self)
            from .champions_berserk import validate
            issues += validate(self)
            from .champions_grassy_terrain import validate
            issues += validate(self)
            from .champions_protean_curse import validate
            issues += validate(self)
            from .champions_eject_button_order import validate
            issues += validate(self)
            from .champions_dragon_tail_berry import validate
            issues += validate(self)
            from .champions_howl import validate
            issues += validate(self)
            from .native_champions_protect import validate
            issues += validate(self)
            from .piercing_drill import validate
            issues += validate(self)
            from .native_mortal_spin import validate
            issues += validate(self)
            from .dex_alias_guard import validate
            issues += validate(self)
            from .malignant_chain_hook import validate
            issues += validate(self)
            from .ruination_hook import validate
            issues += validate(self)
            from .orichalcum_pulse import validate
            issues += validate(self)
        if self.species_native_limits is not None:
            issues += self.species_native_limits.validate()
            from .capacity import current_counts
            from .species_native_limits import LIMITS
            count = current_counts(self.rom)["species"]
            expected = max(1200, 1199 + count)
            if any(int.from_bytes(self.rom.read(at, 4), "little") != expected for at in LIMITS):
                issues.append({"severity": "error", "message": "Species native limits do not match expanded capacity"})
        base = self.directory / "base.gba"
        if not base.exists() or hashlib.sha256(base.read_bytes()).hexdigest() != self.rom.sha256:
            issues.append({"severity": "error", "message": "Base backup missing or changed"})
        return issues

    def _destination(self, output):
        output = Path(output).resolve()
        if output in {self.source_path, self.directory / "base.gba", self.directory / "project.json"}:
            raise RomError("Cannot overwrite original ROM, backup, or project journal")
        if output.exists():
            raise RomError("Output already exists; choose a new filename")
        return output

    def build(self, output):
        output = self._destination(output)
        report_path = self._destination(Path(str(output) + ".build.json"))
        if self.wild_encounters is not None:
            from .native_trainer_integrity import refresh_if_installed
            refresh_if_installed(self)
        validation = self.validate()
        errors = [issue["message"] for issue in validation if issue["severity"] == "error"]
        if errors:
            raise RomError("Build blocked: " + "; ".join(errors[:12]))
        self.save()
        result = atomic_write(output, bytes(self.rom.data))
        report = {"source_sha256": self.rom.sha256,
                  "output_sha256": hashlib.sha256(self.rom.data).hexdigest(),
                  "transactions": len(self.rom.history), "validation": validation}
        atomic_write(report_path, _json_bytes(report))
        return result

    def create_patch(self, output, format="bps"):
        if self.rom._pending is not None:
            raise RomError("Finish the current transaction before creating a patch")
        if format not in {"ips", "bps"}:
            raise RomError("Patch format must be ips or bps")
        output = self._destination(output)
        if self.wild_encounters is not None:
            from .native_trainer_integrity import refresh_if_installed
            refresh_if_installed(self)
        if any(i["severity"] == "error" for i in self.validate()):
            raise RomError("Validation errors block patch generation")
        if format == "bps":
            metadata = _json_bytes({"format": "gba-project-patch-1", "source_sha256": self.rom.sha256,
                                    "target_sha256": hashlib.sha256(self.rom.data).hexdigest(),
                                    "allocations": self.rom.allocations,
                                    "recycled_ranges": self.rom.recycled_ranges})
            data = patches.create_bps(self.rom.source, self.rom.data, metadata)
        else:
            if self.rom.allocations or self.rom.recycled_ranges:
                raise RomError("Use BPS to preserve verified allocation metadata")
            data = patches.create_ips(self.rom.source, self.rom.data)
        return atomic_write(output, data)

    def apply_patch(self, path):
        path = Path(path)
        if path.stat().st_size > patches.MAX_PATCH_SIZE:
            raise RomError("Patch exceeds supported size")
        with path.open("rb") as stream:
            patch = stream.read(patches.MAX_PATCH_SIZE + 1)
        if patch.startswith(b"BPS1"):
            target = patches.apply_bps(bytes(self.rom.data), patch)
        elif patch.startswith(b"PATCH"):
            target = patches.apply_ips(bytes(self.rom.data), patch)
        else:
            raise RomError("Unknown patch format")
        if len(target) != len(self.rom.data):
            raise RomError("This project cannot change ROM size without verified adapter expansion rules")
        allocations = self.rom.allocations.copy()
        recycled = self.rom.recycled_ranges.copy()
        if patch.startswith(b"BPS1"):
            raw_metadata = patches.read_bps_metadata(patch)
            try:
                metadata = json.loads(raw_metadata) if raw_metadata else None
            except (ValueError, UnicodeError, RecursionError):
                metadata = None
            if isinstance(metadata, dict) and metadata.get("format") == "gba-project-patch-1":
                if (metadata.get("source_sha256") != self.rom.sha256
                        or metadata.get("target_sha256") != hashlib.sha256(target).hexdigest()):
                    raise RomError("BPS project metadata fingerprint differs")
                allocations = metadata.get("allocations")
                if "recycled_ranges" in metadata:
                    if getattr(self, "space_recovery", None) is not None:
                        self.space_recovery.authorize_owned()
                    recycled = metadata["recycled_ranges"]
                    self._check_recycled(recycled)
                    recycled = [tuple(pair) for pair in recycled]
                self._check_allocations(allocations, recycled)
                allocations = [tuple(pair) for pair in allocations]

        def write_range(start, end):
            if not self.rom._writable(start, end):
                self.resources.authorize_patch_region(start, end)
            self.rom.write(start, target[start:end])

        with self.rom.transaction(f"Apply patch {Path(path).name}"):
            self.rom.allocations = allocations
            start = None
            for at, (old, new) in enumerate(zip(self.rom.data, target)):
                if old != new and start is None:
                    start = at
                elif old == new and start is not None:
                    write_range(start, at)
                    start = None
            if start is not None:
                write_range(start, len(target))
            self.rom.recycled_ranges = recycled
            if any(i["severity"] == "error" for i in self.validate()):
                raise RomError("Patch violates adapter validation")

    def export_table(self, table, output):
        records = self.adapter.records(table)
        output = self._destination(output)
        if output.suffix.lower() == ".json":
            data = _json_bytes({"format": 1, "table": table, "source_sha256": self.rom.sha256, "records": records})
        elif output.suffix.lower() == ".csv":
            stream = io.StringIO(newline="")
            if records:
                writer = csv.DictWriter(stream, fieldnames=list(records[0]))
                writer.writeheader()
                for record in records:
                    writer.writerow({k: json.dumps(v, ensure_ascii=False) for k, v in record.items()})
            data = stream.getvalue().encode("utf-8-sig")
        else:
            raise RomError("Export filename must end in .json or .csv")
        return atomic_write(output, data)

    def import_table(self, table, path):
        path = Path(path)
        if path.stat().st_size > 16 * 1024 * 1024:
            raise RomError("Table import is too large")
        if path.suffix.lower() == ".json":
            document = json.loads(path.read_text(encoding="utf-8-sig"))
            if not isinstance(document, dict) or document.get("format") != 1 or document.get("table") != table or document.get("source_sha256") != self.rom.sha256:
                raise RomError("Import table, format, or ROM fingerprint does not match")
            records = document["records"]
        elif path.suffix.lower() == ".csv":
            with path.open(encoding="utf-8-sig", newline="") as stream:
                reader = csv.DictReader(stream)
                if not reader.fieldnames or len(set(reader.fieldnames)) != len(reader.fieldnames):
                    raise RomError("CSV needs unique column names")
                records = []
                for row in reader:
                    if None in row or any(v is None for v in row.values()):
                        raise RomError("CSV row width differs from header")
                    parsed = {}
                    for k, v in row.items():
                        try:
                            parsed[k] = json.loads(v)
                        except json.JSONDecodeError:
                            parsed[k] = v
                    records.append(parsed)
        else:
            raise RomError("Import must be JSON or CSV")
        if not isinstance(records, list):
            raise RomError("Import records must be a list")
        seen = set()
        with self.rom.transaction(f"Import {table} from {path.name}"):
            for record in records:
                if not isinstance(record, dict) or type(record.get("id")) is not int or record["id"] in seen:
                    raise RomError("Each import record needs a unique integer id")
                fields = dict(record)
                index = fields.pop("id")
                seen.add(index)
                current = self.adapter.get_record(table, index)
                # Read-only display fields may roundtrip, but may not be changed.
                fields = {k: v for k, v in fields.items() if k not in current or current[k] != v}
                self.adapter.update_record(table, index, fields)
            errors = [i for i in self.adapter.validate() if i["severity"] == "error"]
            if errors:
                raise RomError("Imported data fails validation: " + str(errors[:3]))
        return len(records)
