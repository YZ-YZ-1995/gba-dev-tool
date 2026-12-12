"""Reuse the native move-power dispatch for Psyblade's electric-terrain bonus."""
import struct

from . import dragonize, gen9, native_temper_flare
from .adapters import encode_text
from .move_addition import ANIMATIONS, DESCRIPTIONS
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256

MOVE, HOOK = 962, 0x1D5E60C
BEFORE = bytes.fromhex('0500587803040193')
ROW = bytes.fromhex('00500e640f00000033000009')
DESCRIPTION = '电场时威力提高。'
# shortcut: retain the existing default animation until a dedicated animation exists.


def entry():
    words, labels, branches, literals = [], {}, [], []

    def emit(*items):
        words.extend(items)

    def literal(reg, value):
        literals.append((len(words), reg, value))
        emit(0)

    emit(0x0005, 0x7858, 0x0403, 0x9301)  # Reproduce the overwritten instructions.
    literal(4, MOVE)
    emit(0x42A5)
    branches.append((len(words), 'legacy'))
    emit(0)
    literal(4, 0x02024218)
    emit(0x6824, 0x34D4, 0x6824, 0x23F0, 0x025B, 0x421C)
    branches.append((len(words), 'legacy'))
    emit(0)
    emit(0x2478)  # 80 * 1.5, matching the pinned move row.
    literal(3, 0x09D5EF9F)
    emit(0x4718)
    labels['legacy'] = len(words) * 2
    emit(0x9B01)
    literal(4, 0x09D5E615)
    emit(0x4720)
    for index, label in branches:
        delta = labels[label] - (index * 2 + 4)
        words[index] = 0xD100 | ((delta // 2) & 0xFF) if index == branches[0][0] else 0xD000 | ((delta // 2) & 0xFF)
    if len(words) % 2:
        emit(0x46C0)
    data = bytearray(struct.pack('<' + 'H' * len(words), *words))
    for index, register, value in literals:
        offset = len(data) - ((index * 2 + 4) & ~3)
        struct.pack_into('<H', data, index * 2, 0x4800 | register << 8 | offset // 4)
        data.extend(struct.pack('<I', value))
    return bytes(data)


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or rom.source[HOOK:HOOK + 8] != BEFORE:
        raise RomError('Psyblade requires the verified native power dispatch')
    rom.authorize(HOOK, HOOK + 8, 'UE55 Psyblade terrain power dispatch')


def validate(project):
    rom, manager = project.rom, project.move_addition
    try:
        raw = rom.read(HOOK, 8)
        if raw == BEFORE:
            return []
        target = struct.unpack('<I', raw[4:])[0] - GBA_BASE - 1
        desc = rom.pointer(manager.offset('descriptions') + (MOVE - 1) * 4)
        text = encode_text(DESCRIPTION)
        if (raw != native_temper_flare.hook(GBA_BASE + target)
                or (target, target + len(entry())) not in rom.allocations
                or rom.read(target, len(entry())) != entry()
                or rom.read(manager.offset('stats') + MOVE * 12, 12) != ROW
                or (desc, desc + len(text)) not in rom.allocations
                or rom.read(desc, len(text)) != text):
            raise RomError('Psyblade helper, row or description differs')
        return []
    except (RomError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Psyblade: {error}'}]


def install(project):
    rom, manager = project.rom, project.move_addition
    source = next(x for x in gen9.load_pack()['moves'] if x['key'] == 'psyblade')
    baseline = int.from_bytes(rom.source[DESCRIPTIONS:DESCRIPTIONS + 4], 'little') - GBA_BASE
    if (rom.sha256 != VERIFIED_SHA256 or manager.layout['count'] <= MOVE
            or source['fields'] != {'power': 80, 'accuracy': 100, 'pp': 15, 'priority': 0}
            or source['type_name'] != 'PSYCHIC' or source['category_name'] != 'PHYSICAL'
            or source['reference_effect'] != 'EFFECT_TERRAIN_BOOST'
            or rom.read(HOOK, 8) != BEFORE
            or rom.read(manager.offset('stats') + MOVE * 12, 12) != ROW
            or rom.read(ANIMATIONS + MOVE * 4, 4) != rom.source[ANIMATIONS + 4:ANIMATIONS + 8]
            or rom.pointer(manager.offset('descriptions') + (MOVE - 1) * 4) != baseline
            or project.adapter.get_record('moves', MOVE)['name'] != '精神剑'):
        raise RomError('Psyblade pinned numeric slot or native power path differs')
    authorize(rom)
    with rom.transaction('Reuse electric terrain for Psyblade power'):
        target = dragonize._allocate_best(rom, len(entry()), 0, len(rom.data))
        rom.write(target, entry())
        rom.write(HOOK, native_temper_flare.hook(GBA_BASE + target))
        text = encode_text(DESCRIPTION)
        desc = dragonize._allocate_best(rom, len(text), 0, len(rom.data))
        rom.write(desc, text)
        rom.write_pointer(manager.offset('descriptions') + (MOVE - 1) * 4, desc)
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'move': MOVE, 'helper': target, 'power': '80; 120 during Electric Terrain',
            'full_battle_verified': False}
