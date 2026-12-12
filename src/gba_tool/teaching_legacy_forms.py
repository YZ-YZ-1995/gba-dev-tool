"""Reuse installed SV teaching masks for uniquely identified old regional forms."""
import hashlib
import struct

from . import teaching_extra, teaching_legacy, teaching_legacy_extended, teaching_legacy_more as previous
from .adapters import SPECIES_OFFSETS
from .rom import RomError

# ID: (National Dex, move mask, pinned upstream form, base stats in native order).
ADDITIONS = {
    859: (27, 0x0490, 'SANDSHREW_ALOLA', '324b5a280a23'),
    860: (28, 0x0490, 'SANDSLASH_ALOLA', '4b6478411941'),
    861: (37, 0x0482, 'VULPIX_ALOLA', '262928413241'),
    862: (38, 0x0482, 'NINETALES_ALOLA', '49434b6d5164'),
    863: (50, 0x0400, 'DIGLETT_ALOLA', '0a371e5a232d'),
    864: (51, 0x0400, 'DUGTRIO_ALOLA', '23643c6e3246'),
    865: (52, 0x0c02, 'MEOWTH_ALOLA', '2823235a3228'),
    1107: (52, 0x0c00, 'MEOWTH_GALAR', '324137282828'),
    866: (53, 0x0c02, 'PERSIAN_ALOLA', '413c3c734b41'),
    1019: (58, 0x0600, 'GROWLITHE_HISUI', '3c4b2d374132'),
    1020: (59, 0x0600, 'ARCANINE_HISUI', '5f73505a5f50'),
    867: (74, 0x0500, 'GEODUDE_ALOLA', '285064141e1e'),
    868: (75, 0x0508, 'GRAVELER_ALOLA', '375f73232d2d'),
    869: (76, 0x0508, 'GOLEM_ALOLA', '5078822d3741'),
    1028: (79, 0x0482, 'SLOWPOKE_GALAR', '5a41410f2828'),
    1029: (80, 0x0482, 'SLOWBRO_GALAR', '5f645f1e6446'),
    870: (88, 0x0400, 'GRIMER_ALOLA', '505032192832'),
    871: (89, 0x0400, 'MUK_ALOLA', '69694b324164'),
    1021: (100, 0x0400, 'VOLTORB_HISUI', '281e32643737'),
    1022: (101, 0x0500, 'ELECTRODE_HISUI', '3c3246965050'),
    1083: (110, 0x0400, 'WEEZING_GALAR', '415a783c5546'),
    1033: (144, 0x04c0, 'ARTICUNO_GALAR', '5a55555f7d64'),
    1032: (145, 0x0c00, 'ZAPDOS_GALAR', '5a7d5a64555a'),
    1031: (146, 0x0400, 'MOLTRES_GALAR', '5a555a5a647d'),
    895: (157, 0x0600, 'TYPHLOSION_HISUI', '49544e5f7755'),
    1030: (199, 0x04c2, 'SLOWKING_GALAR', '5f41501e6e6e'),
    1015: (211, 0x0402, 'QWILFISH_HISUI', '415f55553737'),
    896: (503, 0x1482, 'SAMUROTT_HISUI', '5a6c50556441'),
    1175: (549, 0x1c10, 'LILLIGANT_HISUI', '46694b69324b'),
    1017: (570, 0x0480, 'ZORUA_HISUI', '233c28465528'),
    1018: (571, 0x0480, 'ZOROARK_HISUI', '37643c6e7d3c'),
    1064: (628, 0x0440, 'BRAVIARY_HISUI', '6e5346417046'),
    996: (646, 0x0484, 'KYUREM_BLACK', '7daa645f785a'),
    995: (646, 0x0484, 'KYUREM_WHITE', '7d785a5faa64'),
    1001: (670, 0x0c02, 'FLOETTE_ETERNAL', '4a41435c7d80'),
    1002: (705, 0x0412, 'SLIGGOO_HISUI', '3a4b53285371'),
    894: (724, 0x1c00, 'DECIDUEYE_HISUI', '5870503c5f5f'),
    1099: (898, 0x0c80, 'CALYREX_ICE', '64a596325582'),
    1100: (898, 0x0400, 'CALYREX_SHADOW', '64555096a564'),
}


def extended_index():
    masks = (*struct.unpack('<92H', teaching_legacy._data()['dict']),
             *teaching_legacy_extended.EXTRA_MASKS, *previous.EXTRA_MASKS)
    result = bytearray(previous.extended_index())
    for species, (_, mask, _, _) in ADDITIONS.items():
        if result[species] or masks.count(mask) != 1:
            raise RomError('Regional-form teaching mask or original index changed')
        result[species] = masks.index(mask)
    return bytes(result)


def check_identity(project, additions=ADDITIONS):
    rom = project.rom
    dex = rom.pointer(0x6d4bc)
    if dex != rom.pointer(0x6d448):
        raise RomError('Native species-to-Dex references disagree')
    names = project.adapter.species_offset('species_names')
    stats = project.adapter.species_offset('species')
    for species, (number, _, _, source_stats) in additions.items():
        if struct.unpack('<H', rom.read(dex + (species - 1)*2, 2))[0] != number:
            raise RomError(f'Species {species} no longer has its reviewed Dex identity')
        if rom.read(stats + species*28, 6) != bytes.fromhex(source_stats):
            raise RomError(f'Species {species} no longer has its reviewed form stats')
        original = SPECIES_OFFSETS['species_names'] + species*11
        if rom.read(names + species*11, 11) != rom.source[original:original+11]:
            raise RomError(f'Species {species} name no longer matches the original ROM')


def install(project, expected_working_sha256):
    rom = project.rom
    if hashlib.sha256(rom.data).hexdigest() != expected_working_sha256:
        raise RomError('Regional-form teaching requires the reviewed project state')
    if teaching_extra.validate(project):
        raise RomError('Existing legacy teaching must validate before extension')
    original = previous.extended_index()
    if bytes(rom.read(teaching_legacy.SPECIES+i*28+27, 1)[0] for i in range(1200)) != original:
        raise RomError('Previous later-generation teaching extension is required')
    check_identity(project)
    expected = extended_index()
    with rom.transaction('Extend SV teaching to uniquely identified old forms'):
        for species in ADDITIONS:
            at = teaching_legacy.SPECIES + species*28 + 27
            if rom.read(at, 1) != original[species:species+1]:
                raise RomError(f'Species {species} teaching index was modified')
            rom.write(at, expected[species:species+1])
        errors = teaching_extra.validate(project)
        if errors:
            raise RomError(errors[0]['message'])
    return {'species': len(ADDITIONS), 'assignments': sum(mask.bit_count() for _, mask, _, _ in ADDITIONS.values())}
