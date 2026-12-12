"""Tachyon Cutter using the verified native two-hit and Sharpness paths."""

KEY = "tachyon_cutter"
# shortcut: the animation is borrowed; replace it when a compatible dedicated animation exists.
MAPPING = (24, bytes.fromhex("431e01641e00000033000009"),
           {"power": 50, "type": 8, "accuracy": 0, "pp": 10,
            "priority": 0, "flags": 0x32, "category": 1},
           "发射利刃连续攻击两次，无视普通命中率检查。", "slicing")
RULE = ("STEEL", "SPECIAL")
EFFECTS = ["two_consecutive_hits", "bypass_normal_accuracy_calculation",
           "noncontact", "sharpness_slicing_bonus"]
