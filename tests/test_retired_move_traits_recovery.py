"""Check all mirrored and unaligned references into the recovered list bank."""
import struct
import unittest
from pathlib import Path
from gba_tool.retired_move_traits_recovery import START, END, SOURCE_REFERENCES, _refs


class RetiredMoveTraitsRecoveryTests(unittest.TestCase):
    def test_all_mirrors_and_unaligned_interior_targets(self):
        source = Path('workspace/default/base.gba').read_bytes()
        self.assertEqual(dict(_refs(source)), SOURCE_REFERENCES)
        image = bytearray(source)
        injected = {0x10001: START, 0x10006: START + 101, 0x1000B: END - 1}
        for (site, target), bank in zip(injected.items(), (0x08000000, 0x0A000000, 0x0C000000)):
            struct.pack_into('<I', image, site, bank + target)
        actual = dict(_refs(image))
        for site, target in injected.items():
            self.assertEqual(actual[site], target)


if __name__ == '__main__':
    unittest.main()
