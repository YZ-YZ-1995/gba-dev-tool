"""Read Bloodmoon's capture rate and experience yield from its saved form."""

import struct

from . import native_bloodmoon_ursaluna as form
from .dragonize import _allocate_best
from .native_ivy_cudgel_transform import TARGET, TRANSFORMED
from .native_zero_to_hero import INDEXES, MONS
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call


CATCH_SITE, EXPERIENCE_SITE = 0x1D60E18, 0x1D5AB78
CATCH_BEFORE = bytes.fromhex('e3181b7a07003000')
EXPERIENCE_BEFORE = bytes.fromhex('2a338218527a1878')
SITES = ((CATCH_SITE, CATCH_BEFORE, 2), (EXPERIENCE_SITE, EXPERIENCE_BEFORE, 1))
CATCH_RATE, EXPERIENCE_YIELD = 5, 278
GET_BATTLER_MON = 0x09D66BE9
READERS = ((0x1D60E0C, CATCH_SITE), (CATCH_SITE + 8, 0x1D60E2A), (0x1D61200, 0x1D61204),
           (0x1D5AB66, EXPERIENCE_SITE), (EXPERIENCE_SITE + 8, 0x1D5AB9A),
           (0x1D669CC, 0x1D669E8), (0x1D66BE8, 0x1D66C04))
EXPERIENCE_OPCODE = 0x1D771AC


def _saved_battler(tag):
    # The BattleMon must still describe the real party slot, not a Transform copy.
    return _assemble([
        ('h', 0xB500, 0x2803), ('b', 8, 'ordinary'),
        ('h', 0x2258, 0x4342), ('ldr', 3, MONS), ('h', 0x18D2, 0x428A), ('b', 1, 'ordinary'),
        ('h', 0x8811), ('ldr', 3, form.SPECIES), ('h', 0x4299), ('b', 1, 'ordinary'),
        ('h', 0x6D11), ('ldr', 3, TRANSFORMED), ('h', 0x4219), ('b', 1, 'ordinary'),
        ('h', 0x0042), ('ldr', 1, INDEXES), ('h', 0x5A8A, 0x2A05), ('b', 8, 'ordinary'),
        *_call(GET_BATTLER_MON), *_call(tag), ('h', 0xBD00),
        ('label', 'ordinary'), ('h', 0x2000, 0xBD00), ('label', 'call'), ('h', 0x4718),
    ])


def _capture_rate(saved_battler):
    # r0 starts as the ball type. r3 carries the rate back to the native odds calculator.
    return _assemble([
        ('h', 0x18E3, 0x7A1B, 0x0007), ('ldr', 2, form.SPECIES), ('h', 0x4296), ('b', 1, 'resume'),
        ('h', 0xB40A), ('ldr', 0, TARGET), ('h', 0x7800), *_call(saved_battler),
        ('h', 0x2800, 0xBC0A), ('b', 0, 'resume'), ('h', 0x2300 | CATCH_RATE),
        ('label', 'resume'), ('h', 0x0030), ('ldr', 2, GBA_BASE + CATCH_SITE + 9), ('h', 0x4710),
        ('label', 'call'), ('h', 0x4718),
    ])


def _experience_yield(saved_battler):
    # Keep the original level load and leave the full yield in r2 before the multiply.
    return _assemble([
        ('h', 0x1882, 0x7A52, 0x8818), ('ldr', 1, form.SPECIES), ('h', 0x4288), ('b', 1, 'resume'),
        ('h', 0xB40C, 0x0030, 0x0019), *_call(saved_battler),
        ('h', 0x2800, 0xBC0C), ('b', 0, 'resume'), ('ldr', 2, EXPERIENCE_YIELD),
        ('label', 'resume'), ('h', 0x332A, 0x7818), ('ldr', 1, GBA_BASE + EXPERIENCE_SITE + 9), ('h', 0x4708),
        ('label', 'call'), ('h', 0x4718),
    ])


