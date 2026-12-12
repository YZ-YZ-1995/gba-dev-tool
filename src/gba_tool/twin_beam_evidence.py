"""Pinned Twin Beam move parameters for the verified UE55 two-hit engine."""

KEY = "twin_beam"
TEMPLATE = 24
TEMPLATE_ROW = bytes.fromhex("431e01641e00000033000009")
FIELDS = {"power": 40, "type": 14, "accuracy": 100, "pp": 10,
          "priority": 0, "flags": 0x32, "category": 1}
DESCRIPTION = "发出神奇的光束，连续攻击对手两次。"
