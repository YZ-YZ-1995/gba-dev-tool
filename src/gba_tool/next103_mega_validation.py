"""Check older Mega code against the exact bytes superseded by next103."""

import struct

from .rom import GBA_BASE, RomError


class _LegacyMegaView:
    def __init__(self, rom, replacements):
        self._rom = rom
        image = bytearray(rom.data)
        for at, previous, current in replacements:
            if rom.read(at, len(current)) != current or len(previous) != len(current):
                raise RomError(f'Unexpected next103 Mega route bytes at {at:#x}')
            image[at:at + len(previous)] = previous
        self.data = self._snapshot = bytes(image)

    def __getattr__(self, key):
        return getattr(self._rom, key)

    def read(self, offset, size):
        self._rom._bounds(offset, size)
        return self.data[offset:offset + size]

    def pointer(self, offset):
        value, = struct.unpack('<I', self.read(offset, 4))
        if GBA_BASE <= value < GBA_BASE + len(self.data):
            return value - GBA_BASE
        return self._rom.pointer(offset)


def legacy_view(rom):
    """Continue checking old routines and names after their input routes change."""
    if isinstance(rom, _LegacyMegaView):
        return rom
    if len(rom.source) <= 0x1D00213 or int.from_bytes(rom.read(0x1D00210, 4), 'little') <= 1320:
        return rom
    from .native_next103_mega_routes import previous_patches
    snapshot = rom.data
    existing = getattr(rom, '_next103_legacy_view', None)
    if existing is not None and existing[0] is snapshot:
        return existing[1]
    changes = previous_patches(rom)
    if not changes:
        return rom
    view = _LegacyMegaView(rom, changes)
    rom._next103_legacy_view = snapshot, view
    return view


def validate(project):
    from .native_next103_mega_routes import FIRST_SPECIES, FORM_COUNT, ROW, route_state

    rom = project.rom
    if len(rom.source) < 0x1D00214:
        return []
    try:
        expected = FIRST_SPECIES + FORM_COUNT
        count = int.from_bytes(rom.read(0x1D00210, 4), 'little')
        if count <= FIRST_SPECIES:
            return []
        state = route_state(rom)
        if count != expected or state is None:
            raise RomError('The expanded Mega species require the complete native route')
        base = rom.pointer(0x1D0020C)
        for target, species, *_ in state['records']:
            if rom.read(base + 40 * target, ROW.size) != ROW.pack(0xFF, 0, species, 0):
                raise RomError(f'Native Mega return route differs for species {target}')
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Independent Mega species: {error}'}]


def legacy_pointer_copies(rom, approved):
    """Track pointers also present in the two retained next102 lookup tables."""
    from .native_next103_species import FIRST_ID, grown_layout

    layout = grown_layout(rom)
    if layout is None:
        return {}
    duplicates = {}
    for table, old in (('level_up', 0xFCFAC0), ('icon', 0x17A0000)):
        base = layout[table]
        size = 4 * FIRST_ID
        if (old, old + size) not in rom.allocations:
            raise RomError('The retained next102 pointer table is not owned')
        for site, value in approved.items():
            offset = site - base
            if 0 <= offset <= size - 4 and offset % 4 == 0:
                copy = old + offset
                if rom.read(copy, 4) == struct.pack('<I', value):
                    duplicates[copy] = value
    return duplicates
