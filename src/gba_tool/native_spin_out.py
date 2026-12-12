"""Spin Out reuses Hammer Arm's damage and user-stat-change script."""

KEY = "spin_out"
# shortcut: borrow Hammer Arm's animation until Spin Out has a dedicated one.
MAPPING = (359, bytes.fromhex("0464015a0a64000033930009"),
           {"power": 100, "type": 8, "accuracy": 100, "pp": 10,
            "priority": 0, "flags": 0x33, "category": 0},
           "猛烈旋转攻击，大幅降低自己的速度。", None)
RULE = ("STEEL", "PHYSICAL")
EFFECTS = ["damage_then_user_speed_minus_two", "contact"]
STAT_PARAMETER = 0xA3
