"""Finite native switch facts cannot turn real pointers into image data."""
from pathlib import Path
import unittest
from gba_tool import legacy_icon_reference_proof5 as proof
from gba_tool.rom import RomError,RomImage


class LegacyIconReferenceProof5Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.source=Path('workspace/default/base.gba').read_bytes()

    def test_exact_join_sites_only_and_no_real_aligned_pointer_cells(self):
        approved=proof.source_approved_reference_offsets(self.source)
        self.assertEqual(len(approved),27)
        self.assertTrue(all(at%4 for at in approved))
        self.assertEqual(approved[0xCD45F],0x0CD46446)
        for _,end,literal,table,_,_ in proof.WINDOWS:
            self.assertNotIn(literal,approved)
            for at in range(table,end,4):self.assertNotIn(at,approved)
        self.assertNotIn(0xB13A7,approved)

    def test_other_current_root_byte_changed_revokes_entire_dependent_group(self):
        rom=RomImage(self.source)
        self.assertEqual(len(proof.approved_reference_offsets(rom)),27)
        rom._data[0xB1370]^=1;rom._snapshot=None
        approved=proof.approved_reference_offsets(rom)
        # Both dependency windows include this entry; the unrelated consumer
        # retains its six independently proved joins.
        self.assertEqual(len(approved),6)
        self.assertNotIn(0xB139B,approved)
        self.assertNotIn(0xB1463,approved)
        self.assertIn(0xCD45F,approved)

    def test_changed_source_even_outside_fact_windows_is_rejected(self):
        changed=bytearray(self.source);changed[0x200000]^=1
        with self.assertRaisesRegex(RomError,'exact reviewed source'):
            proof.source_approved_reference_offsets(changed)


if __name__=='__main__':unittest.main()
