"""Thunderclap's native Sucker Punch effect mapping."""

KEY = "thunderclap"
REFERENCE_EFFECT = "EFFECT_SUCKER_PUNCH"
# shortcut: the animation is borrowed; replace it when a compatible dedicated animation exists.
MAPPING = (389, bytes.fromhex("244611640500000133000009"),
           {"power": 70, "type": 13, "accuracy": 100, "pp": 5,
            "priority": 1, "flags": 0x32, "category": 1},
           "对手准备攻击时，先制出手。", None)
RULE = ("ELECTRIC", "SPECIAL")
EFFECTS = ["priority_one", "requires_target_pending_attack", "noncontact"]
EVIDENCE = (
    (0x1D05A9E, "008324008330001a9f2d08015e8a2d08000028be"),
    (0x1D65B9C, "144a11682c2270b5134c63785a43c918803109785218131d104d5a00ab180c229b885a430e4883189b7a022b05d10d4c2068d2f74cfa20600be020780a4d02f05ffd0600607802f05bfd8642efd8fff7edfe70bd"),
    (0x48728, "10b50006020e00210948037899420ada084c2078904206d00131994203da081900789042f8d10806000e10bc02bc0847"),
)
