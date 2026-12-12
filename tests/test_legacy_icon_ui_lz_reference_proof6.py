"""Only exact complete native-selected UI image payloads become typed data."""
from pathlib import Path
import unittest
from support import legacy_icon_ui_lz_reference_proof6 as proof


class LegacyIconUILZProof6Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.source=Path('workspace/default/base.gba').read_bytes()

    def test_exact_streams_exclude_native_code_and_actual_table_cells(self):
        spans=proof.source_intervals(self.source)
        self.assertEqual(len(spans),93)
        for site in (0xB5F0C,0xB5F3C,0x101BE90,0x101BE90+92*8):
            self.assertFalse(any(a<=site and site+4<=b for a,b in spans))

    def test_any_other_payload_byte_change_revokes_entire_current_stream(self):
        spans=proof.source_intervals(self.source)
        a,b=spans[0];current=bytearray(self.source);current[a+5]^=1
        live=proof.source_intervals(self.source,current)
        self.assertNotIn((a,b),live)
        self.assertEqual(len(live),92)
        current[0x200000]^=1
        with self.assertRaisesRegex(ValueError,'exact source'):proof.source_intervals(current)


if __name__=='__main__':unittest.main()
