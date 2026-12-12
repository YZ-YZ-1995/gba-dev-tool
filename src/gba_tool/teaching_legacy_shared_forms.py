"""Reuse the same SV teaching for forms with a shared upstream learnset."""
import hashlib
import struct

from . import teaching_extra, teaching_legacy, teaching_legacy_extended
from . import teaching_legacy_more, teaching_legacy_forms as previous
from .rom import RomError

# ID: (National Dex, move mask, upstream species, native base stats).
ADDITIONS = {
    475: (422, 0x0482, 'SHELLOS', '4c303022393e'),
    984: (422, 0x0482, 'SHELLOS', '4c303022393e'),
    476: (423, 0x0482, 'GASTRODON', '6f5344275c52'),
    985: (423, 0x0482, 'GASTRODON', '6f5344275c52'),
    540: (487, 0x0400, 'GIRATINA', '9664785a6478'),
    898: (487, 0x0400, 'GIRATINA', '9678645a7864'),
    603: (550, 0x0482, 'BASCULIN', '465c41625037'),
    966: (550, 0x0482, 'BASCULIN', '465c41625037'),
    989: (550, 0x0482, 'BASCULIN', '465c41625037'),
    639: (586, 0x0c00, 'SAWSBUCK', '5064465f3c46'),
    694: (641, 0x0482, 'TORNADUS', '4f73466f7d50'),
    899: (641, 0x0482, 'TORNADUS', '4f6450796e5a'),
    695: (642, 0x0500, 'THUNDURUS', '4f73466f7d50'),
    900: (642, 0x0500, 'THUNDURUS', '4f6946659150'),
    698: (645, 0x0400, 'LANDORUS', '597d5a657350'),
    901: (645, 0x0400, 'LANDORUS', '59915a5b6950'),
    700: (647, 0x1c02, 'KELDEO', '5b485a6c815a'),
    986: (647, 0x1c02, 'KELDEO', '5b485a6c815a'),
    701: (648, 0x0401, 'MELOETTA', '644d4d5a8080'),
    965: (648, 0x0401, 'MELOETTA', '64805a804d4d'),
    794: (741, 0x0c01, 'ORICORIO', '4b46465d6246'),
    972: (741, 0x0c01, 'ORICORIO', '4b46465d6246'),
    973: (741, 0x0c01, 'ORICORIO', '4b46465d6246'),
    974: (741, 0x0c01, 'ORICORIO', '4b46465d6246'),
    831: (778, 0x0c20, 'MIMIKYU', '375a50603269'),
    997: (778, 0x0c20, 'MIMIKYU', '375a50603269'),
    1086: (875, 0x0492, 'EISCUE', '4b506e32415a'),
    1177: (875, 0x0492, 'EISCUE', '4b5046824132'),
    1087: (877, 0x0400, 'MORPEKO', '3a5f3a61463a'),
    1179: (877, 0x0400, 'MORPEKO', '3a5f3a61463a'),
    891: (902, 0x0482, 'BASCULEGION', '7870414e504b'),
    892: (902, 0x0482, 'BASCULEGION', '785c414e644b'),
    1023: (905, 0x0401, 'ENAMORUS', '4a73466a8750'),
    1024: (905, 0x0401, 'ENAMORUS', '4a736e2e8764'),
    1025: (905, 0x0401, 'ENAMORUS', '4a73466a8750'),
}


def extended_index():
    masks = (*struct.unpack('<92H', teaching_legacy._data()['dict']),
             *teaching_legacy_extended.EXTRA_MASKS, *teaching_legacy_more.EXTRA_MASKS)
    result = bytearray(previous.extended_index())
    for species, (_, mask, _, _) in ADDITIONS.items():
        if result[species] or masks.count(mask) != 1:
            raise RomError('Shared-form teaching mask or original index changed')
        result[species] = masks.index(mask)
    return bytes(result)


def install(project, expected_working_sha256):
    rom = project.rom
    if hashlib.sha256(rom.data).hexdigest() != expected_working_sha256:
        raise RomError('Shared-form teaching requires the reviewed project state')
    if teaching_extra.validate(project):
        raise RomError('Existing legacy teaching must validate before extension')
    original = previous.extended_index()
    if bytes(rom.read(teaching_legacy.SPECIES+i*28+27, 1)[0] for i in range(1200)) != original:
        raise RomError('Previous regional-form teaching extension is required')
    previous.check_identity(project, ADDITIONS)
    expected = extended_index()
    with rom.transaction('Extend SV teaching to forms sharing upstream learnsets'):
        for species in ADDITIONS:
            at = teaching_legacy.SPECIES + species*28 + 27
            if rom.read(at, 1) != original[species:species+1]:
                raise RomError(f'Species {species} teaching index was modified')
            rom.write(at, expected[species:species+1])
        errors = teaching_extra.validate(project)
        if errors:
            raise RomError(errors[0]['message'])
    return {'species': len(ADDITIONS), 'assignments': sum(mask.bit_count() for _, mask, _, _ in ADDITIONS.values())}
