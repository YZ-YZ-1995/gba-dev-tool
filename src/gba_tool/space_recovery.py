"""Read-only, fingerprint-locked lossless resource relocation plan.

The plan uses byte-identical duplicate assets and an owned icon bank.  It never
infers free space from a byte pattern.  Frame constant folding is a separate,
reviewed prerequisite; this module grants no write or allocation permission.
"""

import struct

from .rom import GBA_BASE, RomError
from .resource_manager import VERIFIED_SHA256
from .word_scan import word_sites


BOOTSTRAP = (0x1110C00, 0x111C800)
ICON_IDS = tuple(range(507, 554))
SHARED_ICON_ID = 546
FRAME_ICON_SLOTS = (0xF52444, 0xF52844)
# Exact source owners; every four-byte interior-address byte match was reviewed.
# The only non-base matches are inside the two LZ10 image streams below.
MAPPING_OWNERS = {
    "front_anim": (0xF468C0, 0xF46D70),
    "front_delay": (0xF46D70, 0xF47220),
    "regional": (0xF51630, 0xF51F90),
}
MAPPING_COMPRESSED_MATCHES = (
    (0x1585E44, 0xF468C0 + 603, 0x15855A4, 0x1586074),
    (0x12B372A, 0xF51630 + 211, 0x12B3094, 0x12B3852),
)
# Every victim has exactly one source-table pointer, no overlapping source
# resource, and a donor with an identical compressed/raw payload byte for byte.
DUPLICATES = (
    ("front_sprite", 702, 0x1307198), ("front_sprite", 976, 0x1307198),
    ("front_sprite", 978, 0x1307198), ("front_sprite", 881, 0xBFE3F4),
    ("front_sprite", 886, 0xBFE3F4),
    *(("front_sprite", species, 0xBE0B60) for species in
      (1055, 1054, 1051, 1056, 1040, 1048, 1041, 1046,
       1050, 1043, 1053, 1042, 1052, 1044, 1047, 1049)),
    ("back_sprite", 702, 0x13212A4), ("back_sprite", 976, 0x13212A4),
    ("back_sprite", 978, 0x13212A4),
    *(("icon", species, 0xF56B20) for species in range(875, 891)),
    ("icon", 711, 0x343B54), ("icon", 1045, 0xBF6D68),
    ("icon", 1046, 0xBF6D68), ("icon", 1054, 0xBF817C),
)


def _matches(data, offset):
    return list(word_sites(data, GBA_BASE + offset))


