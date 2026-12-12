"""Relocate four owned learnsets into recovered map space for nearby code."""
import hashlib

from .relocate_level1212 import _refs
from .rom import GBA_BASE, RomError

SIZE = 48
ROWS = (
    (1215, 0x1D88D60, 0x452044, 'da2808ac5993934d58597fecca5435fc120c22c801b306941c28f669c47448a5'),
    (1220, 0x1D88D90, 0x452074, 'af46acce799b5c0bc3f09ac17c1ccd2864c83b94de153ce9edcadcb3b1feb1ec'),
    (1221, 0x1D88DC0, 0x451BF0, '93960fe35d2e005224064d8c570f68f4800b060395de2643397b24b1fe372f0c'),
    (1227, 0x1D88DF0, 0xA5464C, '7e128a9d9ae9db8223883874e3c0ba9258c4867a39827722b04e60cfa878c9f9'),
)


def approved_references(rom, adapter):
    expected = {}
    for species, _, target, digest in ROWS:
        if species >= adapter.species_count:
            continue
        cell = adapter.species_offset('level_up') + species * 4
        if (rom.pointer(cell) == target and (target, target+SIZE) in rom.allocations
                and hashlib.sha256(rom.read(target, SIZE)).hexdigest() == digest):
            expected[cell] = GBA_BASE+target
    return expected


def validate(project):
    try:
        rom, adapter = project.rom, project.adapter
        if adapter.species_count <= ROWS[-1][0]:
            return []
        pointers = [rom.pointer(adapter.species_offset('level_up')+species*4)
                    for species, _, _, _ in ROWS]
        if not any(pointer == new for pointer, (_, _, new, _) in zip(pointers, ROWS)):
            return []
        if pointers != [new for _, _, new, _ in ROWS] or len(approved_references(rom, adapter)) != len(ROWS):
            raise RomError('Relocated learnsets, owners or registered allocations differ')
        return []
    except (RomError, ValueError) as error:
        return [{'severity': 'error', 'message': f'Relocated Ruin learnsets: {error}'}]


def install(project):
    rom, adapter = project.rom, project.adapter
    for species, old, new, digest in ROWS:
        cell = adapter.species_offset('level_up')+species*4
        if (rom.pointer(cell) != old or (old, old+SIZE) not in rom.allocations
                or hashlib.sha256(rom.read(old, SIZE)).hexdigest() != digest
                or not any(a <= new and new+SIZE <= b for a, b in rom.recycled_ranges)
                or rom.read(new, SIZE) != b'\xff'*SIZE
                or dict(_refs(rom.data, old, old+SIZE)) != {cell: GBA_BASE+old}):
            raise RomError(f'Learnset {species} owner, data, references or destination differs')
    with rom.transaction('Relocate four owned level-up lists for Ruin abilities'):
        for species, old, new, _ in ROWS:
            cell = adapter.species_offset('level_up')+species*4
            rom.allocate(SIZE, at=new)
            rom.write(new, rom.read(old, SIZE))
            rom.write_pointer(cell, new)
            rom.release(old, old+SIZE)
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return [{'species': species, 'old': old, 'new': new, 'size': SIZE}
            for species, old, new, _ in ROWS]
