"""Update the two battle-only Mega ability profiles together."""

import struct

from .adapters import decode_text
from .rom import GBA_BASE, RomError


ABILITY_OFFSET = 4
HEATRAN_ABILITY = 195
TATSUGIRI_ABILITY = 332


def updated(rom):
    from . import coin_shop, native_mega_feraligatr as megas

    if not coin_shop.has_next86_stones(rom):
        return False
    owner = megas._owner(rom)
    if 'next86_profiles' not in owner:
        raise RomError('Mega ability update lacks the Next86 profile bank')
    offset = owner['next86_profiles']-GBA_BASE+ABILITY_OFFSET
    return rom.read(offset, 2) == struct.pack('<H', HEATRAN_ABILITY)


def install(project):
    from . import native_mega_feraligatr as megas, native_mega_next86 as next86, native_mega_tatsugiri as tatsugiri

    rom = project.rom
    owner = megas._owner(rom)
    if 'next86_profiles' not in owner:
        raise RomError('Mega ability update requires the two installed native profiles')
    latest = megas.programs(owner, compact=megas.is_compact(rom))['profile_latest']
    heatran = next86.PROFILES[0]
    rows = (
        (heatran['species'], heatran['stone'], heatran['abilities'][0], HEATRAN_ABILITY,
         owner['next86_profiles']-GBA_BASE+ABILITY_OFFSET),
        (tatsugiri.SPECIES, tatsugiri.STONE, tatsugiri.ABILITY, TATSUGIRI_ABILITY,
         owner['profile_latest']-GBA_BASE+len(latest)-2+ABILITY_OFFSET),
    )
    names = rom.pointer(0x1C0)
    if decode_text(rom.read(names+13*HEATRAN_ABILITY, 13)) != '遇水凝固':
        raise RomError('Water Compaction ability identity differs')
    for species, stone, before, _, offset in rows:
        if rom.read(offset-ABILITY_OFFSET, 6) != struct.pack('<3H', species, stone, before):
            raise RomError(f'Mega ability update requires the exact previous profile for {species}')
    with rom.transaction('Update Mega Heatran and Mega Tatsugiri abilities'):
        for _, _, _, after, offset in rows:
            rom.write(offset, struct.pack('<H', after))
        if megas._owner(rom) != owner:
            raise RomError('Mega ability update changed the native profile owner')
    return {'profiles': [dict(species=species, stone=stone, before_ability=before, after_ability=after, offset=offset)
                         for species, stone, before, after, offset in rows]}
