from struct import pack_into
import unittest

from scripts.audit_next108_native_code import callback_entry, callback_roots, trace_thumb


class NativeTraceTests(unittest.TestCase):
    def test_conditional_call_and_tail_jump_skip_literals_and_padding(self):
        rom = bytes.fromhex("00d003e000f002f8704700000048004719000008000000007047")
        code, data, switches = trace_thumb(rom, (0,))
        self.assertEqual({i * 2 for i, value in enumerate(code) if value}, {0, 2, 4, 6, 8, 12, 14, 24})
        self.assertEqual(data, {16})
        self.assertFalse(switches)

    def test_callback_setter_requires_a_known_callee_and_preserved_r0(self):
        for setup in ("", "0121", "0120"):
            with self.subTest(setup=setup):
                call = "00f003f8704700000000" if not setup else setup + "00f002f870470000"
                rom = bytes.fromhex("0348" + call + "70470000150000087047")
                code, data, _ = trace_thumb(rom, (0,), callback_setters={12})
                self.assertEqual(data, {16})
                self.assertEqual(bool(code[10]), setup != "0120")
                self.assertFalse(trace_thumb(rom, (0,))[0][10])

    def test_switch_index_bounds_and_destinations_are_checked(self):
        rom = bytes.fromhex("0128 0dd8 8000 0249 4018 0068 8746 0000 14000008 1c000008 1e000008 7047 7047 7047")
        code, data, switches = trace_thumb(rom, (0,))
        self.assertEqual(switches, {(20, 28)})
        self.assertEqual(data, {16})
        self.assertEqual({i * 2 for i, value in enumerate(code) if value}, {*range(0, 14, 2), 28, 30, 32})
        for offset, value in ((0, 2), (1, 0x29), (2, 1), (3, 0xD1), (20, 29), (20, 24), (24, 34)):
            with self.subTest(offset=offset, value=value):
                bad = bytearray(rom)
                bad[offset] = value
                self.assertFalse(trace_thumb(bad, (0,))[2])
        self.assertFalse(trace_thumb(rom, (0,), [(20, 24)])[2])
        self.assertFalse(trace_thumb(rom, (0,), [(30, 32)])[2])

    def test_long_default_branch_uses_verified_register_bounds(self):
        # BLS skips a two-halfword BL. The maximum index is obtained by doubling
        # an immediate in r0 or loading a word into r1 before the comparison.
        doubled = bytes.fromhex(
            "0120 4000 8142 01d9 00f0 0ef8 8800 0249 4018 0068 8746 0000 "
            "1c000008 28000008 2a000008 2c000008 7047 7047 7047")
        loaded = bytes.fromhex(
            "0549 071c 8d42 01d9 00f0 10f8 a800 0349 4018 0068 8746 0000 "
            "02000000 20000008 2c000008 2e000008 30000008 7047 7047 7047")
        for rom, start in ((doubled, 28), (loaded, 32)):
            with self.subTest(start=start):
                code, literals, switches = trace_thumb(rom, (0,))
                self.assertEqual(switches, {(start, start + 12)})
                self.assertEqual(literals, set(range(24, start, 4)))
                self.assertFalse(any(code[11:(start + 12) // 2]))
                self.assertTrue(all(code[-3:]))
                for byte in (2, 4, 6, 12, start):
                    broken = bytearray(rom)
                    broken[byte] ^= 1
                    self.assertFalse(trace_thumb(broken, (0,))[2])

    def test_leaf_must_return_without_branching_and_only_counts_in_arrays(self):
        rom = bytearray(0x400)
        blocked = bytearray(0x200)
        pack_into("<HH", rom, 0x3A4, 0x2001, 0x4770)
        self.assertIsNone(callback_entry(rom, 0x080003A5, blocked))
        self.assertEqual(callback_entry(rom, 0x080003A5, blocked, allow_leaf=True), 0x3A4)
        self.assertIsNone(callback_entry(rom, 0x080003A4, blocked, allow_leaf=True))
        blocked[0x3A6 // 2] = 1
        self.assertIsNone(callback_entry(rom, 0x080003A5, blocked, allow_leaf=True))
        blocked[0x3A6 // 2] = 0
        pack_into("<H", rom, 0x3A4, 0xE000)
        self.assertIsNone(callback_entry(rom, 0x080003A5, blocked, allow_leaf=True))

    def test_only_reachable_literal_loads_seed_extra_function_entries(self):
        rom = bytearray(0x400)
        pack_into("<HHI", rom, 0x3A4, 0x4B00, 0x4770, 0x080003B1)
        pack_into("<HH", rom, 0x3B0, 0xB510, 0xBD10)
        for roots, excluded, expected in (((0x3A4,), (), True), ((0x3A6,), (), False),
                                         ((0x3A4,), [(0x3A8, 0x3AC)], False),
                                         ((0x3A4,), [(0x3B0, 0x3B4)], False)):
            code, _, _ = trace_thumb(rom, roots, excluded, follow_native_pointers=True)
            self.assertEqual(bool(code[0x3B0 // 2]), expected)

    def test_static_callback_requires_matching_store_and_function_prologue(self):
        rom = bytearray(0x400)
        pack_into("<HHI", rom, 0x3A4, 0x4800, 0x61C8, 0x080003B1)
        pack_into("<HH", rom, 0x3B0, 0xB510, 0xBD10)

        def roots(excluded=()):
            entries = set()
            list(callback_roots(rom, excluded, entries))
            return entries

        self.assertEqual(roots(), {0x3B0})
        self.assertFalse(roots([(0x3A8, 0x3AC)]))
        self.assertFalse(roots([(0x3B0, 0x3B4)]))
        rom[0x3A6] = 0xCA
        self.assertFalse(roots())
        rom[0x3A6] = 0xC8
        rom[0x3B1] = 0
        self.assertFalse(roots())
