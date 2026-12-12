"""Armor Cannon's Close Combat self-defense-lowering battle script."""

KEY = 'armor_cannon'
# shortcut: borrow Close Combat animation; Metronome ban awaits engine support.
MAPPING = (370, bytes.fromhex('087801640564000033120090'),
           {'power': 120, 'type': 10, 'accuracy': 100, 'pp': 5,
            'priority': 0, 'flags': 0x32, 'category': 1},
           '发射铠甲攻击，降低自己的防御和特防。', None)
RULE = ('FIRE', 'SPECIAL')
EFFECTS = ['damage_then_user_defense_and_special_defense_minus_one', 'noncontact']
