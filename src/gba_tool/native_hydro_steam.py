"""Reuse the native sunny-weather damage boost for Hydro Steam."""
import struct

from . import dragonize, gen9
from .adapters import encode_text
from .move_addition import DESCRIPTIONS
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256

MOVE, HOOK = 963, 0x1D5FFE4
BEFORE = bytes.fromhex('8622120113420fd0')
ROW = bytes.fromhex('00500b640f00000032000109')
DESCRIPTION = '晴天增威，能使自己解冻。'


def entry():
    # r0 and r1 are overwritten by every native continuation from this point.
    words = [0x2286, 0x0112, 0x4213, 0xD006, 0, 0x8800, 0, 0x4288,
             0xD003, 0, 0x4718, 0, 0x4718, 0, 0x4718, 0x46C0]
    data = bytearray(struct.pack('<' + 'H' * len(words), *words))
    for index, reg, value in ((4, 0, 0x020241EA), (6, 1, MOVE),
                              (9, 3, 0x09D5FFED), (11, 3, 0x09D6000D),
                              (13, 3, 0x09D5FFF3)):
        offset = len(data) - ((index * 2 + 4) & ~3)
        struct.pack_into('<H', data, index * 2, 0x4800 | reg << 8 | offset // 4)
        data.extend(struct.pack('<I', value))
    return bytes(data)


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or rom.source[HOOK:HOOK + 8] != BEFORE:
        raise RomError('Hydro Steam requires the verified weather damage branch')
    rom.authorize(HOOK, HOOK + 8, 'UE55 Hydro Steam sunny-weather damage')


def validate(project):
    rom, manager = project.rom, project.move_addition
    try:
        raw = rom.read(HOOK, 8)
        if raw == BEFORE:
            return []
        if raw[:4] != bytes.fromhex('00480047'):
            raise RomError('Hydro Steam weather branch differs')
        target = struct.unpack('<I', raw[4:])[0] - GBA_BASE - 1
        desc = rom.pointer(manager.offset('descriptions') + (MOVE - 1) * 4)
        text = encode_text(DESCRIPTION)
        if ((target, target + len(entry())) not in rom.allocations
                or rom.read(target, len(entry())) != entry()
                or rom.read(manager.offset('stats') + MOVE * 12, 12) != ROW
                or (desc, desc + len(text)) not in rom.allocations
                or rom.read(desc, len(text)) != text):
            raise RomError('Hydro Steam helper, move row or description differs')
        return []
    except (RomError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Hydro Steam: {error}'}]


def install(project):
    rom, manager = project.rom, project.move_addition
    source = next(x for x in gen9.load_pack()['moves'] if x['key'] == 'hydro_steam')
    baseline = int.from_bytes(rom.source[DESCRIPTIONS:DESCRIPTIONS + 4], 'little') - GBA_BASE
    pointer = manager.offset('descriptions') + (MOVE - 1) * 4
    if (rom.sha256 != VERIFIED_SHA256 or manager.layout['count'] <= MOVE
            or source['fields'] != {'power': 80, 'accuracy': 100, 'pp': 15, 'priority': 0}
            or source['type_name'] != 'WATER' or source['category_name'] != 'SPECIAL'
            or source['reference_effect'] != 'EFFECT_HYDRO_STEAM'
            or rom.read(HOOK, 8) != BEFORE
            or rom.read(manager.offset('stats') + MOVE * 12, 12) != ROW
            or rom.pointer(pointer) != baseline
            or project.adapter.get_record('moves', MOVE)['name'] != '水蒸气'):
        raise RomError('Hydro Steam pinned numeric slot or weather path differs')
    authorize(rom)
    with rom.transaction('Reuse sunny-weather damage for Hydro Steam'):
        target = dragonize._allocate_best(rom, len(entry()), 0, len(rom.data))
        rom.write(target, entry())
        rom.write(HOOK, bytes.fromhex('00480047') + struct.pack('<I', GBA_BASE + target + 1))
        text = encode_text(DESCRIPTION)
        desc = dragonize._allocate_best(rom, len(text), 0, len(rom.data))
        rom.write(desc, text)
        rom.write_pointer(pointer, desc)
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'move': MOVE, 'helper': target, 'effect': 'sunny-weather damage 1.5x',
            'full_battle_verified': False}
