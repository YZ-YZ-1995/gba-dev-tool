"""Audited Gen 9 mechanic mappings onto UE55's real native battle paths.

Flower Trick uses a native accuracy-zero damage row and the native guaranteed
critical-hit list. Its animation is explicitly borrowed from Feint Attack.
The normal accuracy calculation is bypassed. Exceptional hit rules and the
complete damage/animation pipeline have not yet been exhaustively tested.
Aqua Cutter separately uses Slash's high-critical flag and the Sharpness list;
it is never inserted into the guaranteed-critical list.
Trailblaze uses Flame Charge's native damage-then-user-Speed effect and its
Sheer Force membership. It borrows Flame Charge's animation.
Aqua Step uses the same damage-and-Speed path, but its dance interaction is
not implemented and its animation is borrowed.
"""

from .move_addition import ANIMATIONS, DESCRIPTIONS, NEW_MOVE_ID, STATS
from .adapters import encode_text
from .rom import RomError
from .rom_profiles import VERIFIED_SHA256
from . import native_jet_punch, native_bitter_blade, native_thunderclap, native_malignant_chain, native_tachyon_cutter, malignant_chain_hook, ruination_hook, native_torque, native_armor_cannon, torch_song_evidence, native_spin_out


KEY = "flower_trick"
TEMPLATE = 185
FIELDS = {"power": 70, "type": 12, "accuracy": 0, "pp": 10,
          "priority": 0, "flags": 0x32, "category": 0}
DESCRIPTION = "向对手投掷花束。必定命中并击中要害。"
TEMPLATE_ROW = bytes.fromhex("003c11001400000033000009")
AQUA_KEY = "aqua_cutter"
AQUA_FIELDS = {"power": 70, "type": 11, "accuracy": 100, "pp": 20,
               "priority": 0, "flags": 0x72, "category": 0}
TRAIL_KEY = "trailblaze"
TRAIL_FIELDS = {"power": 50, "type": 12, "accuracy": 100, "pp": 20,
                "priority": 0, "flags": 0x33, "category": 0}
