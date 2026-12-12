"""Jet Punch's native move-row and Iron Fist membership mapping."""

# shortcut: borrowed animation and no Metronome ban; upgrade when those native hooks are available.
KEY = "jet_punch"
MAPPING = (1, bytes.fromhex("002800642300000033000009"),
           {"power": 60, "type": 11, "accuracy": 100, "pp": 15,
            "priority": 1, "flags": 0x33, "category": 0},
           "以惊人的速度出拳，先制攻击对手。", "punching")
RULE = ("WATER", "PHYSICAL")
EFFECTS = ["native_priority_one", "contact_damage", "iron_fist_punching_bonus"]
