"""Read-only, ROM-derived catalogs of native UE55 content mechanics.

Every entry is computed from the exact source ROM bytes. Nothing here invents
an effect ID, an evolution method, or an item behaviour: a value only becomes
usable when it can be traced back to an existing native record and (for moves)
to a fingerprint that identifies exactly one source move, so undo/replay can
recover the chosen template without any external metadata.
"""

from collections import Counter, defaultdict
import struct

# Source-ROM offsets, all re-checked against the local native pointers.
MOVE_STATS, MOVE_STRIDE, MOVE_COUNT = 0x1D863B9, 12, 938
MOVE_ANIMATIONS = 0x1D0AB00
EVOLUTIONS, EVO_STRIDE, SPECIES_COUNT = 0xF387C0, 40, 1200
ITEMS, ITEM_STRIDE, ITEM_COUNT = 0xFC2C7C, 44, 800
SPECIES, SPECIES_STRIDE = 0xF186E0, 28

# Only these have a reviewed native data path. The list is deliberately short:
# a copied item row with an unverified field callback can display correctly and
# still behave incorrectly in-game.
VERIFIED_ITEM_TEMPLATES = {
    181: "Macho Brace: record-based hold effect 24; native 0x6DC1C compares the "
        "record field, so a distinct item ID keeps working (docs/rom-internals.md)",
}
UNVERIFIED_ITEM_TEMPLATES_NOTE = (
    "Other item templates may depend on ID-indexed effect arrays, script callbacks or "
    "special-case comparisons. They are refused until each path is reviewed."
)

# Verified trigger logic. Anything not listed here is refused by the config layer.
ABILITY_EFFECTS = {
    "earth_eater": {
        "implemented": True,
        "summary": "Incoming move of the configured type deals no damage and restores 1/4 max HP.",
        "parameters": {"absorb_type": {"minimum": 0, "maximum": 23, "default": 4,
                                       "meaning": "UE55 type ID; 4 is Ground"}},
        "fixed_behaviour": [
            "Full HP or healing-blocked: immunity remains, healing is skipped.",
            "Minimum heal is 1 HP; Mold Breaker-class abilities suppress the trigger.",
            "Healing is queued by the native battle script, not written directly.",
        ],
        "native_evidence": "Two 8-byte Thumb hooks at 0x1D4672C / 0x1D48494 and 88 bytes of generated code",
        "cpu_verified": "Unicorn execution of the real absorb case in tests/test_ability_addition.py",
    },
}

UNIMPLEMENTED_ABILITY_EFFECTS = (
    "on_switch_in", "weather", "stat_stage", "status_immunity", "type_boost",
    "damage_redirect", "field_effect", "priority", "stat_recalc", "item_interaction",
)

# Only the wild-held-item record path is backed by this engine's own data.
ACQUISITION_PATHS = {
    "wild_carried_item": {
        "implemented": True,
        "mechanism": "species record offsets +12/+14: two u16 item IDs read by the native wild-encounter generator",
        "source_offset": "0xF186E0 + species * 28 + 12",
    },
    "shop_inventory": {"implemented": False, "reason": "Shop inventory scripts/table ownership not reviewed for this ROM"},
    "script_gift": {"implemented": False, "reason": "Map/event script commands and flag ownership not reviewed"},
    "pickup": {"implemented": False, "reason": "Pickup reward table and item-ID range check not reviewed"},
    "trainer_or_gift_pokemon": {"implemented": False, "reason": "Trainer party held-item data not reviewed"},
}


def move_row(source, index):
    at = MOVE_STATS + index * MOVE_STRIDE
    return source[at:at + MOVE_STRIDE]


def move_animation(source, index):
    return struct.unpack_from("<I", source, MOVE_ANIMATIONS + index * 4)[0]


def move_fingerprint(source, index):
    """Bytes the editor must preserve, plus the copied animation pointer.

    effect / chance / target and the two undocumented bytes stay with the chosen
    template; power, type, accuracy, PP, priority, flags and category are editable.
    """
    row = move_row(source, index)
    return (row[0], row[5], row[6], row[9], row[11], move_animation(source, index))


def effect_templates(source):
    """Move IDs whose native effect fingerprint maps back to exactly one move."""
    groups = defaultdict(list)
    for index in range(1, MOVE_COUNT):
        groups[move_fingerprint(source, index)].append(index)
    result = {}
    for members in groups.values():
        if len(members) != 1:
            continue
        index = members[0]
        row = move_row(source, index)
        result[index] = {
            "effect": row[0], "chance": row[5], "target": row[6],
            "power": row[1], "type": row[2], "accuracy": row[3], "pp": row[4],
            "priority": struct.unpack_from("<b", row, 7)[0], "flags": row[8],
            "category": row[10], "animation": move_animation(source, index),
            "fingerprint": list(move_fingerprint(source, index)[:5]),
        }
    return result


