"""Run the current ROM's actual held and flung berry scripts in memory."""

import struct
from unittest.mock import patch

import native_battle_harness as battle
from gba_tool import native_cud_chew as cud, official_ability_fixes as repair
from gba_tool.rom import GBA_BASE
from test_native_revival_blessing import call, get, put
from unicorn import arm_const as arm


LIECHI_BERRY = 168
ORAN_BERRY = 139
CONTEXT = 0x02030000
RECYCLE_ITEMS = 0x02034000


def _run(image, move, **options):
    original = battle.unicorn.Uc
    processors = []

    def capture(*args):
        cpu = original(*args)
        processors.append(cpu)
        return cpu

    with patch.object(battle.unicorn, 'Uc', side_effect=capture):
        result = battle.run_damage_script(image, move, stop_after_secondary=False,
                                          follow_move_end=True, **options)
    return processors[0], result


def _pending(cpu):
    timers = get(cpu, CONTEXT + cud.TIMER, '<B')
    berries = tuple(get(cpu, CONTEXT + repair.REPLAY_BERRIES + 2 * battler, '<H')
                    for battler in (0, 1))
    return (timers & 3, (timers >> 2) & 3), berries


def verify(image: bytes):
    cpu, result = _run(image, repair.FLING, ability=cud.ABILITY, defender_ability=cud.ABILITY,
                       user_item=LIECHI_BERRY, target_hp=200)
    assert result['user_item'] == 0 and result['stages_user'][1] == 6
    assert result['stages_target'][1] == 7
    assert _pending(cpu) == ((0, 2), (0, LIECHI_BERRY)), _pending(cpu)
    assert get(cpu, RECYCLE_ITEMS + 0x5C * 2, '<H') == LIECHI_BERRY
    assert get(cpu, RECYCLE_ITEMS + 0x5D * 2, '<H') == 0

    discarded = struct.unpack_from('<I', image, cud.REMOVE)[0] - GBA_BASE - 1
    previous_remove = struct.unpack_from('<I', image, discarded + len(repair._discard(1)) - 8)[0] - GBA_BASE - 1
    marker = previous_remove + len(cud.removed(GBA_BASE))
    assert image[marker:marker + 4] == b'CDCW'
    tick = struct.unpack_from('<I', image, marker + 4 + 4 * cud.PARTS.index('tick'))[0]
    put(cpu, 0x0203100C, 0x02038000)
    cpu.reg_write(arm.UC_ARM_REG_R7, 1)
    assert call(cpu, tick) == 0
    assert _pending(cpu) == ((0, 1), (0, LIECHI_BERRY))
    assert call(cpu, tick) == 1
    assert _pending(cpu) == ((0, 0), (0, 0))
    assert get(cpu, RECYCLE_ITEMS + 0x5C * 2, '<H') == LIECHI_BERRY
    assert get(cpu, RECYCLE_ITEMS + 0x5D * 2, '<H') == 0

    cpu, result = _run(image, 33, defender_ability=cud.ABILITY,
                       defender_item=ORAN_BERRY, target_hp=99)
    assert _pending(cpu) == ((0, 2), (0, ORAN_BERRY)), _pending(cpu)
    assert get(cpu, RECYCLE_ITEMS + 0x5D * 2, '<H') == ORAN_BERRY

    cpu, _ = _run(image, repair.FLING, ability=cud.ABILITY, defender_ability=cud.ABILITY,
                  user_item=LIECHI_BERRY, protected=True)
    assert _pending(cpu) == ((0, 0), (0, 0)), _pending(cpu)
    return {'fling_sender_ignored': True, 'fling_recipient_replays_next_turn': True,
            'ordinary_berry_retained': True, 'protect_blocks_fling_recipient': True,
            'recycle_bookkeeping_untouched': True}


def verify_summaries(image: bytes):
    from test_ability_summary_text_mgba import pointer, verify_terminal_glyphs

    # Select these abilities in the isolated party fixtures. This leaves the
    # real description table and native rendering routines untouched.
    samples = {367: 1277, 378: 1318, 386: 1344}
    view = bytearray(image)
    for ability, species in samples.items():
        struct.pack_into('<3H', view, pointer(image, 0xFF21CC) + species * 6, *([ability] * 3))
    return verify_terminal_glyphs(bytes(view), samples)
