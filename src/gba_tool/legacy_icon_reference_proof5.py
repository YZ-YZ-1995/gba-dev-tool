"""Only exact unaligned joins in three executed bounded native MOV-PC tables.

Evidence: artifacts/legacy-icon-switch-proof5.json, SHA256
00e8bbfbc8aee577e817b68e5d3f90af21407a35bef919aac6d48cfe789f30f0.
Native entries executed24 valid and7 out-of-domain cases. These facts never
classify aligned pointer cells or whole code/table intervals as nonpointer.
"""
import hashlib,struct
from .rom import GBA_BASE,RomError
from .rom_profiles import VERIFIED_SHA256

# start/end cover the complete bound, native reader dependencies, literal and
# dispatch cells needed for each fact. The first uses record kinds0..6, the
# second serialized command bytes1..12, the third u8 argument0..4.
WINDOWS=(
    (0xB1370,0xB13A8,0xB1388,0xB138C,7,'a23b0906b21f65203be31dda0c7c891af43b5767d877223c90597b78ed113218'),
    (0xB1250,0xB1494,0xB1460,0xB1464,12,'5a5889abcc867d14aba1d77fd374dc3215873504f3c7e8178d42b80866ad2149'),
    (0xCD444,0xCD478,0xCD460,0xCD464,5,'4d2fa07db52c99b83e85f2e39a2b71eeeca0156e374fa1c6aba062a5ee9ba067'))


def records(source):
    if hashlib.sha256(source).hexdigest()!=VERIFIED_SHA256:
        raise RomError('Legacy icon switch proof requires the exact reviewed source')
    rows=[]
    for a,b,literal,table,count,digest in WINDOWS:
        if (hashlib.sha256(source[a:b]).hexdigest()!=digest
                or struct.unpack_from('<I',source,literal)[0]!=GBA_BASE+table
                or table+count*4!=b):
            raise RomError('Legacy icon bounded native switch root differs')
        for site in range(literal-1,b-3):
            if site%4 and 8<=source[site+3]<14:
                rows.append(dict(site=site,value=struct.unpack_from('<I',source,site)[0],
                                 start=a,end=b,sha256=digest,kind='executed_bounded_native_switch_join'))
    return rows


def source_approved_reference_offsets(source):
    return {r['site']:r['value']for r in records(source)}


def approved_reference_offsets(rom):
    return {r['site']:r['value']for r in records(rom.source)
            if rom.read(r['start'],r['end']-r['start'])==rom.source[r['start']:r['end']]}
