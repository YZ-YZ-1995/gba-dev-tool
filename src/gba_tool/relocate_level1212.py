"""Move one owned level-up list to recover nearby executable space."""
import hashlib
import struct

from .rom import GBA_BASE, RomError

SPECIES, OLD, NEW, SIZE = 1212, 0x1D88D30, 0x451BC0, 48
CELL = 0xFD0DB0
PAYLOAD_SHA = 'af3dc3915c6104a43da9797b643bdb22259d304387385251dfaf591397b12fec'
FALSE_SITE = 0x9D997


def _refs(data, start, end):
    for target in range(start, end):
        for base in (0x08000000, 0x0A000000, 0x0C000000):
            needle = struct.pack('<I', base + target)
            site = -1
            while (site := data.find(needle, site + 1)) >= 0:
                yield site, base + target


def approved_reference(rom, adapter):
    """Permit the single relocated table pointer only for the exact owned list."""
    if not callable(getattr(adapter, 'species_offset', None)):
        return {}
    cell = adapter.species_offset('level_up') + SPECIES * 4
    if cell != CELL:
        from .native_next103_species import grown_layout

        layout = grown_layout(rom)
        if layout is None or cell != layout['level_up'] + SPECIES * 4:
            return {}
    if (rom.pointer(cell) == NEW
            and (NEW, NEW + SIZE) in rom.allocations
            and hashlib.sha256(rom.read(NEW, SIZE)).hexdigest() == PAYLOAD_SHA):
        return {cell: GBA_BASE + NEW}
    return {}


def install(project):
    rom, adapter = project.rom, project.adapter
    if (adapter.species_offset('level_up') + SPECIES * 4 != CELL
            or rom.pointer(CELL) != OLD or (OLD, OLD + SIZE) not in rom.allocations
            or hashlib.sha256(rom.read(OLD, SIZE)).hexdigest() != PAYLOAD_SHA
            or not any(a <= NEW and NEW + SIZE <= b for a, b in rom.recycled_ranges)
            or rom.read(NEW, SIZE) != b'\xff' * SIZE):
        raise RomError('Level-up list, owner, or destination differs')
    # The apparent interior pointer crosses a Thumb BX instruction and its literal pool.
    if (rom.read(FALSE_SITE - 8, 20) != rom.source[FALSE_SITE - 8:FALSE_SITE + 12]
            or rom.read(FALSE_SITE, 8) != bytes.fromhex('478dd80908005e00')):
        raise RomError('Level-up reference origin differs')
    expected = {CELL: GBA_BASE + OLD, FALSE_SITE: GBA_BASE + OLD + 23}
    if dict(_refs(rom.data, OLD, OLD + SIZE)) != expected:
        raise RomError('Level-up list has an unreviewed mirror or interior reference')
    with rom.transaction('Relocate owned level-up list to recover nearby space'):
        rom.allocate(SIZE, at=NEW)
        rom.write(NEW, rom.read(OLD, SIZE))
        rom.write_pointer(CELL, NEW)
        rom.release(OLD, OLD + SIZE)
        if not approved_reference(rom, adapter):
            raise RomError('Relocated level-up list failed verification')
    return {'species': SPECIES, 'old': OLD, 'new': NEW, 'bytes': SIZE}
