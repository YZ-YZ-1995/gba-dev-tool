"""One proved wave: exact incoming closure, changed evidence, and undo."""
from types import SimpleNamespace
from unittest.mock import patch
import struct
import unittest
from gba_tool import default_instrument_pcm_recovery3 as recovery
from gba_tool.resource_manager import ResourceManager
from gba_tool.rom import GBA_BASE,RomError,RomImage
from gba_tool.rom_profiles import verified_rom_path
from gba_tool.species_addition import reference_map
from support import rom_fixture


@unittest.skipUnless(verified_rom_path(), 'Verified source ROM required')
class DefaultInstrumentPCM3Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = verified_rom_path().read_bytes()
        cls.data, cls.metadata = rom_fixture.load(cls.source, 'instrument-pcm3')
        assert cls.metadata['candidate_sha256'] == recovery.plan()['baseline_candidate_sha256']
        cls.refs=reference_map(cls.source)

    def setUp(self):
        self.rom=RomImage(self.source);self.rom._data=bytearray(self.data);self.rom._snapshot=None
        self.rom.allocations=list(map(tuple,self.metadata['allocations']))
        self.rom.recycled_ranges=list(map(tuple,self.metadata['recycled_ranges']))
        layout={key:struct.unpack_from('<I',self.data,next(iter(cells)))[0]-GBA_BASE-next(iter(cells.values()))for key,cells in self.refs.items()}
        adapter=SimpleNamespace(id='ultimate-emerald-55',rom=self.rom,species_count=1320,species_offset=layout.__getitem__)
        resources=ResourceManager(self.rom,adapter);resources._species_count=lambda:1320
        self.project=SimpleNamespace(rom=self.rom,resources=resources,adapter=adapter)
        self.row=recovery.plan()['rows'][0]

    def test_unknown_unaligned_canonical_and_mirrored_words_still_block(self):
        self.assertEqual(recovery.prepare(self.project)['recovered_bytes'],1908)
        site=0x1FD0001
        for mirror in (0,1,2):
            with self.subTest(mirror=mirror):
                self.rom._data[site:site+4]=struct.pack('<I',GBA_BASE+self.row['wave_header']+mirror*0x2000000)
                self.rom._snapshot=None
                with self.assertRaisesRegex(RomError,'unreviewed current incoming reference'):
                    recovery.prepare(self.project)
                self.rom._data[site:site+4]=self.data[site:site+4];self.rom._snapshot=None

    def test_whole_native_lz_evidence_tone_and_donor_are_required(self):
        cases=[(0x5E3854+23,'unreviewed current incoming reference'),
               (self.row['tones'][0]['offset']+8,'ToneData was already edited'),
               (self.row['donor_wave']+16,'donor was changed')]
        for at,error in cases:
            with self.subTest(at=hex(at)):
                self.rom._data[at]^=1;self.rom._snapshot=None
                with self.assertRaisesRegex(RomError,error):recovery.prepare(self.project)
                self.rom._data[at]^=1;self.rom._snapshot=None
        a,b=self.row['retire_start'],self.row['retire_end']
        self.rom.allocations.append((a,b))
        with self.assertRaisesRegex(RomError,'allocated'):recovery.prepare(self.project)

    def test_install_owned_reuse_partial_corruption_and_atomic_undo(self):
        allocations=self.rom.allocations.copy();retired=self.rom.recycled_ranges.copy()
        with patch.object(recovery,'validate',return_value=[{'severity':'error'}]):
            with self.assertRaisesRegex(RomError,'post-install check'):recovery.apply(self.project)
        self.assertEqual(self.rom.data,self.data)
        self.assertEqual((self.rom.allocations,self.rom.recycled_ranges),(allocations,retired))
        self.assertFalse(self.rom.history)
        report=recovery.apply(self.project)
        self.assertEqual((report['waves'],report['tone_fields'],report['recovered_bytes']),(1,1,1908))
        self.assertEqual(recovery.validate(self.project),[])
        self.assertEqual(recovery.approved_references(self.rom),{0x6A0968:GBA_BASE+self.row['donor_wave']})
        a,b=self.row['retire_start'],self.row['retire_end']
        with self.rom.transaction('Owned art reuse in the exact new PCM3 owner'):
            target=self.rom.allocate(1760,at=a);self.rom.write(target,b'\xA5'*1760)
        self.assertTrue(recovery.recognized(self.rom))
        self.rom._data[b-1]=0;self.rom._snapshot=None
        self.assertTrue(recovery.validate(self.project))
        self.rom._data[b-1]=255;self.rom._snapshot=None
        self.rom.undo();self.rom.undo()
        self.assertEqual(self.rom.data,self.data)
        self.assertEqual((self.rom.allocations,self.rom.recycled_ranges),(allocations,retired))


if __name__=='__main__':unittest.main()