MAPPINGS = {
    KEY: (TEMPLATE, TEMPLATE_ROW, FIELDS, DESCRIPTION, "critical"),
    AQUA_KEY: (163, bytes.fromhex("004600641400000073000009"), AQUA_FIELDS,
               "用高压水流切割对手。容易击中要害。", "slicing"),
    TRAIL_KEY: (488, bytes.fromhex("04320a641464000033130009"), TRAIL_FIELDS,
                "突然攻击对手，提升自己的速度。", "sheer_force"),
    "lumina_crash": (491, bytes.fromhex("052803641464000032a50109"),
        {"power": 80, "type": 14, "accuracy": 100, "pp": 10, "priority": 0, "flags": 0x32, "category": 1},
        "发出影响精神的光芒，大幅降低对手的特防。", "sheer_force"),
    "pounce": (317, bytes.fromhex("053c055f0f64000012930009"),
        {"power": 50, "type": 6, "accuracy": 100, "pp": 20, "priority": 0, "flags": 0x13, "category": 0},
        "向对手猛扑过去，降低对手的速度。", "sheer_force"),
    "chilling_water": (651, bytes.fromhex("05460c640f64000033910000"),
        {"power": 50, "type": 11, "accuracy": 100, "pp": 20, "priority": 0, "flags": 0x32, "category": 1},
        "泼洒冰冷的水，降低对手的攻击。", "sheer_force"),
    "kowtow_cleave": (185, TEMPLATE_ROW,
        {"power": 85, "type": 17, "accuracy": 0, "pp": 10, "priority": 0, "flags": 0x33, "category": 0},
        "一边低头一边挥刀劈砍。无视普通命中率检查。", "slicing"),
    "hyper_drill": (1, bytes.fromhex("002800642300000033000009"),
        {"power": 120, "type": 0, "accuracy": 100, "pp": 5, "priority": 0, "flags": 0x31, "category": 0},
        "旋转尖锐的部位攻击，穿透对手的守住。", None),
    "mighty_cleave": (1, bytes.fromhex("002800642300000033000009"),
        {"power": 95, "type": 5, "accuracy": 100, "pp": 5, "priority": 0, "flags": 0x31, "category": 0},
        "以光刃劈砍，穿透对手的守住。", "slicing"),
    "aqua_step": (488, bytes.fromhex("04320a641464000033130009"),
        {"power": 80, "type": 11, "accuracy": 100, "pp": 10, "priority": 0, "flags": 0x33, "category": 0},
        "以轻盈的舞步攻击，提升自己的速度。", "sheer_force"),
    "twin_beam": (24, bytes.fromhex("431e01641e00000033000009"),
        {"power": 40, "type": 14, "accuracy": 100, "pp": 10, "priority": 0, "flags": 0x32, "category": 1},
        "发出神奇的光束，连续攻击对手两次。", None),
    "ruination": (162, bytes.fromhex("0101005a0a00000013000009"),
        {"power": 1, "type": 17, "accuracy": 90, "pp": 10, "priority": 0, "flags": 0x12, "category": 1},
        "引发灾祸，削去对手一半的体力。", None),
    # The base row stays Grass; the installed mask runtime resolves battle typing.
    "ivy_cudgel": (163, bytes.fromhex("004600641400000073000009"),
        {"power": 100, "type": 12, "accuracy": 100, "pp": 10, "priority": 0, "flags": 0x72, "category": 0},
        "挥动藤棒攻击，容易击中要害。", None),
    "supercell_slam": (26, bytes.fromhex("1464015f0a00000033000009"),
        {"power": 100, "type": 13, "accuracy": 95, "pp": 15, "priority": 0, "flags": 0x33, "category": 0},
        "电击猛撞。未命中时自己也会受到伤害。", "minimize"),
    native_jet_punch.KEY: native_jet_punch.MAPPING,
    native_bitter_blade.KEY: native_bitter_blade.MAPPING,
    native_thunderclap.KEY: native_thunderclap.MAPPING,
    native_malignant_chain.KEY: native_malignant_chain.MAPPING,
    native_tachyon_cutter.KEY: native_tachyon_cutter.MAPPING,
    native_armor_cannon.KEY: native_armor_cannon.MAPPING,
    torch_song_evidence.KEY: torch_song_evidence.MAPPING,
    native_spin_out.KEY: native_spin_out.MAPPING,
    **native_torque.MAPPINGS,
}
RULES = {
    KEY: ("GRASS", "PHYSICAL"), AQUA_KEY: ("WATER", "PHYSICAL"), TRAIL_KEY: ("GRASS", "PHYSICAL"),
    "lumina_crash": ("PSYCHIC", "SPECIAL"), "pounce": ("BUG", "PHYSICAL"),
    "chilling_water": ("WATER", "SPECIAL"), "kowtow_cleave": ("DARK", "PHYSICAL"),
    "hyper_drill": ("NORMAL", "PHYSICAL"), "mighty_cleave": ("ROCK", "PHYSICAL"),
    "aqua_step": ("WATER", "PHYSICAL"),
    "twin_beam": ("PSYCHIC", "SPECIAL"),
    "ruination": ("DARK", "SPECIAL"),
    "ivy_cudgel": ("GRASS", "PHYSICAL"),
    "supercell_slam": ("ELECTRIC", "PHYSICAL"),
    native_jet_punch.KEY: native_jet_punch.RULE,
    native_bitter_blade.KEY: native_bitter_blade.RULE,
    native_thunderclap.KEY: native_thunderclap.RULE,
    native_malignant_chain.KEY: native_malignant_chain.RULE,
    native_tachyon_cutter.KEY: native_tachyon_cutter.RULE,
    native_armor_cannon.KEY: native_armor_cannon.RULE,
    torch_song_evidence.KEY: torch_song_evidence.RULE,
    native_spin_out.KEY: native_spin_out.RULE,
    **native_torque.RULES,
}
EXTRA_EFFECTS = {
    "lumina_crash": ["damage_then_target_special_defense_minus_two", "sheer_force_secondary_handling"],
    "pounce": ["damage_then_target_speed_minus_one", "sheer_force_secondary_handling"],
    "chilling_water": ["damage_then_target_attack_minus_one", "sheer_force_secondary_handling"],
    "kowtow_cleave": ["bypass_normal_accuracy_calculation", "sharpness_slicing_bonus"],
    "hyper_drill": ["native_protect_flag_bypass"],
    "mighty_cleave": ["native_protect_flag_bypass", "sharpness_slicing_bonus"],
    "aqua_step": ["damage_then_user_speed_plus_one", "sheer_force_secondary_handling"],
    "twin_beam": ["two_consecutive_hits", "single_accuracy_check", "psychic_special_damage", "noncontact"],
    "ruination": ["half_current_hp_damage", "dark_special_damage", "noncontact"],
    "ivy_cudgel": ["increased_critical_hit_stage", "noncontact", "base_form_grass_type"],
    "supercell_slam": ["damage", "crash_damage_on_miss", "contact", "minimize_interaction"],
    native_jet_punch.KEY: native_jet_punch.EFFECTS,
    native_bitter_blade.KEY: native_bitter_blade.EFFECTS,
    native_thunderclap.KEY: native_thunderclap.EFFECTS,
    native_malignant_chain.KEY: native_malignant_chain.EFFECTS,
    native_tachyon_cutter.KEY: native_tachyon_cutter.EFFECTS,
    native_armor_cannon.KEY: native_armor_cannon.EFFECTS,
    torch_song_evidence.KEY: torch_song_evidence.EFFECTS,
    native_spin_out.KEY: native_spin_out.EFFECTS,
    **native_torque.EFFECTS,
}
# Actual native routines, with no dispatcher replacements or Python stand-ins.
EVIDENCE = (
    (0x1D5DBE0, "f0b50f00012185b00293774b16007a00764cd35a0500380021700193e7f75eff"),
    (0x1D5DC5C, "6049300001f0eef9002819d1"),
    (0x1D5DC9C, "0223039a13708ee0"),
    (0x1D4896A, "0c2262430b4b9b18db78002b8ed0"),
    (0x1D5DCDE, "337a5b0602d501342406240e"),
    (0x1D5F09C, "f0b589b004930eab1b8806930c234343a04ce4180d00a77a06000392"),
    (0x1D5F0EA, "93494f2b00d1b7e0cbe0"),
    (0x1D5F262, "3000fff7ecfe002818d10ee0"),
    (0x1D5F29E, "c0246401"),
    (0x1D04558, "0f60d009"),
    (0x1D0600F, "831900839100004428b660d009"),
    (0x1D060CE, "0b000c000d1240000f1240001519000000"),
    (0x1D627A0, "0c20044a12884243034b9b1803495b7a8b767047"),
    (0x1D5F1B6, "65493000fff741ff002864d0"),
    (0x4E9C2, "0a4b0a4a0188480040188000801800788000c01800682060"),
    (0x3DE18, "0749084800680078800040180068a9f253f9"),
    (0x1D63FA0, "70b50b4d2b685c781b7824021c43094b587806f08ff96304"),
    (0x1D54908, "f0b5c84b1b6885b0002b00d0c6e1c64d2b685878f6f744fb"),
    (0x1D5A68C, "f8b5514b1a7829231a4200d093e014224e4841784a434e4b"),
    (0x1D06002, "831900839100000428b660d009"),
    (0x1D48628, "f0b5674b85b0019119683023654e72785343cb18db780700"),
    (0x1D4865C, "0c2242435d4b9b181a7a9207f0d59b7a3178009316f0f8fc"),
    (0x4E9EC, "4845d009"),
    (0x3DE38, "2071d70914420202"),
    (0x1D04548, "b660d009"),
    (0x1D0455C, "0260d009"),
    (0x1D77150, "0949d509"),
    (0x1D77174, "8da6d509"),
    (0x1D05362, "00015e8a2d08000002038d028e2e8a44020200"),
    (0x1D053D3, "2531354302028a44020201040529047c420202292854d00907090a0e5c003a0b000c000d124000416954d0091030011201002f8044020201832400152e884402020049021429047c420202402854d009277553d009"),
)


