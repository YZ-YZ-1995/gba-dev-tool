"""Resolve crystal moves using each active battler's Terastal state."""

import struct

from . import native_tera_blast_category as category, native_terastal as tera
from .adapters import encode_text
from .dragonize import _allocate_best
from .native_ogerpon_masks import ABILITIES, ATTACKER, CURRENT
from .native_terastal_species import TERAFORM_ZERO
from .rocky_payload import _bl, _bl_target
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call


BLAST, STORM = category.MOVE, 993
DYNAMIC, DYNAMIC_BEFORE = 0x1D4B17C, bytes.fromhex('200010bd')
TARGET, TARGET_BEFORE = 0x1D485E4, bytes.fromhex('0d4b10b504000800')
CHANGE_STAT, STAT_CHANGER, COMM = 0x09D6C63D, 0x0202448E, 0x02024332
DESCRIPTIONS = {
    BLAST: '平常为一般特殊。太晶化后随太晶属性，{换行}按较高双攻结算。星晶时自身双攻降低。',
    STORM: '太乐巴戈斯星晶化后变为星晶属性，{换行}按较高双攻结算，攻击对手全体。',
}


def _crystal(active):
    # r0 move, r1 attacker. Return the encoded override, or zero.
    return _assemble([
        ('h', 0xB530, 0x2903), ('b', 8, 'none'), ('h', 0x000C, 0x0005),
        ('ldr', 2, BLAST), ('h', 0x4290), ('b', 0, 'active'),
        ('ldr', 2, STORM), ('h', 0x4290), ('b', 1, 'none'),
        ('h', 0x0060), ('ldr', 2, ABILITIES), ('h', 0x5A10), ('ldr', 2, TERAFORM_ZERO),
        ('h', 0x4290), ('b', 1, 'none'),
        ('label', 'active'), ('h', 0x0020), *_call(active), ('ldr', 2, BLAST), ('h', 0x4295),
        ('b', 0, 'done'), ('h', 0x2800 | (tera.STELLAR + 1)), ('b', 0, 'done'),
        ('label', 'none'), ('h', 0x2000), ('label', 'done'), ('h', 0xBD30), ('label', 'call'), ('h', 0x4718),
    ])


def _read_type(crystal):
    # The enclosing native function already saved r4 and its own return.
    return _assemble([
        ('ldr', 0, CURRENT), ('h', 0x8800), ('ldr', 1, ATTACKER), ('h', 0x7809), *_call(crystal),
        ('h', 0x2800), ('b', 0, 'stock'), ('h', 0x3801, 0xBD10),
        ('label', 'stock'), ('h', 0x0020, 0xBD10), ('label', 'call'), ('h', 0x4718),
    ])


def _category(crystal, prior):
    return _assemble([
        ('h', 0xB5F8, 0x0004), ('ldr', 1, ATTACKER), ('h', 0x7809), *_call(crystal),
        ('h', 0x2800), ('b', 1, 'compare'), ('ldr', 1, BLAST), ('h', 0x428C), ('b', 0, 'blast'),
        ('h', 0x0020, 0xBCF8, 0xBC04, 0x4696), ('ldr', 3, prior | 1), ('h', 0x4718),
        ('label', 'blast'), ('h', 0x2001, 0xBDF8),
        ('label', 'compare'), ('ldr', 3, GBA_BASE + category.SITE + 0x13), ('h', 0x4718),
        ('label', 'call'), ('h', 0x4718),
    ])


def _target(crystal):
    return _assemble([
        ('h', 0xB513, 0x0004), ('ldr', 2, STORM), ('h', 0x4290), ('b', 1, 'native'),
        *_call(crystal), ('h', 0x2800), ('b', 0, 'native'), ('h', 0x2008, 0xB002, 0xBD10),
        ('label', 'native'), ('h', 0xBC03, 0x0024, 0x0008), ('ldr', 3, 614),
        ('ldr', 2, GBA_BASE + TARGET + 9), ('h', 0x4710), ('label', 'call'), ('h', 0x4718),
    ])


def _blast_hit():
    # Native self-applied stat changes cover Contrary, Simple and the stage bounds.
    return _assemble([
        ('h', 0xB5F0, 0x0004), ('ldr', 5, STAT_CHANGER), ('h', 0x782E),
        ('ldr', 7, COMM), ('h', 0x797B, 0xB408, 0x2391, 0x702B, 0x2142, 0x2200),
        *_call(CHANGE_STAT), ('h', 0x2394, 0x702B, 0x0020, 0x2142, 0x2200), *_call(CHANGE_STAT),
        ('h', 0xBC08, 0x717B, 0x702E, 0xBDF0), ('label', 'call'), ('h', 0x4718),
    ])


