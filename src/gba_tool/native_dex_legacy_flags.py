"""Own new flags in the original, bypassed SB2 Pokédex arrays; keep SB1 flags."""
import struct

from .gimmighoul_evolution import _assemble
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from . import dex_starter_rows

ENTRY, RESET, BACKUP, RESTORE = 0x1257952, 0x84390, 0x76ECC, 0x76FE0
SB2_POINTER, MAGIC = 0x03005D90, 0x31583944
SEEN, CAUGHT, CACHED_SEEN, CACHED_CAUGHT, SIGNATURE = 0x28, 0x5C, 0x37, 0x6B, 0x80
BACKUP_BEFORE = bytes.fromhex('f0b557464e464546')


def flag_code():
    return _assemble([
        ('h', 0x0004, 0x000D), ('ldr', 3, 906), ('h', 0x429C), ('b', 2, 'new'),
        ('ldr', 3, 0x0925795F), ('h', 0x4718),
        ('label', 'new'), ('h', 0x1AE4, 0x2C77), ('b', 8, 'zero'),
        ('ldr', 3, SB2_POINTER), ('h', 0x681E, 0x2380, 0x58F0), ('ldr', 1, MAGIC),
        ('h', 0x4288), ('b', 0, 'ready'),
        ('h', 0x0030, 0x3028, 0x2100, 0x2268), ('ldr', 3, 0x082E9435), ('bl', 'call'),
        ('ldr', 0, MAGIC), ('h', 0x2380, 0x50F0),
        ('label', 'ready'), ('h', 0x0020, 0x2307, 0x4018, 0x2201, 0x4082,
                              0x08E4, 0x1934, 0x3428, 0x0026, 0x3634, 0x2D00),
        ('b', 0, 'read_seen'), ('h', 0x2D01), ('b', 0, 'read_caught'),
        ('h', 0x2D02), ('b', 0, 'set_seen'), ('h', 0x2D03), ('b', 1, 'zero'),
        ('h', 0x7830, 0x4310, 0x7030),
        ('label', 'set_seen'), ('h', 0x7820, 0x4310, 0x7020, 0x2001), ('b', 1, 'exit'),
        ('label', 'read_caught'), ('h', 0x7830, 0x4010), ('b', 0, 'zero'),
        ('label', 'read_seen'), ('h', 0x7820, 0x4010), ('b', 0, 'zero'),
        ('h', 0x2001), ('b', 1, 'exit'), ('label', 'zero'), ('h', 0x2000),
        ('label', 'exit'), ('h', 0xBD70), ('label', 'call'), ('h', 0x4718),
    ])


def reset_code():
    return _assemble([
        ('h', 0xB500), ('ldr', 3, 0x092579D9), ('bl', 'call'),
        ('ldr', 0, SB2_POINTER), ('h', 0x6800, 0x3028, 0x2100, 0x2268),
        ('ldr', 3, 0x082E9435), ('bl', 'call'), ('h', 0xBD00),
        ('label', 'call'), ('h', 0x4718),
    ])


def backup_code(site):
    restoring = site == RESTORE
    source, target = (CACHED_SEEN, SEEN) if restoring else (SEEN, CACHED_SEEN)
    source2, target2 = (CACHED_CAUGHT, CAUGHT) if restoring else (CAUGHT, CACHED_CAUGHT)
    return _assemble([
        ('h', 0xB5FF), ('ldr', 4, SB2_POINTER), ('h', 0x6824, 0x0020, 0x3000 | source,
        0x0021, 0x3100 | target, 0x220F), ('bl', 'copy'),
        ('h', 0x0020, 0x3000 | source2, 0x0021, 0x3100 | target2, 0x220F), ('bl', 'copy'),
        ('h', 0xBCFF, 0xBC08, 0x469E, *struct.unpack('<4H', BACKUP_BEFORE)),
        ('ldr', 3, GBA_BASE + site + 9), ('h', 0x4718),
        ('label', 'copy'), ('h', 0x7803, 0x700B, 0x3001, 0x3101, 0x3A01),
        ('b', 1, 'copy'), ('h', 0x4770),
    ])


def jump(target):
    return struct.pack('<2HI', 0x4B00, 0x4718, GBA_BASE + target + 1)


def target(rom, site):
    raw = rom.read(site, 12 if site == ENTRY else 8)
    return struct.unpack_from('<I', raw, 6 if site == ENTRY else 4)[0] - GBA_BASE - 1


def active(rom):
    raw = rom.read(ENTRY, 12)
    return raw[:6] == bytes.fromhex('014b1847c046') and not dex_starter_rows.recognize(rom)


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or any(rom.source[s:s + 8] != BACKUP_BEFORE for s in (BACKUP, RESTORE)):
        raise RomError('SB2 dex reuse requires the verified native backup prologues')
    for start, size in ((ENTRY, 12), (RESET, 8), (BACKUP, 8), (RESTORE, 8)):
        if not rom._writable(start, start + size):
            rom.authorize(start, start + size, 'Native legacy Pokédex owner reuse')


def validate(project):
    rom = project.rom
    if not active(rom):
        return []
    original = bytearray(rom.source[0x125795E:0x12579D8])
    original[4:6] = bytes.fromhex('0723')
    if rom.read(0x125795E, len(original)) != original:
        return [{'severity': 'error', 'message': 'The preserved old native Pokédex flag core differs'}]
    for site, code in ((ENTRY, flag_code()), (RESET, reset_code()),
                       (BACKUP, backup_code(BACKUP)), (RESTORE, backup_code(RESTORE))):
        at = target(rom, site)
        expected = dex_starter_rows.hook(GBA_BASE + at) if site == ENTRY else jump(at)
        if (rom.read(site, len(expected)) != expected or (at, at + len(code)) not in rom.allocations
                or rom.read(at, len(code)) != code):
            return [{'severity': 'error', 'message': f'Legacy Pokédex bitmap hook differs at {site:X}'}]
    return []


def install(project, offsets):
    from . import native_dex_entries
    rom = project.rom
    authorize(rom)
    if (not native_dex_entries.recognize(rom) or not dex_starter_rows.recognize(rom)
            or rom.read(RESET, 8) != bytes.fromhex('00480047d9792509')
            or any(rom.read(s, 8) != BACKUP_BEFORE for s in (BACKUP, RESTORE))):
        raise RomError('Complete independent rows and original native flag/reset/backup entries are required')
    definitions = ((ENTRY, flag_code()), (RESET, reset_code()),
                   (BACKUP, backup_code(BACKUP)), (RESTORE, backup_code(RESTORE)))
    if len(offsets) != len(definitions):
        raise RomError('Four owned helper offsets are required')
    with rom.transaction('Use original legacy Pokédex arrays for new flags with migration and rollback'):
        for (site, code), at in zip(definitions, offsets):
            rom.allocate(len(code), alignment=4, at=at)
            rom.write(at, code)
            rom.write(site, dex_starter_rows.hook(GBA_BASE + at) if site == ENTRY else jump(at))
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'seen': 120, 'caught': 120, 'additional_saved_ram': 0,
            'reused_sb2_arrays': [SEEN, CAUGHT], 'migration_signature': SIGNATURE,
            'bytes': sum(len(code) for _, code in definitions)}
