"""Keep Shell Bell's native move-end healing subject to native Heal Block.

Only the holder's existing packed timer is read. The native Life Orb branch
and all other item effects retain their original execution paths.
"""
import hashlib
import struct

from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _jump

HOOK = 0x1D59628
BEFORE = bytes.fromhex('118d928d9142c4d2')
RECORD_HOOK = 0x1D69CAC
RECORD_BEFORE, RECORD_AFTER = bytes.fromhex('4ae1'), bytes.fromhex('c046')
DEPENDENCIES = (
    (0x1D595AA, 0x1D59684, '159ad4a1e58124f02a59600b32354275d0c34b555b42cf20d8f8adc276a90adf'),
    (0x1D56F96, 0x1D56FC2, '247ca237ef9b063a43b7e20355216152afee9faa0c637aaed7515efd9a912fd8'),
    (0x1D69C54, 0x1D69CBA, 'dc377137fe785c28bf2e1f50fd453ae0d9e1b435571eaf5c4b32dccd835f9659'),
)


def program():
    return _assemble([
        # r5 points at the native battle-struct pointer, and [sp+12] is
        # the item holder. Preserve the original damage counter and pointer.
        ('h',0xB40F,0x9807,0x2130,0x4348,0x6829,0x1809,0x7849,0x2038,0x4201,0xBC0F),
        ('b',1,'blocked'),
        # Replay all overwritten instructions, including their HP comparison.
        ('h',0x8D11,0x8D92,0x4291), ('b',2,'blocked'),
        *_jump(0x09D59630),
        ('label','blocked'), *_jump(0x09D595BA),
    ])


def hook(at):
    # r1 is overwritten by the first displaced instruction; r2 and r3 must
    # remain intact for the original HP/damage calculation.
    return bytes.fromhex('00490847')+struct.pack('<I',GBA_BASE+at+1)


def _dependencies(rom):
    if rom.sha256 != VERIFIED_SHA256:
        raise RomError('Shell Bell Heal Block source fingerprint differs')
    for start,end,digest in DEPENDENCIES:
        if hashlib.sha256(rom.source[start:end]).hexdigest() != digest:
            raise RomError('Shell Bell Heal Block native source differs')
        current=bytearray(rom.read(start,end-start))
        if start <= HOOK and HOOK+len(BEFORE) <= end:
            current[HOOK-start:HOOK-start+len(BEFORE)] = BEFORE
        if start <= RECORD_HOOK and RECORD_HOOK+2 <= end:
            current[RECORD_HOOK-start:RECORD_HOOK-start+2] = RECORD_BEFORE
        if hashlib.sha256(current).hexdigest() != digest:
            raise RomError('Shell Bell Heal Block native dependency differs')


def authorize(rom):
    _dependencies(rom)
    for at,size in ((HOOK,len(BEFORE)),(RECORD_HOOK,2)):
        if not rom._writable(at,at+size):
            rom.authorize(at,at+size,'Shell Bell native Heal Block check')


def approved_references(rom):
    raw=rom.read(HOOK,len(BEFORE))
    record=rom.read(RECORD_HOOK,2)
    if raw == BEFORE and record == RECORD_BEFORE:
        return {}
    target=struct.unpack_from('<I',raw,4)[0]-GBA_BASE-1
    payload=program()
    if (target < 0 or target & 3 or raw != hook(target) or record != RECORD_AFTER
            or (target,target+len(payload)) not in rom.allocations
            or rom.read(target,len(payload)) != payload):
        raise RomError('Shell Bell Heal Block complete owner differs')
    _dependencies(rom)
    return {HOOK+4:GBA_BASE+target+1}


def validate(project):
    try:
        approved_references(project.rom)
        return []
    except (RomError,ValueError,struct.error) as error:
        return [{'severity':'error','message':'Shell Bell Heal Block: '+str(error)}]


def install(project):
    rom=project.rom
    authorize(rom)
    if rom.read(HOOK,len(BEFORE)) != BEFORE or rom.read(RECORD_HOOK,2) != RECORD_BEFORE:
        raise RomError('Shell Bell Heal Block requires its exact original hook')
    payload=program()
    with rom.transaction('Apply native Heal Block to Shell Bell'):
        at=_allocate_best(rom,len(payload),0,len(rom.data))
        rom.write(at,payload)
        rom.write(HOOK,hook(at))
        rom.write(RECORD_HOOK,RECORD_AFTER)
        issues=validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'code':at,'bytes':len(payload),'hook':HOOK,'record_hook':RECORD_HOOK,'heap_bytes':0}
