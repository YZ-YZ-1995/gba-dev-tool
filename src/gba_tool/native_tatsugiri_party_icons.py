"""Extend the saved form party icons with Droopy and Stretchy Tatsugiri."""

import struct

from . import compressed_static_icons as static, native_oinkologne_visuals as visuals
from . import native_saved_form_party_icons as party, native_tatsugiri_pose as form
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .wind_abilities import _assemble, _call, _jump, hook


MAGIC = b'TATICON1'
DIRECTORY = struct.Struct('<3I')
ASSETS = (
    ('ue56-upstream', 'tatsugiri/droopy', 0, '242fb6c63c1d5cc7ad3f4b83d559944d10338c0ed85216cd69a703f1fdb7d3a1'),
    ('ue56-upstream', 'tatsugiri/stretchy', 0, 'e930b89fa0d4aa37c94f8a0c0780b744c922b6ceaf2b3be1f9b5b1ff91df9d77'),
)


def _caller(tag, fallback, *, species=form.SPECIES, bias=6):
    # The native party caller has the actual record in r5 and its PID in r0.
    return _assemble([
        ('ldr', 3, species), ('h', 0x429C), ('b', 1, 'native'),
        ('h', 0xB401, 0x0028), *_call(tag), ('h', 0x2800), ('b', 0, 'base'),
        ('h', 0x3000 | bias, 0x0040, 0x4330, 0xBC02, 0x9000, 0x0020, 0x003A, 0x2301),
        *_jump(GBA_BASE + party.CALLER + len(party.BEFORE)),
        ('label', 'base'), ('h', 0xBC01),
        ('label', 'native'), ('ldr', 3, fallback | 1), ('h', 0x4718),
        ('label', 'call'), ('h', 0x4718),
    ])


def _palette(fallback, rows, *, species=form.SPECIES, first=7, count=2):
    return _assemble([
        ('ldr', 3, species), ('h', 0x429C), ('b', 1, 'native'),
        ('h', 0x0868, 0x3800 | first, 0x2800 | (count - 1)), ('b', 8, 'native'),
        ('h', 0x00C0), ('ldr', 1, rows), ('h', 0x1809, 0x6808, 0x9007, 0x6848),
        ('ldr', 5, 0xDAC0), ('h', 0x1829, 0xA80B, 0x8001),
        *_jump(GBA_BASE + visuals.PALETTE + len(visuals.BEFORE[visuals.PALETTE])),
        ('label', 'native'), ('ldr', 3, fallback | 1), ('h', 0x4718),
    ])


def _entries(tag, caller, palette, rows):
    return (_caller(tag, caller), _palette(palette, rows) + MAGIC + DIRECTORY.pack(caller, palette, rows))


def _installed(rom):
    if rom.read(party.CALLER, len(party.BEFORE)) == party.BEFORE:
        return None
    from .native_maushold_menu_icons import native_fallbacks as maushold_fallbacks

    previous = maushold_fallbacks(rom)
    caller = previous[0] if previous else rom.pointer(party.CALLER + 4) - 1
    palette = previous[1] if previous else rom.pointer(visuals.PALETTE + 4) - 1
    directory = palette + len(_palette(0, 0))
    if rom.read(directory, len(MAGIC)) != MAGIC:
        return None
    prior_caller, prior_palette, rows = DIRECTORY.unpack(rom.read(directory + len(MAGIC), DIRECTORY.size))
    tag = form.routes(rom).get('tag')
    if not tag or not static.runtime(rom):
        raise RomError('Tatsugiri party icons require verified saved pose and static icon readers')
    first, second = _entries(tag, prior_caller, prior_palette, rows)
    if (not party._own(rom, caller, first) or not party._own(rom, palette, second)
            or not previous and rom.read(party.CALLER, len(party.BEFORE)) != hook(caller) + b'\xc0\x46'
            or not previous and rom.read(visuals.PALETTE, len(visuals.BEFORE[visuals.PALETTE])) != visuals._entry_hook(visuals.PALETTE, palette)
            or (rows - GBA_BASE, rows - GBA_BASE + len(ASSETS) * party.ROW.size) not in rom.allocations):
        raise RomError('The Tatsugiri party icon readers differ')
    for i, (_, palette_index, packed) in enumerate(party.assets(rom, ASSETS)):
        pointer, stored_index = party.ROW.unpack(rom.read(rows - GBA_BASE + i * party.ROW.size, party.ROW.size))
        if palette_index != stored_index or not party._own(rom, pointer - static.MIRROR_BASE, packed):
            raise RomError('The Tatsugiri party icon frames differ')
    return prior_caller - GBA_BASE, prior_palette - GBA_BASE, rows


def native_fallbacks(rom):
    installed = _installed(rom)
    return installed[:2] if installed else None


def icon_rows(rom):
    installed = _installed(rom)
    if not installed:
        raise RomError('Tatsugiri icon rows require the installed party overlay')
    return installed[2]


def install(project):
    rom = project.rom
    party.authorize(rom)
    visuals.authorize(rom)
    if native_fallbacks(rom) or party.active_palette_fallback(rom) is None:
        raise RomError('Tatsugiri requires the existing saved party icons without its overlay')
    tag = form.routes(rom).get('tag')
    if not tag:
        raise RomError('Install persistent Tatsugiri pose selection first')
    prior_caller = GBA_BASE + rom.pointer(party.CALLER + 4) - 1
    prior_palette = GBA_BASE + rom.pointer(visuals.PALETTE + 4) - 1
    pinned = party.assets(rom, ASSETS)
    with rom.transaction('Show Droopy and Stretchy Tatsugiri in the native party menus'):
        records = []
        for _, index, packed in pinned:
            offset = _allocate_best(rom, len(packed), 0, len(rom.data))
            rom.write(offset, packed)
            records.append(party.ROW.pack(static.MIRROR_BASE + offset, index))
        tables = b''.join(records)
        row_at = _allocate_best(rom, len(tables), 0, len(rom.data))
        rom.write(row_at, tables)
        first, second = _entries(tag, prior_caller, prior_palette, GBA_BASE + row_at)
        caller_at = _allocate_best(rom, len(first), 0, len(rom.data))
        palette_at = _allocate_best(rom, len(second), 0, len(rom.data))
        rom.write(caller_at, first)
        rom.write(palette_at, second)
        rom.write(party.CALLER, hook(caller_at) + b'\xc0\x46')
        rom.write(visuals.PALETTE, visuals._entry_hook(visuals.PALETTE, palette_at))
        party.icon_rows(rom)
    return {'forms': 2, 'icon_payload_bytes': sum(len(part) for _, _, part in pinned),
            'runtime_bytes': len(first) + len(second) + len(tables)}