def _hook(at, register):
    return struct.pack('<HHI', 0x4800 | (register << 8), 0x4700 | (register << 3), GBA_BASE + at + 1)


def _programs(tag, saved_battler):
    return {'saved_battler': _saved_battler(tag),
            'capture': _capture_rate(saved_battler) + struct.pack('<I', saved_battler),
            'experience': _experience_yield(saved_battler)}


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256
            or any(rom.source[site:site + len(data)] != data for site, data, _ in SITES)):
        raise RomError('Bloodmoon rewards require the verified stock capture and experience readers')
    for site, data, _ in SITES:
        if not rom._writable(site, site + len(data)):
            rom.authorize(site, site + len(data), 'Read saved Bloodmoon capture and experience values')


def _readers(rom):
    if (rom.read(EXPERIENCE_OPCODE, 4) != struct.pack('<I', 0x09D5AAB9)
            or any(rom.read(a, b - a) != rom.source[a:b] for a, b in READERS)):
        raise RomError('Bloodmoon reward readers differ from the verified native calls')


def owner(rom):
    if all(rom.read(site, len(data)) == data for site, data, _ in SITES):
        return {}
    _readers(rom)
    tag = form.routes(rom).get('tag')
    if tag is None:
        raise RomError('Bloodmoon rewards need the owned permanent form reader')
    capture, experience = (rom.pointer(site + 4) - 1 for site, _, _ in SITES)
    saved_battler = rom.pointer(capture + len(_capture_rate(GBA_BASE)))
    starts = {'saved_battler': saved_battler - 1, 'capture': capture, 'experience': experience}
    if any(rom.read(site, 8) != _hook(at, register)
           for (site, _, register), at in zip(SITES, (capture, experience), strict=True)):
        raise RomError('Bloodmoon capture or experience hook differs')
    for key, code in _programs(tag, GBA_BASE + saved_battler).items():
        at = starts[key]
        if at < 0 or at % 4 or (at, at + len(code)) not in rom.allocations or rom.read(at, len(code)) != code:
            raise RomError(f'Bloodmoon reward owner differs: {key}')
    return starts


def validate(project):
    try:
        owner(project.rom)
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': str(error)}]
    return []


def install(project):
    rom = project.rom
    authorize(rom)
    _readers(rom)
    tag = form.routes(rom).get('tag')
    if tag is None or owner(rom):
        raise RomError('Bloodmoon rewards need the original readers and its permanent form tag')
    form._references()
    source = (form.gen9_assets.SOURCE_ROOT / form.SOURCE).read_bytes()
    profile = source.split(b'[SPECIES_URSALUNA_BLOODMOON] =', 1)[1].split(b'.bodyColor', 1)[0]
    if any(reward not in profile for reward in (f'.catchRate = {CATCH_RATE},'.encode(),
                                               f'.expYield = {EXPERIENCE_YIELD},'.encode())):
        raise RomError('Bloodmoon pinned capture or experience values differ')
    base = rom.pointer(0x1BC) + 28 * form.SPECIES
    if rom.read(base + 8, 2) != bytes((75, 240)):
        raise RomError('Ordinary Ursaluna capture or experience values differ')
    sizes = {key: len(code) for key, code in _programs(tag, GBA_BASE).items()}
    with rom.transaction('Use Bloodmoon Ursaluna capture rate and experience yield'):
        starts = {key: _allocate_best(rom, size, 0, len(rom.data)) for key, size in sizes.items()}
        for key, code in _programs(tag, GBA_BASE + starts['saved_battler'] + 1).items():
            rom.write(starts[key], code)
        for (site, _, register), key in zip(SITES, ('capture', 'experience'), strict=True):
            rom.write(site, _hook(starts[key], register))
        if owner(rom) != starts:
            raise RomError('Bloodmoon reward dispatch did not resolve')
    return {'catch_rate': CATCH_RATE, 'experience_yield': EXPERIENCE_YIELD, 'runtime_bytes': sum(sizes.values())}
