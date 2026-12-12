"""Exercise the repaired move branches on the final ROM, through native ARM code."""

from contextlib import contextmanager
from pathlib import Path
import struct
import sys
from unittest.mock import patch

from gba_tool import battle_party_tail, native_comeuppance, native_glaive_rush
from gba_tool import official_move_fixes as fixes
from gba_tool.adapters import encode_text
from gba_tool.rom import GBA_BASE

from test_native_tera_shell import fixture
from test_native_revival_blessing import call, get, put
from unicorn import arm_const as arm
import unicorn

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'tests'))
from native_battle_harness import run_damage_script


@contextmanager
def seed_native_ledger(seed):
    original = unicorn.Uc
    def cpu(*args, **kwargs):
        instance = original(*args, **kwargs)
        instance.hook_add(unicorn.UC_HOOK_CODE, lambda uc, *_: seed(uc),
                          begin=0x0804E9C2, end=0x0804E9C2)
        return instance

    with patch.object(unicorn, 'Uc', side_effect=cpu):
        yield


def verify(image, *, wording=True):
    def pointer(where):
        return struct.unpack_from('<I', image, where)[0] - GBA_BASE

    heap = pointer(battle_party_tail.HOOK + 4) - 1
    assert image[heap:heap + 2] == bytes((fixes.STORAGE_SIZE // 2, 0x20))
    for site in fixes.HOOKS:
        assert image[site:site + 4] == bytes.fromhex('00480047')
    if wording:
        descriptions = pointer(0x1C3EFC)
        for move, text in ((native_glaive_rush.MOVE, fixes.GLAIVE_TEXT),
                           (native_comeuppance.MOVE, fixes.COMEUPPANCE_TEXT)):
            description = pointer(descriptions + (move - 1) * 4)
            encoded = encode_text(text)
            assert image[description:description + len(encoded)] == encoded

    battle_storage = 0x02030000 + fixes.STORAGE
    cpu = fixture(image)
    put(cpu, fixes.BATTLE, 0x02030000)
    for site, source, amount, expected in (
        (fixes.SPECIAL, 1, 20, (20, 1)),
        (fixes.PHYSICAL, 2, 99, (20, 1)),
        (fixes.PHYSICAL, 3, 80, (80, 3)),
        (fixes.SPECIAL, 1, 31, (31, 1)),
    ):
        put(cpu, fixes.ATTACKER, source, '<B')
        cpu.reg_write(arm.UC_ARM_REG_R4, 0)
        resume = 0x09D54BC2 if site == fixes.SPECIAL else 0x09D54B96
        call(cpu, GBA_BASE + site, 0, 0x0202433C, amount, 0x0202437C, end=resume)
        assert struct.unpack('<HH', cpu.mem_read(battle_storage, 4)) == expected

    for site in (fixes.TURN_RESET, fixes.SWITCH_RESET):
        put(cpu, battle_storage, 0x00010032)
        put(cpu, battle_storage + 4, 0x00000040)
        put(cpu, 0x02024064, 0, '<B')
        cpu.reg_write(arm.UC_ARM_REG_R6, 0x02024064)
        cpu.reg_write(arm.UC_ARM_REG_R7, 0x0202433C)
        call(cpu, GBA_BASE + site, end=GBA_BASE + site + 8)
        assert get(cpu, battle_storage) == 0 and get(cpu, battle_storage + 4) == 0x40

    for damage, expected_hp in ((0, 200), (20, 170), (80, 80), (31, 154)):
        with seed_native_ledger(lambda uc: put(uc, battle_storage, (1 << 16) | damage if damage else 0)):
            result = run_damage_script(image, native_comeuppance.MOVE, physical_damage=80, special_damage=20)
        assert result['hp'][1] == expected_hp, (damage, result['hp'])

    encounter = []
    partner = 0x02024084 + 3 * 88
    def four_battlers(uc):
        encounter.append(uc)
        put(uc, 0x0202406C, 4, '<B')
        put(uc, 0x02024076, 0x03020100)
        uc.mem_write(partner, bytes(uc.mem_read(0x02024084 + 88, 88)))
        put(uc, battle_storage, (3 << 16) | 80)

    with seed_native_ledger(four_battlers):
        result = run_damage_script(image, native_comeuppance.MOVE, physical_damage=80, special_damage=20)
    assert result['hp'][1] == 200 and get(encounter[-1], partner + 0x28, '<H') == 80
    assert run_damage_script(image, 368, physical_damage=80, special_damage=20)['hp'][1] == 170

    for stage, damage, healed in ((6, 36, 18), (5, 24, 12), (3, 15, 8)):
        result = run_damage_script(image, 989, user_hp=100, stop_after_secondary=False,
                                   user_stages=[6, 6, 6, 6, stage, 6, 6, 6])
        assert result['hp'] == [100 + healed, 200 - damage], result['hp']
    assert run_damage_script(image, 978, user_hp=100, stop_after_secondary=False)['hp'] == [120, 160]

    with seed_native_ledger(lambda uc: put(uc, 0x02030000 + battle_party_tail.PADDING, 2, '<H')):
        assert run_damage_script(image, 964)['hp'][1] == 100  # Fixed current-HP damage bypasses Glaive Rush.

    return {'comeuppance': 'latest opposing damage and source, ally exclusion, turn/switch resets',
            'matcha_gotcha': 'exact half up for 15, 24 and 36 HP loss',
            'glaive_rush': 'fixed damage exception documented and verified'}