def specification(row):
    """Return a mapping only for the exact pinned mechanic and numeric rules."""
    key = row.get("key")
    if key not in MAPPINGS:
        return None
    aqua, trail = key == AQUA_KEY, key == TRAIL_KEY
    template, _, fields, _, _ = MAPPINGS[key]
    type_name, category = RULES[key]
    reference_effect = (native_thunderclap.REFERENCE_EFFECT if key == native_thunderclap.KEY
                        else "EFFECT_FIXED_PERCENT_DAMAGE" if key == "ruination"
                        else "EFFECT_RECOIL_IF_MISS" if key == "supercell_slam"
                        else "EFFECT_IVY_CUDGEL" if key == "ivy_cudgel" else "EFFECT_HIT")
    conditional = ({"power": "B_UPDATED_MOVE_DATA >= GEN_CHAMPIONS ? 120 : 100"}
                   if key == "hyper_drill" else
                   {"pp": "B_UPDATED_MOVE_DATA >= GEN_CHAMPIONS ? 10 : 5"}
                   if key == native_spin_out.KEY else {})
    if (row.get("source_symbol") != f"MOVE_{key.upper()}"
            or row.get("type_name") != type_name
            or row.get("category_name") != category
            or row.get("reference_effect") != reference_effect
            or row.get("target") != "TARGET_SELECTED" or row.get("conditional") != conditional
            or (key == "hyper_drill" and row.get("source_value_selection") != {"power": "GEN_CHAMPIONS"})
            or (key == native_spin_out.KEY and row.get("source_value_selection") != {"pp": "GEN_CHAMPIONS"})
            or row.get("fields") != {field: fields[field] for field in ("power", "accuracy", "pp", "priority")}):
        return None
    if key in EXTRA_EFFECTS:
        effects = EXTRA_EFFECTS[key]
        limitations = ["仅列出的原生机制通过执行回归；其他交互、完整战斗收尾及画面尚未全面验证",
                       f"沿用原生招式 {template} 动画，未制作专用动画"]
        if key in ("pounce", "chilling_water", "hyper_drill", "twin_beam", native_jet_punch.KEY):
            limitations.append("挥指禁用规则尚未实现")
        if key in ("kowtow_cleave", "hyper_drill", "mighty_cleave"):
            limitations.append("异常必中条件及所有保护/护盾种类尚未穷尽验证")
        if key == torch_song_evidence.KEY:
            limitations.append("隔音已验证；替身及其他声音招式交互尚未全面验证")
        if key == "aqua_step":
            limitations.append("舞蹈招式与舞者特性交互尚未实现")
        if key == native_bitter_blade.KEY:
            limitations.append("回复封锁等治疗招式交互尚未验证")
        if key == "ruination":
            limitations.append("挥指禁用规则尚未实现")
        if key == "ivy_cudgel":
            limitations.append("资料表记录基础草属性，面具属性由对战运行时读取")
        if key in native_torque.MAPPINGS:
            limitations.append("星团车专用招式的挥指、模仿等禁用规则尚未实现")
        if key == native_armor_cannon.KEY:
            limitations.append("挥指禁用规则尚未实现")
    elif trail:
        effects = ["damage_then_user_speed_plus_one", "sheer_force_secondary_handling"]
        limitations = ["原生脚本已执行扣血后自身加速及强行交互；完整战斗收尾、画面尚未验证",
                       "挥指禁用规则尚未实现；沿用蓄能焰袭动画"]
    elif aqua:
        effects = ["increased_critical_hit_stage", "sharpness_slicing_bonus"]
        limitations = ["提高要害率与锋锐加成已执行；不会加入必定要害表，完整战斗管线尚未验证",
                       "沿用劈开动画，未制作水波刀专用动画"]
    else:
        effects = ["bypass_normal_accuracy_calculation", "guaranteed_critical_hit"]
        limitations = ["普通准确率旁路、要害和独立守住检查已执行；半无敌、属性免疫及完整命中/伤害管线尚未完整验证",
                       "沿用出奇一击动画，未制作千变万花专用动画"]
    return {"effect_template": template, "effect_mapping": key,
            "effect_status": "native_mechanisms_verified",
            "native_effects": effects,
            "native_execution_verified": True, "full_battle_verified": False,
            "animation": f"borrowed_native_move_{template}", "effect_limitations": limitations}


