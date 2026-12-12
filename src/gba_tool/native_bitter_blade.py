"""Bitter Blade's native Drain Punch and Sharpness mapping."""

KEY = "bitter_blade"
# shortcut: borrowed animation and unverified healing-move interactions; upgrade with dedicated hooks.
MAPPING = (409, bytes.fromhex("184b01640a00000033320000"),
           {"power": 90, "type": 10, "accuracy": 100, "pp": 10,
            "priority": 0, "flags": 0x33, "category": 0},
           "用火刃攻击，并回复造成伤害的一半体力。", "slicing")
RULE = ("FIRE", "PHYSICAL")
EFFECTS = ["damage_then_absorb_half", "contact_damage", "sharpness_slicing_bonus"]
