"""Extend reviewed SV teaching to uniquely identified later-generation base forms."""
import hashlib
import struct

from . import teaching_extra, teaching_legacy, teaching_legacy_extended as previous
from .adapters import SPECIES_OFFSETS
from .rom import RomError

# ID: (National Dex, move mask, pinned upstream symbol, base stats in native order).
ADDITIONS = {
    279: (254, 0x1c04, 'SCEPTILE', '465541786955'),
    282: (257, 0x1600, 'BLAZIKEN', '507846506e46'),
    285: (260, 0x040a, 'SWAMPERT', '646e5a3c555a'),
    394: (282, 0x0441, 'GARDEVOIR', '444141507d73'),
    322: (302, 0x0400, 'SABLEYE', '324b4b324141'),
    357: (308, 0x1c00, 'MEDICHAM', '3c3c4b503c4b'),
    340: (323, 0x0e00, 'CAMERUPT', '46644628694b'),
    334: (330, 0x0445, 'FLYGON', '506450645050'),
    359: (334, 0x0c85, 'ALTARIA', '4b465a504669'),
    378: (354, 0x0c20, 'BANETTE', '40734141533f'),
    347: (362, 0x0c92, 'GLALIE', '505050505050'),
    397: (373, 0x0604, 'SALAMENCE', '5f8750646e50'),
    400: (376, 0x0c48, 'METAGROSS', '508782465f5a'),
    407: (380, 0x0407, 'LATIAS', '50505a6e6e82'),
    408: (381, 0x0446, 'LATIOS', '505a506e826e'),
    404: (382, 0x0402, 'KYOGRE', '64645a5a968c'),
    405: (383, 0x0400, 'GROUDON', '64968c5a645a'),
    406: (384, 0x0404, 'RAYQUAZA', '69965a5f965a'),
    498: (445, 0x0404, 'GARCHOMP', '6c825f665055'),
    501: (448, 0x1c00, 'LUCARIO', '466e465a7346'),
    513: (460, 0x0c9a, 'ABOMASNOW', '5a5c4b3c5c55'),
    528: (475, 0x1401, 'GALLADE', '447d41504173'),
    532: (479, 0x0400, 'ROTOM', '32324d5b5f4d'),
    536: (483, 0x0400, 'DIALGA', '6478785a9664'),
    537: (484, 0x0482, 'PALKIA', '5a7864649678'),
    556: (503, 0x1482, 'SAMUROTT', '5f6455466c46'),
    602: (549, 0x0c01, 'LILLIGANT', '463c4b5a6e4b'),
    623: (570, 0x0400, 'ZORUA', '284128415028'),
    624: (571, 0x0400, 'ZOROARK', '3c693c69783c'),
    681: (628, 0x0400, 'BRAVIARY', '647b4b50394b'),
    699: (646, 0x0484, 'KYUREM', '7d825a5f825a'),
    758: (705, 0x0402, 'SLIGGOO', '444b353c5371'),
    759: (706, 0x0406, 'GOODRA', '5a6446506e96'),
    766: (713, 0x0492, 'AVALUGG', '5f75b81c2c2e'),
    772: (719, 0x0480, 'DIANCIE', '326496326496'),
    777: (724, 0x0c00, 'DECIDUEYE', '4e6b4b466464'),
    853: (800, 0x0400, 'NECROZMA', '616b654f7f59'),
    1192: (890, 0x0400, 'ETERNATUS', '8c555f82915f'),
    1098: (898, 0x0400, 'CALYREX', '645050505050'),
}
EXTRA_MASKS = (0x0441, 0x0445, 0x0446, 0x0484, 0x0c85, 0x0c9a, 0x1401, 0x1482, 0x1c04)
EXTRA_ADDRESS = previous.EXTRA_ADDRESS + len(previous.EXTRA_DATA)
EXTRA_DATA = struct.pack('<9H', *EXTRA_MASKS)


def extended_index():
    masks = (*struct.unpack('<92H', teaching_legacy._data()['dict']), *previous.EXTRA_MASKS, *EXTRA_MASKS)
    result = bytearray(previous.extended_index())
    for species, (_, mask, _, _) in ADDITIONS.items():
        if result[species] or masks.count(mask) != 1:
            raise RomError('Later-generation teaching mask or original index changed')
        result[species] = masks.index(mask)
    return bytes(result)


def check_identity(project):
    rom = project.rom
    dex = rom.pointer(0x6d4bc)
    if dex != rom.pointer(0x6d448):
        raise RomError('Native species-to-Dex references disagree')
    names = project.adapter.species_offset('species_names')
    stats = project.adapter.species_offset('species')
    for species, (number, _, _, source_stats) in ADDITIONS.items():
        if struct.unpack('<H', rom.read(dex + (species - 1) * 2, 2))[0] != number:
            raise RomError(f'Species {species} no longer has its reviewed Dex identity')
        if rom.read(stats + species * 28, 6) != bytes.fromhex(source_stats):
            raise RomError(f'Species {species} no longer has its reviewed base stats')
        original = SPECIES_OFFSETS['species_names'] + species * 11
        if rom.read(names + species * 11, 11) != rom.source[original:original + 11]:
            raise RomError(f'Species {species} name no longer matches the original ROM')


def install(project, expected_working_sha256):
    rom = project.rom
    if hashlib.sha256(rom.data).hexdigest() != expected_working_sha256:
        raise RomError('Later-generation teaching requires the reviewed project state')
    if teaching_extra.validate(project):
        raise RomError('Existing legacy teaching must validate before extension')
    original = previous.extended_index()
    if bytes(rom.read(teaching_legacy.SPECIES + i * 28 + 27, 1)[0] for i in range(1200)) != original:
        raise RomError('Previous base-form teaching extension is required')
    check_identity(project)
    expected = extended_index()
    with rom.transaction('Extend SV teaching to uniquely identified later base forms'):
        if rom.read(EXTRA_ADDRESS, len(EXTRA_DATA)) != b'\xff' * len(EXTRA_DATA):
            raise RomError('Extended legacy teaching masks require empty adjacent space')
        rom.allocate(len(EXTRA_DATA), alignment=2, at=EXTRA_ADDRESS)
        rom.write(EXTRA_ADDRESS, EXTRA_DATA)
        for species in ADDITIONS:
            at = teaching_legacy.SPECIES + species * 28 + 27
            if rom.read(at, 1) != original[species:species + 1]:
                raise RomError(f'Species {species} teaching index was modified')
            rom.write(at, expected[species:species + 1])
        errors = teaching_extra.validate(project)
        if errors:
            raise RomError(errors[0]['message'])
    return {'species': len(ADDITIONS), 'assignments': sum(mask.bit_count() for _, mask, _, _ in ADDITIONS.values())}