def fields_for(mapping):
    return dict(MAPPINGS[mapping][2])


def _engine(project, move, mapping=KEY):
    rom = project.rom
    manager = getattr(project, "move_addition", None)
    traits = getattr(project, "native_move_traits", None)
    if mapping not in MAPPINGS:
        raise RomError("Unknown verified native Gen 9 move mapping")
    template, row, _, _, _ = MAPPINGS[mapping]
    if (rom.sha256 != VERIFIED_SHA256 or manager is None or traits is None
            or type(move) is not int or not NEW_MOVE_ID <= move < manager.layout["count"]):
        raise RomError("Native Gen 9 mechanics require a new allocated move in the verified UE55 project")
    if rom.source[STATS + template * 12:STATS + (template + 1) * 12] != row:
        raise RomError("Native Gen 9 move source template differs")
    hook_active = malignant_chain_hook.active(project)
    for at, expected in EVIDENCE:
        raw = bytes.fromhex(expected)
        live = raw
        if hook_active and at <= malignant_chain_hook.HOOK and malignant_chain_hook.HOOK + 4 <= at + len(raw):
            i = malignant_chain_hook.HOOK - at
            live = raw[:i] + rom.read(malignant_chain_hook.HOOK, 4) + raw[i + 4:]
        if at == 0x3DE18 and rom.read(at, 8) != raw[:8]:
            from . import native_paradox_abilities as paradox
            if paradox.approved_native_dependency(rom):
                live = rom.read(at, 8) + raw[8:]
        if at == 0x1D77150 and rom.read(at, 4) != raw:
            from . import native_bisharp_evolution as bisharp
            if bisharp.approved_hp_dispatch(rom):
                live = rom.read(at, 4)
        if rom.source[at:at + len(raw)] != raw or rom.read(at, len(raw)) != live:
            raise RomError(f"Native Gen 9 move battle instructions differ at 0x{at:X}")
    if mapping == native_thunderclap.KEY:
        for at, expected in native_thunderclap.EVIDENCE:
            raw = bytes.fromhex(expected)
            if rom.source[at:at + len(raw)] != raw or rom.read(at, len(raw)) != raw:
                raise RomError(f"Native Thunderclap instructions differ at 0x{at:X}")
    if mapping == "ruination" and (move != ruination_hook.MOVE or not ruination_hook.active(project)):
        raise RomError("Ruination requires its verified native fixed-damage wrapper")
    return rom, manager, traits


