"""Reuse the native punch list and contact and held-item checks for Punching Glove."""
import struct

from .adapters import decode_text, encode_text
from .dragonize import _allocate_best, veneer
from .gimmighoul_evolution import _assemble
from .rocky_payload import _bl, _bl_target
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .shop_descriptions import matches_owned

ITEM, EFFECT = 837, 223
CONTACT_HOOK, POWER_HOOK = 0x1D5F064, 0x1D5F410
CONTACT_BEFORE = bytes.fromhex('0c2343430b4ad018')
POWER_BEFORE = bytes.fromhex('6d4f3728')
DESCRIPTION = '拳类招式威力提高，且不会接触。'


def contact():
    return _assemble([
        ('h',0xb503,0x0008,0x2101),('ldr',3,0x09d686a5),('bl','call'),
        ('h',0x28df),('b',1,'native'),('h',0x9800),('ldr',1,0x09d5f348),
        ('h',0x6809),('ldr',3,0x09d5f041),('bl','call'),('h',0x2800),
        ('b',0,'native'),('h',0xbc03,0xbc08,0x2000,0x4718),
        ('label','native'),('h',0xbc03,0xbc08,0x469e,0x230c,0x4343),
        ('ldr',2,0x09d30230),('h',0x18d0),('ldr',3,0x09d5f06d),('h',0x4718),
        ('label','call'),('h',0x4718)])


def power():
    return _assemble([
        ('h',0xb50f,0x28df),('b',1,'done'),('h',0x0030),
        ('ldr',1,0x09d5f348),('h',0x6809),('ldr',3,0x09d5f041),
        ('bl','call'),('h',0x2800),('b',0,'done'),('h',0x0020),
        ('ldr',1,4506),('ldr',3,0x09d5e2b3),('bl','call'),('h',0x0004),
        ('label','done'),('h',0xbc0f,0x469c,0xbc08,0x469e,0x4663),('ldr',7,0x02024218),
        ('h',0x2837,0x4770),('label','call'),('h',0x4718)])


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256 or rom.source[CONTACT_HOOK:CONTACT_HOOK+8] != CONTACT_BEFORE
            or rom.source[POWER_HOOK:POWER_HOOK+4] != POWER_BEFORE):
        raise RomError('Punching Glove requires the verified contact and held-item paths')
    rom.authorize(CONTACT_HOOK, CONTACT_HOOK+8, 'Native contact check for Punching Glove')
    rom.authorize(POWER_HOOK, POWER_HOOK+4, 'Native held-item power for Punching Glove')


def recognized(rom, ident):
    if ident != ITEM or rom.sha256 != VERIFIED_SHA256:
        return False
    try:
        hook = rom.read(CONTACT_HOOK,8)
        if hook[:4] != bytes.fromhex('004b1847'):
            return False
        contact_at = struct.unpack_from('<I',hook,4)[0]-GBA_BASE-1
        near = _bl_target(GBA_BASE+POWER_HOOK,rom.read(POWER_HOOK,4))-GBA_BASE
        raw = rom.read(near,12)
        at = struct.unpack_from('<I',raw,8)[0]-GBA_BASE-1
        entry = bytes.fromhex('08bcc046')+power()
        return ((contact_at,contact_at+len(contact())) in rom.allocations
                and rom.read(contact_at,len(contact())) == contact()
                and (near,near+12) in rom.allocations and raw == veneer(GBA_BASE+at)
                and (at,at+len(entry)) in rom.allocations and rom.read(at,len(entry)) == entry
                and decode_text(rom.read(rom.pointer(0xd7490)+ITEM*44,14)) == '拳击手套')
    except (RomError, ValueError, struct.error):
        return False


def approved_references(rom):
    """Only the fully validated extension may point into recycled move-list space."""
    try:
        if not recognized(rom, ITEM):
            return {}
        row = rom.pointer(0xd7490)+ITEM*44
        text_at = rom.pointer(row+20)
        text = encode_text(DESCRIPTION)
        if (rom.read(row+18,2) != bytes((EFFECT,0))
                or not matches_owned(rom, ITEM, text_at, text)):
            return {}
        near = _bl_target(GBA_BASE+POWER_HOOK,rom.read(POWER_HOOK,4))-GBA_BASE
        return {CONTACT_HOOK+4:struct.unpack('<I',rom.read(CONTACT_HOOK+4,4))[0],
                near+8:struct.unpack('<I',rom.read(near+8,4))[0],
                row+20:GBA_BASE+text_at}
    except (RomError, ValueError, struct.error):
        return {}


def validate(project):
    rom = project.rom
    try:
        if rom.read(CONTACT_HOOK,8) == CONTACT_BEFORE and rom.read(POWER_HOOK,4) == POWER_BEFORE:
            return []
        if not approved_references(rom):
            raise RomError('Punching Glove code or item identity differs')
        row = project.item_addition.offset+ITEM*44
        if rom.read(row+18,2) != bytes((EFFECT,0)):
            raise RomError('Punching Glove hold effect differs')
        if any(rom.read(project.item_addition.offset+i*44+18,1) == bytes((EFFECT,))
               for i in range(800+project.item_addition.new_id_count) if i != ITEM):
            raise RomError('Punching Glove effect is used by another item')
        text = encode_text(DESCRIPTION)
        at = rom.pointer(row+20)
        if not matches_owned(rom, ITEM, at, text):
            raise RomError('Punching Glove description differs')
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity':'error','message':f'Punching Glove: {error}'}]


def install(project):
    rom = project.rom
    authorize(rom)
    row = project.item_addition.offset+ITEM*44
    if (rom.read(CONTACT_HOOK,8) != CONTACT_BEFORE or rom.read(POWER_HOOK,4) != POWER_BEFORE
            or decode_text(rom.read(row,14)) != '拳击手套' or rom.read(row+18,2) != b'\0\0'):
        raise RomError('Punching Glove requires its untouched placeholder and native hooks')
    if any(rom.read(project.item_addition.offset+i*44+18,1) == bytes((EFFECT,))
           for i in range(800+project.item_addition.new_id_count)):
        raise RomError('Punching Glove effect is already used')
    with rom.transaction('Reuse native punch list for Punching Glove'):
        near = _allocate_best(rom,12,POWER_HOOK+4-(1<<22),POWER_HOOK+4+(1<<22))
        contact_at = _allocate_best(rom,len(contact()),0,len(rom.data))
        entry = bytes.fromhex('08bcc046')+power()
        power_at = _allocate_best(rom,len(entry),0,len(rom.data))
        description = encode_text(DESCRIPTION)
        text_at = _allocate_best(rom,len(description),0,len(rom.data))
        rom.write(contact_at,contact());rom.write(power_at,entry);rom.write(text_at,description)
        rom.write(near,veneer(GBA_BASE+power_at))
        rom.write(CONTACT_HOOK,bytes.fromhex('004b1847')+struct.pack('<I',GBA_BASE+contact_at+1))
        rom.write(POWER_HOOK,_bl(GBA_BASE+POWER_HOOK,GBA_BASE+near))
        rom.write(row+18,bytes((EFFECT,)));rom.write_pointer(row+20,text_at)
        errors = validate(project)
        if errors:
            raise RomError(errors[0]['message'])
    return {'contact':contact_at,'power':power_at,'near':near,'description':text_at}
