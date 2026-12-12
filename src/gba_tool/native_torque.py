"""Star-mobile moves mapped to existing secondary-effect battle scripts."""

# shortcut: borrowed animations and missing move-call bans remain until the engine supports them.
MAPPINGS = {
    'blazing_torque': (53, bytes.fromhex('125a0a640f0a000012100109'),
        {'power': 80, 'type': 10, 'accuracy': 100, 'pp': 10, 'chance': 30,
         'target': 0, 'priority': 0, 'flags': 0x12, 'category': 0},
        '猛烈冲撞，有时使对手灼伤。', 'sheer_force'),
    'wicked_torque': (547, bytes.fromhex('124b00640a0a080012070109'),
        {'power': 80, 'type': 17, 'accuracy': 100, 'pp': 10, 'chance': 10,
         'target': 0, 'priority': 0, 'flags': 0x12, 'category': 0},
        '猛烈冲撞，有时使对手陷入睡眠。', 'sheer_force'),
    'noxious_torque': (188, bytes.fromhex('125a03640a1e000012080109'),
        {'power': 100, 'type': 3, 'accuracy': 100, 'pp': 10, 'chance': 30,
         'target': 0, 'priority': 0, 'flags': 0x12, 'category': 0},
        '猛烈冲撞，有时使对手中毒。', 'sheer_force'),
    'combat_torque': (85, bytes.fromhex('125a0d640f0a000012400109'),
        {'power': 100, 'type': 1, 'accuracy': 100, 'pp': 10, 'chance': 30,
         'target': 0, 'priority': 0, 'flags': 0x12, 'category': 0},
        '猛烈冲撞，有时使对手麻痹。', 'sheer_force'),
    'magical_torque': (352, bytes.fromhex('0a3c0b641414000032000109'),
        {'power': 100, 'type': 23, 'accuracy': 100, 'pp': 10, 'chance': 30,
         'target': 0, 'priority': 0, 'flags': 0x12, 'category': 0},
        '猛烈冲撞，有时使对手混乱。', 'sheer_force'),
}
RULES = {
    'blazing_torque': ('FIRE', 'PHYSICAL'), 'wicked_torque': ('DARK', 'PHYSICAL'),
    'noxious_torque': ('POISON', 'PHYSICAL'), 'combat_torque': ('FIGHTING', 'PHYSICAL'),
    'magical_torque': ('FAIRY', 'PHYSICAL'),
}
EFFECTS = {
    key: [effect, 'sheer_force_secondary_handling', 'noncontact']
    for key, effect in (
        ('blazing_torque', 'thirty_percent_burn'), ('wicked_torque', 'ten_percent_sleep'),
        ('noxious_torque', 'thirty_percent_poison'), ('combat_torque', 'thirty_percent_paralysis'),
        ('magical_torque', 'thirty_percent_confusion'),
    )
}