def install(project, move, fields, mapping=KEY):
    """Install both native mechanisms inside the caller's import transaction."""
    rom, manager, traits = _engine(project, move, mapping)
    template, row, expected_fields, description, trait = MAPPINGS[mapping]
    label = mapping.replace("_", " ").title()
    if not isinstance(fields, dict) or set(fields) - (set(expected_fields) | {"name", "description"}):
        raise RomError(f"Native {label} accepts only its pinned fields, name and description")
    if any(key in fields and fields[key] != value for key, value in expected_fields.items()):
        raise RomError(f"Native {label} requires its pinned numeric fields and move flags")
    name = fields.get("name")
    if not isinstance(name, str) or not name.strip():
        raise RomError(f"Native {label} requires its planned nonempty display name")
    encode_text(name, 13)
    current = project.adapter.get_record("moves", move)
    if any(row["id"] != move and row["name"] == name for row in project.adapter.records("moves")):
        raise RomError(f"Native {label} display name already belongs to another move ID")
    allowed_traits = {trait, "sound"} if mapping == torch_song_evidence.KEY else {trait}
    if any(move in entry["members"] for kind, entry in traits.layout.items() if kind not in allowed_traits):
        raise RomError(f"Native {label} must not receive unrelated move traits or guaranteed-critical status")
    if not verify(project, move, mapping)["ok"]:
        placeholder = "新招938" if move == 938 else f"新招式 {move}"
        baseline = rom.source[STATS + 12:STATS + 24]
        animation = rom.source[ANIMATIONS + 4:ANIMATIONS + 8]
        if (current["name"] != placeholder
                or rom.read(manager.offset("stats") + move * 12, 12) != baseline
                or rom.read(ANIMATIONS + move * 4, 4) != animation):
            raise RomError(f"Native {label} target ID is occupied or is not an untouched capacity slot")
    elif current["name"] != name:
        raise RomError(f"Native {label} target ID does not match its planned display name")
    values = {**expected_fields, "description": description, **fields}
    with rom.transaction(f"Install native {label} mechanisms"):
        base_row = bytearray(row)
        if "chance" in expected_fields:
            base_row[5] = expected_fields["chance"]
        rom.write(manager.offset("stats") + move * 12, base_row)
        rom.write(ANIMATIONS + move * 4,
                  rom.source[ANIMATIONS + template * 4:ANIMATIONS + (template + 1) * 4])
        if trait and not (mapping == native_malignant_chain.KEY
                          and move == malignant_chain_hook.MOVE and malignant_chain_hook.active(project)):
            additions = {trait: [move]}
            if mapping == torch_song_evidence.KEY:
                additions["sound"] = [move]
            traits.extend(additions)
        project.adapter.update_record("moves", move, values)
        if mapping == native_spin_out.KEY:
            rom.write(manager.offset("stats") + move * 12 + 9, bytes([native_spin_out.STAT_PARAMETER]))
        result = verify(project, move, mapping)
        if not result["ok"] or project.adapter.get_record("moves", move)["name"] != name:
            raise RomError(f"Native {label} installation failed its ROM-byte verification")
    return result


