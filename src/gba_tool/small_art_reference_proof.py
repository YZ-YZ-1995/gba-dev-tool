"""Four exact BDPCM data words, never a general audio-reference exception."""
import hashlib
import struct

from .cries import TONE_TABLES,decode_bdpcm
from .rom import GBA_BASE,RomError
from .rom_profiles import VERIFIED_SHA256
from .species_addition import reference_map

# site, exact word, wave, complete blocks, payload SHA, normal/reverse tone cells
ROWS=(
 (0x7D5BB0,0x091695B7,0x7D57C4,85,'5f29add7b9a23d79f492ffab517ffe8368142d7ccaf3c83b6a9c12a0e6ffae15',(0xF48B08,0xF4C348)),
 (0x7E4D2D,0x091695A7,0x7E4BB4,89,'aabc8129bd068549c2dbe71caad8d6e8bf05dba016c6cff168445dd1e8b41467',(0xF48BBC,0xF4C3FC)),
 (0x7CD5BA,0x0D169664,0x7CD4A4,239,'c5a33d03ba49701ee55d3312c3955fda5c01122652f8416643314780ddd0e062',(0xF48AB4,0xF4C2F4)),
 (0x76CE64,0x09175A97,0x76C238,150,'fae1b8bba9759e14ac37a66c88f5e7283e7fab9d1a2a3d3f805f3624d320e391',(0xF486C4,0xF4BF04)),
)
TARGETS=((1216,0x1169400,680,'3b989f5a7e18e60ea70cc3f0e8a3267f3c2c4385a9d6597b4e6c25c79378258d'),
         (1229,0x1175800,794,'d320e9dcbcb30686d7ef17f742e504db9dce88c084ea330941060aa69853c2c2'))


def approved_references(rom,spans):
    """Prove only the listed live words targeting two exact original art owners.

    Count ambiguity at a partial final BDPCM block is irrelevant: only complete
    33-byte blocks shared by both native interpretations are accepted. No cry
    bytes, headers, ToneData, partial tails or any additional site is changed.
    """
    if rom.sha256!=VERIFIED_SHA256:return {}
    # Fixed source reader roots, channel count and 64-sample/33-byte block reader.
    for a,b in ((0xA35CC,0xA35F0),(0x2DF1B2,0x2DF1CE),(0x2DF758,0x2DF79C)):
        if rom.read(a,b-a)!=rom.source[a:b]:return {}
    if [rom.pointer(at) for at in (0xA35EC,0xA35DC)]!=list(TONE_TABLES):return {}
    roots=reference_map(rom.source)['back']
    bases={rom.pointer(cell)-delta for cell,delta in roots.items()}
    if len(bases)!=1:return {}
    table=bases.pop()
    if not any(a==table and b>=table+1230*8 for a,b in rom.allocations):return {}
    active=[]
    for species,start,size,digest in TARGETS:
        if ((start,start+size) in spans and (start,start+size) in rom.allocations
                and rom.pointer(table+species*8)==start
                and hashlib.sha256(rom.read(start,size)).hexdigest()==digest):
            active.append((start,start+size))
    result={}
    for site,value,wave,blocks,digest,cells in ROWS:
        target=(value-GBA_BASE)&0x1ffffff
        if not any(a<=target<b for a,b in active):continue
        header=rom.source[wave:wave+16]
        kind,status,frequency,loop,count=struct.unpack('<HHIII',header)
        start,end=wave+16,wave+16+33*blocks
        if (kind,status,frequency,loop)!=(1,0,10764288,0) or count//64!=blocks:
            raise RomError('Small art exact BDPCM source format differs')
        if not (start<=site and site+4<=end):
            raise RomError('Small art exact word crosses a complete BDPCM payload')
        for reverse,cell in enumerate(cells):
            tone=rom.source[cell-4:cell+8]
            if ((cell-4-TONE_TABLES[reverse])%12 or not 0<=cell-4-TONE_TABLES[reverse]<508*12
                    or tone[:4]!=bytes((0x30 if reverse else 0x20,60,0,0))
                    or struct.unpack_from('<I',tone,4)[0]!=GBA_BASE+wave
                    or rom.read(cell-4,12)!=tone):
                raise RomError('Small art exact native cry tone root changed')
        payload=rom.source[start:end]
        if (hashlib.sha256(payload).hexdigest()!=digest
                or len(decode_bdpcm(payload,blocks*64))!=blocks*64):
            raise RomError('Small art exact complete BDPCM blocks differ')
        if (rom.read(wave,end-wave)!=rom.source[wave:end]
                or struct.unpack('<I',rom.read(site,4))[0]!=value):
            raise RomError('Small art exact current BDPCM payload changed')
        result[site]=value
    return result
