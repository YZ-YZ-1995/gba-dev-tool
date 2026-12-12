"""Reuse reviewed SV teaching masks for remaining existing forms."""
import hashlib
import struct

from . import teaching_extra, teaching_legacy, teaching_legacy_extended, teaching_legacy_more
from . import teaching_legacy_forms, teaching_legacy_shared_forms as previous
from .rom import RomError

# ID: (National Dex, move mask, upstream species, native base stats).
ADDITIONS = {
    254: (3, 0x0c00, 'VENUSAUR', '505253506464'),
    902: (3, 0x0c00, 'VENUSAUR', '50647b507a78'),
    1091: (157, 0x0600, 'TYPHLOSION', '4e544e646d55'),
    919: (212, 0x0c28, 'SCIZOR', '46968c4b4164'),
    920: (214, 0x1c20, 'HERACROSS', '50b9734b2869'),
    921: (229, 0x0e00, 'HOUNDOOM', '4b5a5a738c5a'),
    922: (248, 0x0408, 'TYRANITAR', '64a496475f78'),
    923: (254, 0x1c04, 'SCEPTILE', '466e4b919155'),
    924: (257, 0x1600, 'BLAZIKEN', '50a050648250'),
    925: (260, 0x040a, 'SWAMPERT', '64966e465f6e'),
    926: (282, 0x0441, 'GARDEVOIR', '44554164a587'),
    927: (302, 0x0400, 'SABLEYE', '32557d145573'),
    930: (308, 0x1c00, 'MEDICHAM', '3c6455645055'),
    933: (323, 0x0e00, 'CAMERUPT', '467864149169'),
    934: (334, 0x0c85, 'ALTARIA', '4b6e6e506e69'),
    935: (354, 0x0c20, 'BANETTE', '40a54b4b5d53'),
    937: (362, 0x0c92, 'GLALIE', '507850647850'),
    938: (373, 0x0604, 'SALAMENCE', '5f918278785a'),
    939: (376, 0x0c48, 'METAGROSS', '5091966e696e'),
    940: (380, 0x0407, 'LATIAS', '5064786e8c96'),
    941: (381, 0x0446, 'LATIOS', '5082646ea078'),
    942: (382, 0x0402, 'KYOGRE', '64965a5ab4a0'),
    943: (383, 0x0400, 'GROUDON', '64b4a05a965a'),
    944: (384, 0x0404, 'RAYQUAZA', '69b46473b464'),
    946: (445, 0x0404, 'GARCHOMP', '6caa735c785f'),
    947: (448, 0x1c00, 'LUCARIO', '469158708c46'),
    948: (460, 0x0c9a, 'ABOMASNOW', '5a84691e8469'),
    949: (475, 0x1401, 'GALLADE', '44a55f6e4173'),
    955: (479, 0x0400, 'ROTOM', '32416b56696b'),
    956: (479, 0x0400, 'ROTOM', '32416b56696b'),
    957: (479, 0x0400, 'ROTOM', '32416b56696b'),
    958: (479, 0x0400, 'ROTOM', '32416b56696b'),
    959: (479, 0x0400, 'ROTOM', '32416b56696b'),
    1026: (483, 0x0400, 'DIALGA', '6464785a9678'),
    1027: (484, 0x0482, 'PALKIA', '5a6464789678'),
    721: (668, 0x0e00, 'PYROAR', '5644486a6d42'),
    999: (668, 0x0e00, 'PYROAR', '5644486a6d42'),
    951: (719, 0x0480, 'DIANCIE', '32a06e6ea06e'),
    797: (744, 0x0c00, 'ROCKRUFF', '2d41283c1e28'),
    1010: (744, 0x0c00, 'ROCKRUFF', '2d41283c1e28'),
    844: (791, 0x0400, 'SOLGALEO', '89896b617159'),
    1066: (791, 0x0400, 'SOLGALEO', '89896b617159'),
    845: (792, 0x0400, 'LUNALA', '89715961896b'),
    1067: (792, 0x0400, 'LUNALA', '89715961896b'),
    1068: (800, 0x0400, 'NECROZMA', '619d7f4d716d'),
    1069: (800, 0x0400, 'NECROZMA', '61716d4d9d7f'),
    1070: (800, 0x0400, 'NECROZMA', '61a76181a761'),
    1090: (800, 0x0400, 'NECROZMA', '61a76181a761'),
    854: (801, 0x0490, 'MAGEARNA', '505f73418273'),
    1000: (801, 0x0490, 'MAGEARNA', '505f73418273'),
    1077: (845, 0x0422, 'CRAMORANT', '46553755555f'),
    1078: (845, 0x0422, 'CRAMORANT', '46553755555f'),
    1146: (845, 0x0422, 'CRAMORANT', '46553755555f'),
    1195: (890, 0x0400, 'ETERNATUS', 'ff73fa827dfa'),
}


def extended_index():
    masks = (*struct.unpack('<92H', teaching_legacy._data()['dict']),
             *teaching_legacy_extended.EXTRA_MASKS, *teaching_legacy_more.EXTRA_MASKS)
    result = bytearray(previous.extended_index())
    for species, (_, mask, _, _) in ADDITIONS.items():
        if result[species] or masks.count(mask) != 1:
            raise RomError('Additional-form teaching mask or original index changed')
        result[species] = masks.index(mask)
    return bytes(result)


def install(project, expected_working_sha256):
    rom = project.rom
    if hashlib.sha256(rom.data).hexdigest() != expected_working_sha256:
        raise RomError('Additional-form teaching requires the reviewed project state')
    if teaching_extra.validate(project):
        raise RomError('Existing legacy teaching must validate before extension')
    original = previous.extended_index()
    if bytes(rom.read(teaching_legacy.SPECIES+i*28+27, 1)[0] for i in range(1200)) != original:
        raise RomError('Previous shared-form teaching extension is required')
    teaching_legacy_forms.check_identity(project, ADDITIONS)
    expected = extended_index()
    with rom.transaction('Extend SV teaching to remaining reviewed forms'):
        for species in ADDITIONS:
            at = teaching_legacy.SPECIES + species*28 + 27
            if rom.read(at, 1) != original[species:species+1]:
                raise RomError(f'Species {species} teaching index was modified')
            rom.write(at, expected[species:species+1])
        errors = teaching_extra.validate(project)
        if errors:
            raise RomError(errors[0]['message'])
    return {'species': len(ADDITIONS), 'assignments': sum(mask.bit_count() for _, mask, _, _ in ADDITIONS.values())}
