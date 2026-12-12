"""Native Toxic Chain tests for substitute damage and bypass moves."""
import struct
import tempfile
import unittest
from unittest.mock import patch

from gba_tool import capacity, toxic_chain, toxic_chain_bypass
from gba_tool.project import Project
from gba_tool.rom_profiles import verified_rom_path
from native_battle_harness import unicorn
from test_toxic_chain import ToxicChainTests


@unittest.skipUnless(unicorn is not None, 'Unicorn required')
class SubstituteBypassTests(ToxicChainTests):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.modified = bytearray(cls.modified)
        target, extension = 0x1f00200, 0x1f00300
        payload = toxic_chain_bypass.patched(toxic_chain.program(), target, extension)
        cls.modified[target:target + len(payload)] = payload
        cls.modified[extension:extension + len(toxic_chain_bypass.code())] = toxic_chain_bypass.code()

    def with_substitute(self, move, hp, *, ignore=False, apply_status=False):
        native = self.native
        self.restored_hp = None
        factory = native.Uc
        def cpu(*args):
            uc = factory(*args)
            def setup(uc, address, _size, _context):
                if address == 0x09f0031a:
                    self.restored_hp = uc.mem_read(0x020242bc + 28 + 10, 1)[0]
                if address == 0x09d45f5c:
                    uc.mem_write(0x020241ea, struct.pack('<H', move))
                    uc.mem_write(0x020242bc + 28 + 10, bytes([hp]))
                    if ignore:
                        uc.mem_write(0x02024280, struct.pack('<I', 0x100))
            uc.hook_add(unicorn.UC_HOOK_CODE, setup)
            return uc
        with patch.object(native, 'Uc', cpu):
            result = self.hit(375, move, target_substitute=True, apply_status=apply_status)
            return result[-1] if apply_status else result[0][0]

    def test_upgrade_uses_existing_allocation_and_can_be_undone(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Project.create(verified_rom_path(), directory)
            project.approve_free(0x1F80000, 0x2000000, 'TEST-ONLY free-space fixture')
            capacity.apply(project, {'abilities': 46})
            project.adapter.update_record('abilities', 375, {'name': '毒锁链'})
            toxic_chain.install(project)
            with patch.object(toxic_chain_bypass, 'code', toxic_chain_bypass.legacy_code):
                toxic_chain_bypass.install(project)
            before = project.rom.data
            allocations = project.rom.allocations.copy()
            toxic_chain_bypass.upgrade(project)
            self.assertEqual(project.rom.allocations, allocations)
            self.assertEqual(toxic_chain.validate(project), [])
            project.rom.undo()
            self.assertEqual(project.rom.data, before)
            project.rom.redo()
            self.assertEqual(toxic_chain.validate(project), [])

    def test_direct_and_bypassing_attacks(self):
        self.assertEqual(self.with_substitute(1, 20), 0)
        self.assertEqual(self.restored_hp, 20)
        self.assertEqual(self.with_substitute(1, 0), 0)  # Substitute broke on this hit.
        self.assertEqual(self.with_substitute(304, 20), 1)  # Hyper Voice bypasses it.
        self.assertEqual(self.with_substitute(304, 20, apply_status=True), 0x80)
        self.assertEqual(self.with_substitute(304, 0, apply_status=True), 0x80)
        self.assertEqual(self.restored_hp, 0)
        self.assertEqual(self.with_substitute(1, 0, ignore=True, apply_status=True), 0x80)
        self.assertEqual(self.with_substitute(1, 20, ignore=True), 1)


if __name__ == '__main__':
    unittest.main()