def _dynamic_call(address):
    return _bl(GBA_BASE + DYNAMIC, address)


def _routes(rom):
    raw = rom.read(DYNAMIC, 4)
    if raw == DYNAMIC_BEFORE:
        return {}
    active = tera.routes(rom)['active_type']
    native = rom.read(category.SITE, 8)
    cat = rom.pointer(category.SITE + 4) - 1
    crystal, prior, hit = struct.unpack('<III', rom.read(cat + len(_category(0, 0)), 12))
    dynamic = _bl_target(GBA_BASE + DYNAMIC, raw)
    target = rom.pointer(TARGET + 4) - 1
    programs = {
        crystal: _crystal(active), dynamic: _read_type(crystal),
        GBA_BASE + cat: _category(crystal, prior) + struct.pack('<III', crystal, prior, hit),
        GBA_BASE + target: _target(crystal), hit: _blast_hit(),
    }
    if (native != category.hook(cat) or raw != _dynamic_call(dynamic)
            or rom.read(TARGET, 8) != tera._hook(GBA_BASE + target) or len(programs) != 5):
        raise RomError('Terastal move dispatch differs')
    for address, payload in programs.items():
        offset = address - GBA_BASE
        if (offset & 3 or (offset, offset + len(payload)) not in rom.allocations
                or rom.read(offset, len(payload)) != payload):
            raise RomError('Terastal move runtime differs')
    return {'crystal': crystal, 'prior': prior, 'dynamic': dynamic, 'blast_hit': hit, 'target': GBA_BASE + target}


def category_hook(rom):
    routes = _routes(rom)
    return category.hook(routes['prior'] - GBA_BASE) if routes else rom.read(category.SITE, 8)


def dynamic_dependency(rom, start, end):
    data = bytearray(rom.read(start, end - start))
    if start <= DYNAMIC and DYNAMIC + 4 <= end and _routes(rom):
        data[DYNAMIC - start:DYNAMIC + 4 - start] = DYNAMIC_BEFORE
    return data


def authorize(rom):
    for site, stock in ((DYNAMIC, DYNAMIC_BEFORE), (TARGET, TARGET_BEFORE)):
        if rom.sha256 != VERIFIED_SHA256 or rom.source[site:site + len(stock)] != stock:
            raise RomError('Terastal moves require the verified move type and target paths')
        if not rom._writable(site, site + len(stock)):
            rom.authorize(site, site + len(stock), 'Resolve current move using active Terastal state')


def validate(project):
    try:
        if _routes(project.rom):
            for move, description in DESCRIPTIONS.items():
                if project.adapter.get_record('moves', move)['description'] != description:
                    raise RomError(f'Terastal move {move} description differs')
    except (RomError, ValueError, struct.error, KeyError) as error:
        return [{'severity': 'error', 'message': str(error)}]
    return []


def install(project):
    rom = project.rom
    authorize(rom)
    if _routes(rom) or rom.read(TARGET, 8) != TARGET_BEFORE:
        raise RomError('Terastal moves already installed')
    category._owner(project)
    active = tera.routes(rom)['active_type']
    prior = GBA_BASE + rom.pointer(category.SITE + 4) - 1
    with rom.transaction('Use active crystal types for Tera Blast and Tera Starstorm'):
        crystal = _allocate_best(rom, len(_crystal(active)), 0, len(rom.data))
        hit = _allocate_best(rom, len(_blast_hit()), 0, len(rom.data))
        blade = _category(GBA_BASE + crystal, prior) + struct.pack('<III', GBA_BASE + crystal, prior, GBA_BASE + hit)
        cat = _allocate_best(rom, len(blade), 0, len(rom.data))
        code = _read_type(GBA_BASE + crystal)
        target = _allocate_best(rom, len(_target(GBA_BASE + crystal)), 0, len(rom.data))
        dynamic = _allocate_best(rom, len(code), max(0, DYNAMIC + 4 - (1 << 22)), DYNAMIC + 4 + (1 << 22))
        rom.write(crystal, _crystal(active))
        rom.write(hit, _blast_hit())
        rom.write(cat, blade)
        rom.write(target, _target(GBA_BASE + crystal))
        rom.write(dynamic, code)
        rom.write(TARGET, tera._hook(GBA_BASE + target))
        rom.write(DYNAMIC, _dynamic_call(GBA_BASE + dynamic))
        rom.write(category.SITE, category.hook(cat))
        for move, description in DESCRIPTIONS.items():
            text = encode_text(description)
            offset = _allocate_best(rom, len(text), 0, len(rom.data))
            rom.write(offset, text)
            rom.write_pointer(project.move_addition.offset('descriptions') + (move - 1) * 4, offset)
        if (issues := validate(project)):
            raise RomError(issues[0]['message'])
    return _routes(rom)
