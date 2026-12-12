"""Reuse existing teaching masks for reviewed base forms with shared Dex numbers."""
import hashlib
import struct

from . import teaching_extra, teaching_legacy
from .adapters import SPECIES_OFFSETS
from .rom import RomError

# The original ROM's first two generations retain their National Dex IDs.
ADDITIONS = {
    1: (0x0c00, 'BULBASAUR'), 3: (0x0c00, 'VENUSAUR'),
    6: (0x0604, 'CHARIZARD'), 9: (0x0412, 'BLASTOISE'),
    25: (0x1c01, 'PIKACHU'), 26: (0x1c01, 'RAICHU'),
    27: (0x0400, 'SANDSHREW'), 28: (0x0400, 'SANDSLASH'),
    37: (0x0400, 'VULPIX'), 38: (0x0400, 'NINETALES'),
    50: (0x0400, 'DIGLETT'), 51: (0x0400, 'DUGTRIO'),
    52: (0x0c02, 'MEOWTH'), 53: (0x0c02, 'PERSIAN'),
    58: (0x0600, 'GROWLITHE'), 59: (0x0600, 'ARCANINE'),
    74: (0x0400, 'GEODUDE'), 75: (0x0408, 'GRAVELER'),
    76: (0x0408, 'GOLEM'), 79: (0x0482, 'SLOWPOKE'),
    80: (0x04c2, 'SLOWBRO'),
    88: (0x0400, 'GRIMER'), 89: (0x0400, 'MUK'),
    94: (0x0440, 'GENGAR'), 100: (0x0400, 'VOLTORB'),
    101: (0x0500, 'ELECTRODE'), 103: (0x0440, 'EXEGGUTOR'),
    110: (0x0400, 'WEEZING'), 130: (0x0606, 'GYARADOS'),
    133: (0x0c01, 'EEVEE'),
    144: (0x0490, 'ARTICUNO'), 145: (0x0500, 'ZAPDOS'),
    146: (0x0600, 'MOLTRES'), 150: (0x0c42, 'MEWTWO'),
    157: (0x0600, 'TYPHLOSION'), 181: (0x0d04, 'AMPHAROS'),
    199: (0x04c2, 'SLOWKING'), 211: (0x0402, 'QWILFISH'),
    212: (0x0c28, 'SCIZOR'), 214: (0x1c20, 'HERACROSS'),
    229: (0x0e00, 'HOUNDOOM'),
    248: (0x0408, 'TYRANITAR'), 249: (0x0442, 'LUGIA'),
}
EXTRA_MASKS = (0x1c01, 0x04c2, 0x0606, 0x0c28, 0x1c20)
EXTRA_ADDRESS = teaching_legacy.ADDRESS + teaching_legacy.SIZE
EXTRA_DATA = struct.pack('<5H', *EXTRA_MASKS)


def extended_index():
    data = teaching_legacy._data()
    masks = (*struct.unpack('<92H', data['dict']), *EXTRA_MASKS)
    result = bytearray(data['index'])
    for species, (mask, _) in ADDITIONS.items():
        if result[species] or masks.count(mask) != 1:
            raise RomError('Legacy teaching mask or original index changed')
        result[species] = masks.index(mask)
    return bytes(result)


def _check_identity(project):
    rom = project.rom
    native_dex = rom.pointer(0x6d4bc)
    if native_dex != rom.pointer(0x6d448):
        raise RomError('Native species-to-Dex references disagree')
    names = project.adapter.species_offset('species_names')
    for species in ADDITIONS:
        if struct.unpack('<H', rom.read(native_dex + (species - 1) * 2, 2))[0] != species:
            raise RomError(f'Species {species} no longer has its reviewed Dex identity')
        original = SPECIES_OFFSETS['species_names'] + species * 11
        if rom.read(names + species * 11, 11) != rom.source[original:original + 11]:
            raise RomError(f'Species {species} name no longer matches the original ROM')


def install(project, expected_working_sha256):
    rom = project.rom
    if hashlib.sha256(rom.data).hexdigest() != expected_working_sha256:
        raise RomError('Legacy teaching extension requires the reviewed project state')
    if teaching_extra.validate(project):
        raise RomError('Existing legacy teaching must validate before extension')
    if project.adapter.species_offset('species') != teaching_legacy.SPECIES:
        raise RomError('Legacy teaching species table differs')
    _check_identity(project)
    original = teaching_legacy._data()['index']
    expected = extended_index()
    with rom.transaction('Extend SV teaching to reviewed original base forms'):
        if rom.read(EXTRA_ADDRESS, len(EXTRA_DATA)) != b'\xff' * len(EXTRA_DATA):
            raise RomError('Extended legacy teaching masks require empty adjacent space')
        rom.allocate(len(EXTRA_DATA), at=EXTRA_ADDRESS)
        rom.write(EXTRA_ADDRESS, EXTRA_DATA)
        for species in ADDITIONS:
            at = teaching_legacy.SPECIES + species * 28 + 27
            if rom.read(at, 1) != original[species:species + 1]:
                raise RomError(f'Species {species} teaching index was modified')
            rom.write(at, expected[species:species + 1])
        if bytes(rom.read(teaching_legacy.SPECIES + i * 28 + 27, 1)[0]
                 for i in range(1200)) != expected:
            raise RomError('Legacy teaching extension changed an unrelated species index')
        errors = teaching_extra.validate(project)
        if errors:
            raise RomError(errors[0]['message'])
    return {'species': len(ADDITIONS), 'assignments': sum(mask.bit_count() for mask, _ in ADDITIONS.values())}