def upgrade_numeric(project, move, mapping, name, *, torque_trait_preinstalled=False):
    """Upgrade only an unchanged numeric-only import from the pinned pack."""
    from . import gen9

    rom, manager, traits = _engine(project, move, mapping)
    torque_ids = dict(zip(native_torque.MAPPINGS, range(983, 988)))
    trait_layout = traits.layout
    if (type(torque_trait_preinstalled) is not bool
            or (torque_trait_preinstalled and (torque_ids.get(mapping) != move
                or move not in trait_layout["sheer_force"]["members"]
                or rom._pending is None))):
        raise RomError("Preinstalled move trait is restricted to the five fixed torque IDs")
    source = next((row for row in gen9.load_pack()["moves"] if row["key"] == mapping), None)
    if source is None or specification(source) is None:
        raise RomError("Numeric upgrade requires an exact pinned native mapping")
    expected = {**gen9._move_fields(source), "name": name}
    current = project.adapter.get_record("moves", move)
    baseline = rom.source[STATS + 12:STATS + 24]
    raw = bytearray(baseline)
    for field, at in (("power", 1), ("type", 2), ("accuracy", 3), ("pp", 4),
                      ("priority", 7), ("category", 10)):
        raw[at] = expected[field] & 255
    description = int.from_bytes(rom.source[DESCRIPTIONS:DESCRIPTIONS + 4], "little") - 0x08000000
    if (any(current.get(key) != value for key, value in expected.items())
            or rom.read(manager.offset("stats") + move * 12, 12) != raw
            or rom.read(ANIMATIONS + move * 4, 4) != rom.source[ANIMATIONS + 4:ANIMATIONS + 8]
            or rom.pointer(manager.offset("descriptions") + (move - 1) * 4) != description
            or any(move in entry["members"] for kind, entry in trait_layout.items()
                   if not (torque_trait_preinstalled and kind == "sheer_force"))):
        raise RomError("Numeric upgrade refused: move differs from the unmodified pinned import")
    placeholder = "新招938" if move == 938 else f"新招式 {move}"
    with rom.transaction(f"Upgrade numeric {mapping} to its native mechanisms"):
        rom.write(manager.offset("stats") + move * 12, baseline)
        project.adapter.update_record("moves", move, {"name": placeholder})
        result = install(project, move, {"name": name}, mapping)
        if not torque_trait_preinstalled:
            errors = [issue for issue in project.validate() if issue["severity"] == "error"]
            if errors:
                raise RomError("Native numeric upgrade validation failed: " + errors[0]["message"])
    return result


