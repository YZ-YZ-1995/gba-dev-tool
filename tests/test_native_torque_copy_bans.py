"""Exercise the three native move-selection commands on the installed ROM."""

import os
from pathlib import Path
import struct
import unittest
from types import SimpleNamespace

from gba_tool.rom_profiles import discover_latest_delivery

import native_battle_harness as native


supplied_rom = os.environ.get('UE56_TORQUE_ROM')
ROM = Path(supplied_rom) if supplied_rom else discover_latest_delivery()
ABI_SCRIPT, NATIVE_RETURN = 0x0803DE18, 0x0803DE2A
ATTACKER, TARGET = 0x0202420B, 0x0202420C
CURRENT_MOVE, SCRIPT = 0x020241EA, 0x02024214
BATTLE_MON, COMMAND_PROBE = 0x02024084, 0x02020400
FAILURE = 0x082D9F1C


@unittest.skipUnless(ROM and native.unicorn, 'Requires an installed Torque ROM and Unicorn')
class NativeTorqueCopyTests(unittest.TestCase):
    def test_five_torques_take_the_native_failure_paths(self):
        from scripts.releases.test_native_revival_blessing import NativeRevivalBlessingTests, call, get, put

        fixture = SimpleNamespace(payload=ROM.read_bytes())
        for command, move in ((0x9D, 102), (0xA4, 227), (0xA8, 166)):
            for candidate in (1, *range(982, 989)):
                with self.subTest(move=move, last_used=candidate):
                    cpu = NativeRevivalBlessingTests.cpu(fixture)
                    put(cpu, 0x0202424A, candidate, '<H')
                    put(cpu, 0x02024242, candidate, '<H')
                    put(cpu, ATTACKER, 0, '<B')
                    put(cpu, TARGET, 1, '<B')
                    put(cpu, CURRENT_MOVE, move, '<H')
                    for slot, known_move in enumerate((move, candidate)):
                        mon = BATTLE_MON + 88 * slot
                        put(cpu, mon + 12, known_move, '<H')
                        put(cpu, mon + 0x24, 5, '<B')
                    cpu.mem_write(COMMAND_PROBE, struct.pack('<BIB', command, FAILURE, 0x3D))
                    put(cpu, SCRIPT, COMMAND_PROBE)
                    call(cpu, ABI_SCRIPT, end=NATIVE_RETURN)
                    banned = 983 <= candidate <= 987
                    self.assertEqual(get(cpu, SCRIPT),
                                     FAILURE if banned else COMMAND_PROBE + 5)
                    self.assertEqual(get(cpu, BATTLE_MON + 12, '<H'),
                                     move if banned or command == 0xA4 else candidate)
