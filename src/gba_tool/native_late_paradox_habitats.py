"""Use level-appropriate native wild slots for six repeatable Paradox encounters."""

from dataclasses import dataclass
import struct

from .adapters import encode_text
from .native_dlc_end_encounters import _slot
from .rom import RomError
from .rom_profiles import VERIFIED_SHA256


@dataclass(frozen=True)
class Slot:
    map_id: tuple[int, int]
    offset: int
    index: int
    levels: tuple[int, int]
    stock: int


@dataclass(frozen=True)
class Habitat:
    species: int
    name: str
    previous: Slot
    destination: Slot


HABITATS = (
    Habitat(1279, '吼叫尾', Slot((35, 51), 0x9D19FE, 10, (100, 100), 411),
            Slot((35, 51), 0x9D19EE, 6, (50, 55), 132)),
    Habitat(1280, '猛恶菇', Slot((36, 15), 0xA0694E, 2, (5, 15), 452),
            Slot((34, 41), 0x9F4252, 8, (50, 50), 71)),
    Habitat(1284, '铁辙迹', Slot((36, 57), 0xA3F06A, 10, (5, 5), 1112),
            Slot((35, 51), 0x9D19F2, 7, (45, 55), 132)),
    Habitat(1286, '铁臂膀', Slot((35, 63), 0xA54C9E, 2, (7, 50), 25),
            Slot((35, 49), 0xB006B2, 4, (65, 75), 872)),
    Habitat(1287, '铁脖颈', Slot((35, 62), 0xA5531E, 1, (34, 34), 8),
            Slot((35, 49), 0xB006B6, 5, (65, 75), 103)),
    Habitat(1288, '铁毒蛾', Slot((35, 65), 0xA5A622, 3, (35, 45), 739),
            Slot((34, 72), 0x9C8B8E, 6, (45, 55), 121)),
)


def _verify(project, installed):
    rom = project.rom
    if rom.sha256 != VERIFIED_SHA256:
        raise RomError('Paradox habitats require the verified native encounter tables')
    names = rom.pointer(0x144)
    for profile in HABITATS:
        if rom.read(names + 11 * profile.species, 11) != encode_text(profile.name, 11):
            raise RomError(f'Paradox habitat species differs for {profile.species}')
        before, after = profile.previous, profile.destination
        old = before.stock if installed else profile.species
        expected = profile.species if installed else after.stock
        _slot(project, before.offset, before.index, before.map_id, before.levels, before.stock, old)
        row = _slot(project, after.offset, after.index, after.map_id, after.levels, after.stock, expected)
        if not any(index != after.index and species == after.stock
                   for index, species in enumerate(project.wild_encounters._species(row))):
            raise RomError(f'Paradox habitat would remove the final native stock species in {after.map_id}')


def validate(project):
    try:
        rom = project.rom
        if any(rom.read(profile.destination.offset, 2) != struct.pack('<H', profile.destination.stock)
               for profile in HABITATS):
            _verify(project, True)
        return []
    except (RomError, IndexError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Paradox habitats: {error}'}]


def install(project):
    rom = project.rom
    _verify(project, False)
    with rom.transaction('Place six repeatable Paradoxes in level-appropriate native habitats'):
        for profile in HABITATS:
            rom.write(profile.previous.offset, struct.pack('<H', profile.previous.stock))
            rom.write(profile.destination.offset, struct.pack('<H', profile.species))
        _verify(project, True)
        errors = [issue for issue in project.wild_encounters.validate() if issue['severity'] == 'error']
        if errors:
            raise RomError(errors[0]['message'])
    return [{
        'species': profile.species, 'former_map': profile.previous.map_id, 'former_levels': profile.previous.levels,
        'map': profile.destination.map_id, 'levels': profile.destination.levels,
        'former_slot': profile.previous.offset, 'wild_slot': profile.destination.offset,
    } for profile in HABITATS]