def effect_groups(source):
    """Group native move IDs by their actual effect byte, with observed parameters."""
    groups = defaultdict(lambda: {"count": 0, "samples": [], "chances": set(), "targets": set(),
                                  "identifiable_templates": []})
    templates = effect_templates(source)
    for index in range(1, MOVE_COUNT):
        row = move_row(source, index)
        entry = groups[row[0]]
        entry["count"] += 1
        if len(entry["samples"]) < 5:
            entry["samples"].append(index)
        entry["chances"].add(row[5])
        entry["targets"].add(row[6])
        if index in templates and len(entry["identifiable_templates"]) < 5:
            entry["identifiable_templates"].append(index)
    return {key: {**value, "chances": sorted(value["chances"]),
                  "targets": sorted(value["targets"])} for key, value in sorted(groups.items())}


def evolution_methods(source):
    """Evolution conditions that actually occur in the ROM's 1200 species rows."""
    groups = defaultdict(lambda: {"count": 0, "samples": [],
                                  "parameter_range": [65535, 0], "target_range": [65535, 0]})
    for species in range(SPECIES_COUNT):
        for slot in range(5):
            at = EVOLUTIONS + species * EVO_STRIDE + slot * 8
            method, qualifier, parameter, target, auxiliary = struct.unpack_from("<BBHHH", source, at)
            if not (method or qualifier or parameter or target or auxiliary):
                continue
            entry = groups[method]
            entry["count"] += 1
            if len(entry["samples"]) < 5:
                entry["samples"].append({"species": species, "parameter": parameter, "target": target})
            entry["parameter_range"][0] = min(entry["parameter_range"][0], parameter)
            entry["parameter_range"][1] = max(entry["parameter_range"][1], parameter)
            entry["target_range"][0] = min(entry["target_range"][0], target)
            entry["target_range"][1] = max(entry["target_range"][1], target)
    return dict(sorted(groups.items()))


def item_hold_effects(source):
    """Native held-effect IDs and the item records that use them."""
    groups = defaultdict(lambda: {"count": 0, "samples": [], "pockets": set(), "item_types": set()})
    for item in range(ITEM_COUNT):
        at = ITEMS + item * ITEM_STRIDE
        entry = groups[source[at + 18]]
        entry["count"] += 1
        if len(entry["samples"]) < 5:
            entry["samples"].append(item)
        entry["pockets"].add(source[at + 26])
        entry["item_types"].add(source[at + 27])
    return {key: {**value, "pockets": sorted(value["pockets"]),
                  "item_types": sorted(value["item_types"])} for key, value in sorted(groups.items())}


def wild_item_carriers(source):
    """Observed native wild-held-item data; proves the acquisition field is live."""
    counts = Counter()
    for species in range(SPECIES_COUNT):
        counts.update(struct.unpack_from("<HH", source, SPECIES + species * SPECIES_STRIDE + 12))
    nonzero = sum(1 for species in range(SPECIES_COUNT)
                  if any(struct.unpack_from("<HH", source, SPECIES + species * SPECIES_STRIDE + 12)))
    return {"species_with_held_items": nonzero, "top_item_ids": counts.most_common(10)}


def catalog_report(source):
    """Everything the CLI / config layer needs, derived only from source bytes."""
    templates = effect_templates(source)
    groups = effect_groups(source)
    return {
        "move": {
            "native_effect_count": len(groups),
            "native_move_rows": MOVE_COUNT - 1,
            "identifiable_effect_templates": len(templates),
            "template_note": "Only uniquely identifiable templates are accepted; the template is recovered from the new row's preserved bytes plus its animation pointer.",
            "effects": groups,
            "verified_special_templates": {
                "1": "Pound: plain damage baseline",
                "163": "Slash: reviewed Aqua Cutter mapping (Water, 0x72 flags, Sharpness list)",
            },
        },
        "ability": {"effects": ABILITY_EFFECTS,
                    "not_implemented": list(UNIMPLEMENTED_ABILITY_EFFECTS),
                    "note": "A new ability name/description alone cannot create new battle logic; only the listed native trigger is installed."},
        "item": {"verified_templates": VERIFIED_ITEM_TEMPLATES,
                 "unverified_note": UNVERIFIED_ITEM_TEMPLATES_NOTE,
                 "native_hold_effect_count": len(item_hold_effects(source)),
                 "hold_effects": item_hold_effects(source)},
        "evolution": {"native_methods": evolution_methods(source),
                      "note": "Method IDs are observed native values. The editor additionally accepts documented 0..34 and 250..255."},
        "acquisition": {"paths": ACQUISITION_PATHS,
                        "wild_carried_item": wild_item_carriers(source)},
    }