def upgrade_torques(project):
    """Upgrade the five pinned star-mobile moves with one trait-list relocation."""
    from . import gen9

    moves = list(zip(range(983, 988), native_torque.MAPPINGS))
    layout = project.native_move_traits.layout
    if any(move in entry["members"] for move, _ in moves for entry in layout.values()):
        raise RomError("Torque batch requires five numeric-only moves without existing traits")
    pack = {row["key"]: row for row in gen9.load_pack()["moves"]}
    with project.rom.transaction("Upgrade five star-mobile moves"):
        project.native_move_traits.extend({"sheer_force": [move for move, _ in moves]})
        result = [upgrade_numeric(project, move, key, pack[key]["name"], torque_trait_preinstalled=True)
                  for move, key in moves]
        errors = [issue for issue in project.validate() if issue["severity"] == "error"]
        if errors:
            raise RomError("Torque batch validation failed: " + errors[0]["message"])
        return result


def verify(project, move, mapping=KEY):
    """Recover the mapping from ROM bytes, including after journal reopening."""
    rom, manager, traits = _engine(project, move, mapping)
    template, row, fields, _, trait = MAPPINGS[mapping]
    expected = bytearray(row)
    if mapping == native_spin_out.KEY:
        expected[9] = native_spin_out.STAT_PARAMETER
    for field, at in (("power", 1), ("type", 2), ("accuracy", 3), ("pp", 4),
                      ("chance", 5), ("target", 6), ("priority", 7), ("flags", 8), ("category", 10)):
        if field in fields:
            expected[at] = fields[field]
    stats_ok = rom.read(manager.offset("stats") + move * 12, 12) == bytes(expected)
    animation_ok = (rom.read(ANIMATIONS + move * 4, 4)
                    == rom.source[ANIMATIONS + template * 4:ANIMATIONS + (template + 1) * 4])
    layout = traits.layout
    list_ok = trait is None or move in layout[trait]["members"]
    wrapper_ok = (mapping == native_malignant_chain.KEY and move == malignant_chain_hook.MOVE
                  and malignant_chain_hook.active(project))
    trait_ok = list_ok or wrapper_ok
    sound_ok = mapping != torch_song_evidence.KEY or move in layout["sound"]["members"]
    allowed_traits = {trait, "sound"} if mapping == torch_song_evidence.KEY else {trait}
    unrelated = any(move in entry["members"] for kind, entry in layout.items() if kind not in allowed_traits)
    return {"key": mapping, "move": move, "ok": stats_ok and animation_ok and trait_ok and sound_ok and not unrelated,
            "stats": stats_ok, "borrowed_animation": animation_ok,
            "native_trait": trait, "native_trait_list": list_ok, "native_trait_wrapper": wrapper_ok,
            "native_sound_list": sound_ok if mapping == torch_song_evidence.KEY else None,
            "native_critical_list": move in layout["critical"]["members"],
            "native_slicing_list": move in layout["slicing"]["members"],
            "no_unrelated_traits": not unrelated, "full_battle_verified": False}
