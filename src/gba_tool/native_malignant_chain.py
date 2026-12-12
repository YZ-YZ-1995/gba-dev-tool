"""Malignant Chain's Poison Fang and Sheer Force mapping."""

KEY = "malignant_chain"
# shortcut: borrow Poison Fang's animation until a compatible dedicated animation exists.
MAPPING = (305, bytes.fromhex("123203640f32000013800009"),
           {"power": 100, "type": 3, "accuracy": 100, "pp": 5,
            "priority": 0, "flags": 0x12, "category": 1},
           "用剧毒锁链攻击，有时使对手陷入剧毒。", "sheer_force")
RULE = ("POISON", "SPECIAL")
EFFECTS = ["fifty_percent_bad_poison", "sheer_force_secondary_handling", "noncontact"]
