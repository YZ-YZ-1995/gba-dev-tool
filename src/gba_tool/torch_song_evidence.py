"""Pinned Torch Song mapping against the UE55 Fiery Dance engine."""

KEY = "torch_song"
TEMPLATE = 552
TEMPLATE_ROW = bytes.fromhex("04500a640a32000032140109")
FIELDS = {"power": 80, "type": 10, "accuracy": 100, "pp": 10,
          "chance": 100, "priority": 0, "flags": 0x32, "category": 1}
DESCRIPTION = "用火焰烧尽对手，并提高自己的特攻。"

# shortcut: borrowed Fiery Dance animation; upgrade when a dedicated animation exists.
MAPPING = (TEMPLATE, TEMPLATE_ROW, FIELDS, DESCRIPTION, "sheer_force")
RULE = ("FIRE", "SPECIAL")
EFFECTS = ["damage_then_user_special_attack_plus_one", "sound_move", "sheer_force_secondary_handling"]