class SourceSpaceRecovery:
    def __init__(self, rom, adapter, resources):
        if rom.sha256 != VERIFIED_SHA256 or resources.rom is not rom:
            raise RomError("Resource recovery requires the exact verified UE55 source")
        self.rom, self.adapter, self.resources = rom, adapter, resources
        from .frame_compaction import FrameCompaction
        self.frames = FrameCompaction(rom)
        from .learnset_recovery import LearnsetRecovery
        self.learnsets = LearnsetRecovery(rom, adapter, resources)
        from .extra_duplicate_recovery import ExtraDuplicateRecovery
        self.extra_duplicates = ExtraDuplicateRecovery(rom, adapter, resources, self._authorize)
        from .duplicate_icon_recovery import DuplicateIconRecovery
        self.duplicate_icon = DuplicateIconRecovery(rom, adapter, resources, self._authorize)
        from .second_duplicate_icon_recovery import SecondDuplicateIconRecovery
        self.second_duplicate_icon = SecondDuplicateIconRecovery(rom, adapter, resources, self._authorize)
        from .duplicate_back_recovery import DuplicateBackRecovery
        self.duplicate_back = DuplicateBackRecovery(rom, adapter, resources, self._authorize)
        from .second_back_recovery import SecondBackRecovery
        self.second_back = SecondBackRecovery(rom, adapter, resources, self._authorize)
        from .shared_back_recovery import SharedBackRecovery
        self.shared_back = SharedBackRecovery(rom, adapter, resources, self._authorize)
        from .typed_back_recovery import TypedBackRecovery
        self.typed_back = TypedBackRecovery(rom, adapter, resources, self._authorize)
        from .reserved_icon_recovery import ReservedIconRecovery
        self.reserved_icon = ReservedIconRecovery(rom, adapter, resources, self._authorize)
        from .music_back_recovery import MusicBackRecovery
        self.music_back = MusicBackRecovery(rom, adapter, resources, self._authorize)
        from .mirror_music_back_recovery import MirrorMusicBackRecovery
        self.mirror_music_back = MirrorMusicBackRecovery(rom, adapter, resources, self._authorize)
        from .recompressed_front536_recovery import RecompressedFront536Recovery
        self.recompressed_front536 = RecompressedFront536Recovery(rom, adapter, resources, self._authorize)
        from .recompressed_back1165_recovery import RecompressedBack1165Recovery
        self.recompressed_back1165 = RecompressedBack1165Recovery(rom, adapter, resources, self._authorize)
        from .recompressed_back718_recovery import RecompressedBack718Recovery
        from .recompressed_back1032_recovery import RecompressedBack1032Recovery
        from .recompressed_back1080_recovery import RecompressedBack1080Recovery
        from .recompressed_back1008_recovery import RecompressedBack1008Recovery
        from .recompressed_back1088_recovery import RecompressedBack1088Recovery
        from .recompressed_back835_recovery import RecompressedBack835Recovery
        from .recompressed_front849_recovery import RecompressedFront849Recovery
        from .recompressed_front974_recovery import RecompressedFront974Recovery
        from .recompressed_back993_recovery import RecompressedBack993Recovery
        from .recompressed_back1112_recovery import RecompressedBack1112Recovery
        from .recompressed_front1172_recovery import RecompressedFront1172Recovery
        from .recompressed_back1162_recovery import RecompressedBack1162Recovery
        from .recompressed_front453_recovery import RecompressedFront453Recovery
        from .recompressed_front267_recovery import RecompressedFront267Recovery
        from .repacked_sprites15e78_recovery import RepackedSprites15e78Recovery
        from .duplicate_map4517_recovery import DuplicateMap4517Recovery
        from .duplicate_map451c_recovery import DuplicateMap451cRecovery
        from .duplicate_mapaeec_recovery import DuplicateMapaeecRecovery
        from .duplicate_mapad49_recovery import DuplicateMapad49Recovery
        from .duplicate_map4270_recovery import DuplicateMap4270Recovery
        from .duplicate_mapadf4_recovery import DuplicateMapadf4Recovery
        from .duplicate_maps252_recovery import DuplicateMapa545Recovery, DuplicateMapa61fRecovery, DuplicateMapa7e7Recovery
        from .near_move_text_recovery import NearMoveTextRecovery
        from .retired_move_traits_recovery import RetiredMoveTraitsRecovery
        from .compressed_map_rows import CompressedMapRowsRecovery
        from .native_raw_tilesets import NativeRawTilesetRecovery
        from .native_shorter_lz_tail import (
            NativeRawTilesetSuffixRecovery, NativeShorterLzTailRecovery, NativeStockBackgroundTailRecovery,
            NativeTilesetCallbackGapRecovery, NativeTilesetExtendedGapRecovery,
        )
        from .shared_tileset_windows import SharedTilesetWindowsRecovery
        from .stock_sprite_tails import StockSpriteTailRecovery
        from .stock_sprite_tails_next53 import StockSpriteTailBatchRecovery
        from .stock_sprite_tails_next55 import StockSpriteTailSupplementRecovery
        from .native_frame_padding import FRAME_PADDING_EXTENSIONS, NativeFramePaddingRecovery, NativeFramePaddingSecondRecovery
        from .native_secondary_palette_gap import (
            NEXT58_PALETTE_GAPS, NEXT59_PALETTE_GAPS, NEXT61_PALETTE_GAPS, NativeSecondaryPaletteGapRecovery,
        )
        from .native_secondary_palette_batch import NEXT62_PALETTE_BATCHES
        from .native_map_event_padding import NativeMapEventPaddingRecovery
        from .native_stock_padding_next63 import NEXT63_STOCK_PADDING
        from .native_stock_padding_next64 import NEXT64_STOCK_PADDING
        from .native_stock_padding_next65 import NEXT65_STOCK_PADDING
        from .native_stock_padding_next66 import NEXT66_STOCK_PADDING
        from .native_stock_padding_next68 import NEXT68_STOCK_PADDING
        from .native_stock_padding_next70 import NEXT70_STOCK_PADDING
        from .native_stock_padding_next72 import NEXT72_STOCK_PADDING
        from .native_stock_padding_next73 import NEXT73_STOCK_PADDING
        from .native_stock_padding_next76 import NEXT76_STOCK_PADDING
        from .native_stock_padding_next77 import NEXT77_STOCK_PADDING
        from .native_stock_frame_tails_next77 import NEXT77_FRAME_TAILS
        from .stock_sprite_tails_next77 import StockSpriteTailNext77Recovery
        from .stock_sprite_tails_extra_next77 import StockSpriteTailExtraNext77Recovery
        from .stock_sprite_tails_next78 import StockSpriteTailNext78Recovery
        from .duplicate_maps_next78_recovery import DuplicateMapsNext78Recovery
        from .duplicate_map_next87_recovery import DuplicateMapNext87Recovery
        from .duplicate_map_next88_recovery import DuplicateMapNext88Recovery
        from .native_stock_padding_next80 import NEXT80_STOCK_PADDING
        from .native_stock_padding_next86 import NativeMapEventPaddingNext86Recovery
        from .compressed_map_rows_next81 import CompressedMapRowsNext81Recovery
        from .compressed_map_rows_next86 import (
            CompressedMapRowsNext86ExtraRecovery, CompressedMapRowsNext86Recovery, CompressedMapRowsNext86RouteRecovery,
        )
        from .compressed_map_rows_next87 import CompressedMapRowsNext87Recovery
        from .native_item_icon_space import ITEM_ICON_SPACE_RECOVERIES
        from .compressed_map_rows_extra import (
            CompressedMapRowsExtraRecovery, CompressedMapRowsIndigoRecovery, CompressedMapRowsKitakamiRecovery,
            CompressedMapRowsLargeRowRecovery, CompressedMapRowsNext55Recovery, CompressedMapRowsRetiredGraphicsRecovery,
            CompressedMapRowsPaldeaRecovery, CompressedMapRowsPostgameAuxRecovery,
            CompressedMapRowsRouteBatchRecovery, CompressedMapRowsRouteExtraRecovery, CompressedMapRowsSupportRecovery,
            CompressedMapRowsSupportBatchRecovery, CompressedMapRowsSupportExtraRecovery,
        )
        self.near_move_text = NearMoveTextRecovery(rom, adapter, resources, self._authorize)
        self.extra_recompressed_sprites = [cls(rom, adapter, resources, self._authorize) for cls in
                                        (RecompressedBack718Recovery, RecompressedBack1032Recovery,
                                         RecompressedBack1080Recovery, RecompressedFront1172Recovery,
                                         RecompressedBack1162Recovery, RecompressedBack1008Recovery,
                                         RecompressedBack1088Recovery, RecompressedBack835Recovery,
                                         RecompressedFront849Recovery, RecompressedBack993Recovery,
                                         RecompressedFront974Recovery, RecompressedBack1112Recovery,
                                         RecompressedFront453Recovery, RepackedSprites15e78Recovery,
                                         DuplicateMap4517Recovery, RecompressedFront267Recovery,
                                         DuplicateMap451cRecovery, DuplicateMapaeecRecovery,
                                         DuplicateMapad49Recovery, DuplicateMapa545Recovery,
                                         DuplicateMapa61fRecovery, DuplicateMap4270Recovery, DuplicateMapa7e7Recovery,
                                         DuplicateMapadf4Recovery, RetiredMoveTraitsRecovery,
                                         CompressedMapRowsRecovery, CompressedMapRowsExtraRecovery,
                                         CompressedMapRowsPaldeaRecovery, CompressedMapRowsKitakamiRecovery,
                                         CompressedMapRowsIndigoRecovery, NativeRawTilesetRecovery,
                                         SharedTilesetWindowsRecovery, CompressedMapRowsPostgameAuxRecovery,
                                         CompressedMapRowsSupportRecovery, CompressedMapRowsRouteBatchRecovery,
                                         CompressedMapRowsRouteExtraRecovery, CompressedMapRowsSupportBatchRecovery,
                                         CompressedMapRowsSupportExtraRecovery, CompressedMapRowsLargeRowRecovery,
                                         StockSpriteTailRecovery, NativeShorterLzTailRecovery,
                                         NativeRawTilesetSuffixRecovery, StockSpriteTailBatchRecovery,
                                         CompressedMapRowsRetiredGraphicsRecovery, NativeTilesetCallbackGapRecovery,
                                         NativeStockBackgroundTailRecovery, NativeTilesetExtendedGapRecovery,
                                         CompressedMapRowsNext55Recovery, StockSpriteTailSupplementRecovery,
                                         NativeFramePaddingRecovery, NativeFramePaddingSecondRecovery,
                                         *FRAME_PADDING_EXTENSIONS, NativeSecondaryPaletteGapRecovery,
                                         *NEXT58_PALETTE_GAPS, *NEXT59_PALETTE_GAPS, *NEXT61_PALETTE_GAPS,
                                         *NEXT62_PALETTE_BATCHES, NativeMapEventPaddingRecovery, *NEXT63_STOCK_PADDING,
                                         *NEXT64_STOCK_PADDING, *NEXT65_STOCK_PADDING,
                                         *NEXT66_STOCK_PADDING, *NEXT68_STOCK_PADDING, *NEXT70_STOCK_PADDING,
                                         *NEXT72_STOCK_PADDING, *NEXT73_STOCK_PADDING, *NEXT76_STOCK_PADDING,
                                         *NEXT77_STOCK_PADDING, *NEXT77_FRAME_TAILS,
                                         StockSpriteTailNext77Recovery, StockSpriteTailExtraNext77Recovery,
                                         StockSpriteTailNext78Recovery, DuplicateMapsNext78Recovery,
                                         *NEXT80_STOCK_PADDING, CompressedMapRowsNext81Recovery,
                                         *ITEM_ICON_SPACE_RECOVERIES, NativeMapEventPaddingNext86Recovery,
                                         CompressedMapRowsNext86Recovery, CompressedMapRowsNext86ExtraRecovery,
                                         CompressedMapRowsNext86RouteRecovery, CompressedMapRowsNext87Recovery,
                                         DuplicateMapNext87Recovery, DuplicateMapNext88Recovery)]
        self._plan = None

    def prepare(self):
        """Return an exact source plan, without mutating the ROM or permissions."""
        if self._plan is not None:
            return self._plan
        source, resources = self.rom.source, self.resources
        from .resources import _decode_lz77
        for start, end, size in ((0xF9F1E0, 0xFA0A59, 16384),
                                 (0x12EFE58, 0x12F0177, 2048),
                                 (0x1453A00, 0x1453EDB, 2048)):
            decoded, consumed = _decode_lz77(source[start:end], 0x10000, allow_overrun=True)
            if len(decoded) != size or consumed != end - start:
                raise RomError("Reviewed compressed false-pointer evidence differs")
        from .capacity import MAPPING_TABLES
        for name, (start, end) in MAPPING_OWNERS.items():
            entry = MAPPING_TABLES[name]
            if start != entry["base"] or end != start + entry["rows"] * entry["stride"]:
                raise RomError("Reviewed mapping source owner differs")
            if _matches(source, start) != list(entry["refs"]):
                raise RomError("Reviewed mapping base references differ")
        for at, target, start, end in MAPPING_COMPRESSED_MATCHES:
            decoded, consumed = _decode_lz77(source[start:end], 0x10000, allow_overrun=True)
            if len(decoded) != 4096 or consumed != end - start or not start <= at < end - 3:
                raise RomError("Reviewed mapping compressed image differs")
            if struct.unpack_from("<I", source, at)[0] != GBA_BASE + target:
                raise RomError("Reviewed mapping compressed byte coincidence differs")
        spans = resources._source_intervals()
        if any(a < end and start < b for start, end in MAPPING_OWNERS.values() for a, b in spans):
            raise RomError("Reviewed mapping owner overlaps a source image resource")
        duplicates, copies, pointers, owners = [], [], [], []
        for kind, species, donor in DUPLICATES:
            asset = resources._asset(species, kind, source=True)
            start, size = asset["offset"], asset["size"]
            end = start + size
            if size < 1024 or source[donor:donor + size] != asset["data"]:
                raise RomError("Recovery duplicate payload evidence differs")
            if (start, end) not in spans or any(
                    a != start and a < end and start < b for a, b in spans):
                raise RomError("Recovery duplicate overlaps another resource")
            at = asset["pointer_offset"]
            if _matches(source, start) != [at]:
                raise RomError("Recovery duplicate has an unreviewed direct reference")
            duplicates.append({"kind": kind, "species_id": species,
                               "start": start, "end": end, "donor": donor,
                               "pointer_offset": at})
            pointers.append({"offset": at, "before": start, "after": donor})
            owners.append((start, end))
        targets = sorted([entry["start"] for entry in duplicates] + list(FRAME_ICON_SLOTS))
        if len(targets) != len(ICON_IDS) - 1:
            raise RomError("Recovery source profile has the wrong icon capacity")
        target_index = 0
        for species in ICON_IDS:
            asset = resources._asset(species, "icon", source=True)
            start, at = asset["offset"], asset["pointer_offset"]
            expected = BOOTSTRAP[0] + (species - ICON_IDS[0]) * 1024
            matches = _matches(source, start)
            extra = [match for match in matches if match != at and match != 0x1453CC0
                     and not any(a <= match and match + 4 <= b for a, b in spans)]
            if start != expected or asset["size"] != 1024 or at not in matches or extra:
                raise RomError("Recovery icon-bank layout or direct-reference evidence differs")
            if any(a != start and a < start + 1024 and start < b for a, b in spans):
                raise RomError("Recovery icon overlaps another source resource")
            owners.append((start, start + 1024))
            if species == SHARED_ICON_ID:
                target = 0xF56B20
                if source[target:target + 1024] != asset["data"]:
                    raise RomError("Recovery final icon is not the reviewed duplicate")
            else:
                target = targets[target_index]
                target_index += 1
                copies.append({"species_id": species, "source": start,
                               "target": target, "size": 1024})
            pointers.append({"offset": at, "before": start, "after": target})
        if BOOTSTRAP[1] - BOOTSTRAP[0] != len(ICON_IDS) * 1024:
            raise RomError("Recovery bootstrap extent differs")
        self._plan = {"source_sha256": VERIFIED_SHA256, "read_only": True,
                "bootstrap": list(BOOTSTRAP), "allocation_bytes": BOOTSTRAP[1] - BOOTSTRAP[0],
                "duplicates": duplicates, "copies": copies, "pointer_changes": pointers,
                "source_owners": [list(span) for span in sorted(owners)],
                "frame_icon_slots": list(FRAME_ICON_SLOTS),
                "requires_frame_constant_folding": True,
                "mapping_source_owners": {name: list(span) for name, span in MAPPING_OWNERS.items()},
                "mapping_compressed_byte_matches": [list(entry) for entry in MAPPING_COMPRESSED_MATCHES],
                "pointer_audit": {
                    "direct_base_references": "Resource-table cells; two reviewed compressed-data coincidences are retained verbatim",
                    "compressed_base_false_matches": [
                        {"offset": 0x12B1ADD, "target": 0x1114C00,
                         "compressed_stream": [0x12B1AD0, 0x12B1AF9],
                         "owner": "Current normal-palette compressed stream"},
                        {"offset": 0x1453CC0, "target": 0x1117000,
                         "compressed_stream": [0x1453A00, 0x1453EDB], "decoded_size": 2048,
                         "owner": "Unreferenced legacy LZ10 image stream; review required"},
                    ],
                    "native_literal_false_matches": [
                        {"literal": 0xFA0018, "target": 0x1112242,
                         "compressed_stream": [0xF9F1E0, 0xFA0A59], "decoded_size": 16384},
                        {"literal": 0x12EFFE4, "target": 0x1115403,
                         "compressed_stream": [0x12EFE58, 0x12F0177], "decoded_size": 2048},
                    ],
                    "limitation": "Raw interior byte matches are not pointer declarations; retain them verbatim.",
                }}
        return self._plan

    @property
    def active(self):
        return self.frames.active

    def _table_owners(self):
        from .species_addition import TABLES
        from . import move_addition as moves, ability_addition as abilities
        from . import item_addition as items, egg_expansion as eggs
        groups = [("species_addition", [(a, a + 1200 * stride) for a, stride in TABLES.values()]),
                  ("move_addition", [(moves.STATS, moves.STATS + 938 * 12),
                                     (moves.NAMES, moves.NAMES + 938 * 13),
                                     (moves.DESCRIPTIONS, moves.DESCRIPTIONS + 937 * 4)]),
                  ("ability_addition", [(abilities.NAME_TABLE, abilities.NAME_TABLE + 342 * 13),
                                        (abilities.DESCRIPTION_TABLE, abilities.DESCRIPTION_TABLE + 342 * 4)]),
                  ("item_addition", [(items.ICON_TABLE, items.ICON_TABLE + 800 * 8)]),
                  ("item_records", [(items.ITEM_TABLE, items.ICON_TABLE)]),
                  ("egg_expansion", [(eggs.SOURCE_OFFSET, eggs.SOURCE_OFFSET + eggs.SOURCE_WORDS * 2)])]
        groups += [("species_mapping." + name, [span]) for name, span in MAPPING_OWNERS.items()]
        return groups

    def _authorize(self, start, end):
        cursor = start
        for a, b, _ in sorted(self.rom.regions):
            if b <= cursor or a >= end:
                continue
            if cursor < a:
                self.rom.authorize(cursor, a, "UE55 verified retired source owner")
            cursor = max(cursor, b)
        if cursor < end:
            self.rom.authorize(cursor, end, "UE55 verified retired source owner")

    def authorize_owned(self):
        from .frame_compaction import FREED_SPAN
        for start, end in self.prepare()["source_owners"] + [list(FREED_SPAN)]:
            self._authorize(start, end)
        for _, spans in self._table_owners():
            for start, end in spans:
                self._authorize(start, end)
        for start, end in self.learnsets.prepare()["owners"]:
            self._authorize(start, end)
        for start, end in self.extra_duplicates.prepare()["owners"]:
            self._authorize(start, end)
        for start, end in self.duplicate_icon.prepare()["owners"]:
            self._authorize(start, end)
        for start, end in self.second_duplicate_icon.prepare()["owners"]:
            self._authorize(start, end)
        for start, end in self.duplicate_back.prepare()["owners"]:
            self._authorize(start, end)
        for start, end in self.second_back.prepare()["owners"]:
            self._authorize(start, end)
        for start, end in self.shared_back.prepare()["owners"]:
            self._authorize(start, end)
        for start, end in self.typed_back.prepare()["owners"]:
            self._authorize(start, end)
        for start, end in self.reserved_icon.prepare()["owners"]:
            self._authorize(start, end)
        for start, end in self.music_back.prepare()["owners"]:
            self._authorize(start, end)
        for start, end in self.mirror_music_back.prepare()["owners"]:
            self._authorize(start, end)
        for start, end in self.recompressed_front536.prepare()["owners"]:
            self._authorize(start, end)
        for start, end in self.recompressed_back1165.prepare()["owners"]:
            self._authorize(start, end)
        for recovery in self.extra_recompressed_sprites:
            for start, end in recovery.prepare()["owners"]:
                self._authorize(start, end)
        for start, end in self.near_move_text.prepare()["owners"]:
            self._authorize(start, end)
        from . import native_startup_notice
        native_startup_notice.authorize_owned(self.rom, self._authorize)

    def activate(self):
        """Losslessly replace duplicate resources and recover the owned icon bank."""
        from .frame_compaction import FREED_SPAN
        if self.active:
            errors = self.validate()
            if errors:
                raise RomError(errors[0]["message"])
            return self.prepare()
        plan, source = self.prepare(), self.rom.source
        self.authorize_owned()
        for start, end in plan["source_owners"]:
            if self.rom.read(start, end - start) != source[start:end]:
                raise RomError("自动空间回收涉及的资源已被编辑，无法按原始资源方案搬迁")
        for entry in plan["duplicates"]:
            donor, size = entry["donor"], entry["end"] - entry["start"]
            if self.rom.read(donor, size) != source[donor:donor + size]:
                raise RomError("自动空间回收使用的相同资源模板已被编辑")
        if self.rom.read(0xF56B20, 1024) != source[0xF56B20:0xF56F20]:
            raise RomError("自动空间回收使用的图标模板已被编辑")
        for change in plan["pointer_changes"]:
            if self.rom.pointer(change["offset"]) != change["before"]:
                raise RomError("自动空间回收涉及的资源指针已被修改")
        # Preserve user-created aliases by refusing a source plan with extra live
        # resource cells. Pixel coincidences are never rewritten as pointers.
        selected = {change["before"] for change in plan["pointer_changes"]}
        expected = {offset: {change["offset"] for change in plan["pointer_changes"]
                             if change["before"] == offset} for offset in selected}
        actual = {offset: set() for offset in selected}
        for kind in ("front_sprite", "back_sprite", "normal_palette", "shiny_palette", "icon"):
            for species in range(getattr(self.adapter, "species_count", 1200)):
                at = self.resources._pointer_at(species, kind)
                target = int.from_bytes(self.rom.read(at, 4), "little") - GBA_BASE
                if target in actual:
                    actual[target].add(at)
        if actual != expected:
            raise RomError("自动空间回收涉及用户新增的共享资源引用，请先撤销相关资源复制")
        with self.rom.transaction("Recover verified duplicate-resource space"):
            self.frames.apply()
            for change in plan["pointer_changes"][:len(plan["duplicates"])]:
                self.rom.write_pointer(change["offset"], change["after"])
            for entry in plan["duplicates"]:
                self.rom.recycle(entry["start"], entry["end"])
            self.rom.recycle(FREED_SPAN[0], FRAME_ICON_SLOTS[-1] + 1024)
            for copy in plan["copies"]:
                target = self.rom.allocate(copy["size"], at=copy["target"])
                self.rom.write(target, source[copy["source"]:copy["source"] + copy["size"]])
            for change in plan["pointer_changes"][len(plan["duplicates"]):]:
                self.rom.write_pointer(change["offset"], change["after"])
            self.rom.recycle(*BOOTSTRAP)
            self.rom.recycle(FRAME_ICON_SLOTS[-1] + 1024, FREED_SPAN[1])
            errors = self.validate()
            if errors:
                raise RomError(errors[0]["message"])
        return plan

    def retire_tables(self, spans):
        """Clear only reviewed source owners, keeping already allocated portions."""
        allowed = {span for _, group in self._table_owners() for span in group}
        for start, end in spans:
            if (start, end) not in allowed:
                raise RomError("Table retirement requires an exact reviewed source owner")
            cursor = start
            for a, b in sorted(self.rom.recycled_ranges + self.rom.allocations):
                if b <= cursor or a >= end:
                    continue
                if cursor < a:
                    self.rom.recycle(cursor, a)
                cursor = max(cursor, b)
            if cursor < end:
                self.rom.recycle(cursor, end)

    def validate(self, *, progress=None):
        try:
            if progress:
                progress("正在校验原始素材与回收空间…")
            issues = self.frames.validate()
            if issues:
                return issues
            allowed = []
            if self.active:
                from .frame_compaction import FREED_SPAN
                allowed += [tuple(span) for span in self.prepare()["source_owners"]] + [FREED_SPAN]
                if not any(a <= BOOTSTRAP[0] and BOOTSTRAP[1] <= b for a, b in self.rom.recycled_ranges):
                    raise RomError("Resource recovery is active without its retired icon bank")
            if self.learnsets.active:
                issues = self.learnsets.validate()
                if issues:
                    return issues
                allowed += self.learnsets.prepare()["owners"]
            issues = self.extra_duplicates.validate()
            if issues:
                return issues
            if self.extra_duplicates.active:
                allowed += self.extra_duplicates.prepare()["owners"]
            issues = self.duplicate_icon.validate()
            if issues:
                return issues
            if self.duplicate_icon.active:
                allowed += self.duplicate_icon.prepare()["owners"]
            issues = self.second_duplicate_icon.validate()
            if issues:
                return issues
            if self.second_duplicate_icon.active:
                allowed += self.second_duplicate_icon.prepare()["owners"]
            issues = self.duplicate_back.validate()
            if issues:
                return issues
            if self.duplicate_back.active:
                allowed += self.duplicate_back.prepare()["owners"]
            issues = self.second_back.validate()
            if issues:
                return issues
            if self.second_back.active:
                allowed += self.second_back.prepare()["owners"]
            issues = self.shared_back.validate()
            if issues:
                return issues
            if self.shared_back.active:
                allowed += self.shared_back.prepare()["owners"]
            issues = self.typed_back.validate()
            if issues:
                return issues
            if self.typed_back.active:
                allowed += self.typed_back.prepare()["owners"]
            issues = self.reserved_icon.validate()
            if issues:
                return issues
            if self.reserved_icon.active:
                allowed += self.reserved_icon.prepare()["owners"]
            issues = self.music_back.validate()
            if issues:
                return issues
            if self.music_back.active:
                allowed += self.music_back.prepare()["owners"]
            issues = self.mirror_music_back.validate()
            if issues:
                return issues
            if self.mirror_music_back.active:
                allowed += self.mirror_music_back.prepare()["owners"]
            issues = self.recompressed_front536.validate()
            if issues:
                return issues
            if self.recompressed_front536.active:
                allowed += self.recompressed_front536.prepare()["owners"]
            issues = self.recompressed_back1165.validate()
            if issues:
                return issues
            if self.recompressed_back1165.active:
                allowed += self.recompressed_back1165.prepare()["owners"]
            for index, recovery in enumerate(self.extra_recompressed_sprites, start=1):
                if progress:
                    progress(f"正在校验压缩资源（{index}/{len(self.extra_recompressed_sprites)}）…")
                issues = recovery.validate()
                if issues:
                    return issues
                if recovery.active:
                    allowed += recovery.prepare()["owners"]
            issues = self.near_move_text.validate()
            if issues:
                return issues
            if self.near_move_text.active:
                allowed += self.near_move_text.prepare()["owners"]
            from . import native_startup_notice
            issues = native_startup_notice.validate(self.rom)
            if issues:
                return issues
            if native_startup_notice.is_retired(self.rom):
                allowed += [(start, end) for _, start, end, _ in native_startup_notice.OWNERS]
            if progress:
                progress("正在校验已回收的图标与音频空间…")
            from . import legacy_static_icon_compaction, legacy_static_icon_compaction2, legacy_static_icon_compaction3, legacy_static_icon_compaction4, legacy_static_icon_compaction5, legacy_static_icon_compaction6
            for compact in (legacy_static_icon_compaction, legacy_static_icon_compaction2, legacy_static_icon_compaction3, legacy_static_icon_compaction4, legacy_static_icon_compaction5, legacy_static_icon_compaction6):
                issues = compact.validate(self)
                if issues:
                    return issues
                if compact.approved_references(self.rom):
                    allowed += [(row["offset"], row["offset"] + 1024)
                                for row in compact.plan()["rows"]]
            from . import legacy_icon_padding_recovery6
            issues = legacy_icon_padding_recovery6.validate(self)
            if issues:
                return issues
            allowed += legacy_icon_padding_recovery6.owners(self.rom)
            from . import legacy_icon_padding_recovery
            issues = legacy_icon_padding_recovery.validate(self)
            if issues:
                return issues
            allowed += legacy_icon_padding_recovery.owners(self.rom)
            from . import default_instrument_pcm_recovery
            issues = default_instrument_pcm_recovery.validate(self)
            if issues:
                return issues
            allowed += default_instrument_pcm_recovery.owners(self.rom)
            from . import default_instrument_pcm_recovery2
            issues = default_instrument_pcm_recovery2.validate(self)
            if issues:
                return issues
            allowed += default_instrument_pcm_recovery2.owners(self.rom)
            from . import default_instrument_pcm_recovery3
            issues = default_instrument_pcm_recovery3.validate(self)
            if issues:
                return issues
            allowed += default_instrument_pcm_recovery3.owners(self.rom)
            from . import lossless_sprite_tail_batch
            issues = lossless_sprite_tail_batch.validate(self)
            if issues:
                return issues
            allowed += lossless_sprite_tail_batch.owners(self.rom)
            for name, spans in self._table_owners():
                manager = getattr(self.adapter, name, None)
                if name.startswith("species_mapping."):
                    from .capacity import MAPPING_TABLES
                    entry = MAPPING_TABLES[name.split(".", 1)[1]]
                    bases = [self.rom.pointer(at) for at in entry["refs"]]
                    active = len(set(bases)) == 1 and any(
                        a == bases[0] and b - a > entry["rows"] * entry["stride"]
                        and (b - a) % entry["stride"] == 0
                        for a, b in self.rom.allocations)
                elif name == "item_records":
                    from .item_addition import ITEM_TABLE
                    manager = getattr(self.adapter, "item_addition", None)
                    active = manager is not None and manager.offset != ITEM_TABLE
                else:
                    active = manager is not None and manager.active
                if active:
                    allowed += spans
            if progress:
                progress("正在核对回收范围与当前资源…")
            allowed.sort()
            for start, end in self.rom.recycled_ranges:
                cursor = start
                for a, b in allowed:
                    if a <= cursor < b:
                        cursor = max(cursor, b)
                    if cursor >= end:
                        break
                if cursor < end:
                    raise RomError("Recycled range includes an owner whose relocation is not active")
            return []
        except (RomError, ValueError, struct.error) as exc:
            return [{"severity": "error", "message": f"Source space recovery: {exc}"}]
