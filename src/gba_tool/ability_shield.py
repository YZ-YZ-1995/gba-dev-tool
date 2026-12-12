"""Protect existing native ability queries and replacement paths with Ability Shield."""
import struct

from .adapters import decode_text, encode_text
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .shop_descriptions import matches_owned
from .wind_abilities import _assemble, _call, _jump

ITEM, EFFECT = 834, 224
DESCRIPTION = '保护特性，防止被更改、压制或忽略。'
HOOKS = (0x1D45A0C, 0x1D46C84, 0x1D46CEC, 0x1D47FCC)
BEFORE = tuple(bytes.fromhex(x) for x in (
    '284b7200d75a0393', '5a0003305453584a',
    '039a008a7b004900', 'd34803f051f82988'))
POINTERS = (0x1D79E50 + 0x33 * 4, 0x1D79E50 + 0x36 * 4,
            0x1D77120 + 0xD3 * 4, 0x1D77120 + 0xDA * 4)
ORIGINALS = (0x09D672CD, 0x09D66FC5, 0x08055149, 0x0805548D)
# The helper deliberately uses the native raw-item lookup, bypassing Klutz only.
DEPENDENCIES = ((0x1D686A4, 0x1D68748), (0x1D3806A, 0x1D38082))


def _helper():
    return _assemble([
        ('h', 0xB510, 0x0004, 0x2100), *_call(0x09D686A4),
        ('h', 0x28E0), ('b', 1, 'no'),
        ('ldr', 1, 0x02024218), ('h', 0x6809, 0x000A, 0x32D4, 0x8812),
        ('ldr', 3, 0x1C0), ('h', 0x421A), ('b', 1, 'no'),
        ('h', 0x2230, 0x4362, 0x5C50, 0x2307, 0x4018), ('b', 1, 'no'),
        ('h', 0x2001, 0xBD10),
        ('label', 'no'), ('h', 0x2000, 0xBD10),
        ('label', 'call'), ('h', 0x4718),
    ])


def _native(index, helper):
    code = [('h', 0xB40F)]
    if index == 0:
        code += [('h', 0x0030)]  # r6 is the queried battler, after Gastro Acid.
    elif index in (1, 2):
        code += [('ldr', 0, 0x0202420B), ('h', 0x7800)]
    else:
        code += [('h', 0x0038)]
    code += _call(helper) + [('h', 0x2800), ('b', 1, 'blocked')]
    if index == 2:
        code += [('h', 0x0038)] + _call(helper) + [('h', 0x2800), ('b', 1, 'blocked')]
    code += [('h', 0xBC0F)]
    if index == 0:
        code += [('ldr', 3, 0x0203F000), ('h', 0x0072, 0x5AD7, 0x9303)] + _jump(0x09D45A14)
    elif index == 1:
        code += [('h', 0x7833, 0x005A, 0x3003, 0x5354), ('ldr', 2, 0x02024218)] + _jump(0x09D46C8C)
    elif index == 2:
        code += [('h', 0x9A03, 0x8A00, 0x007B, 0x0049)] + _jump(0x09D46CF4)
    else:
        code += [('ldr', 0, 0x09D07366)] + _call(0x09D4B074) + [('h', 0x8829)] + _jump(0x09D47FD4)
    code += [('label', 'blocked'), ('h', 0xBC0F)]
    if index == 0:
        code += [('h', 0x2001)] + _jump(0x09D45AA6)
    else:
        if index == 3:
            code += [('h', 0x2024, 0x8028)]
        code += _jump(0x09D48470 if index == 3 else 0x09D4854C)
    return _assemble(code + [('label', 'call'), ('h', 0x4718)])


def _command(index, helper):
    code = [('h', 0xB510)]
    if index == 0:
        # Native 83/33 parameter 4 is the ability-changing phase. Other phases
        # still invoke the untouched function and retain its existing messages.
        code += [('ldr', 0, 0x02024214), ('h', 0x6800, 0x7800, 0x2804), ('b', 1, 'old'),
                 ('ldr', 0, 0x020241EA), ('h', 0x8800, 0x210C, 0x4348),
                 ('ldr', 1, 0x0804E9F0), ('h', 0x6809, 0x1809, 0x7A4C, 0x2C03),
                 ('b', 8, 'old'), ('h', 0x2C01), ('b', 0, 'attacker')]
    elif index == 2:
        code += [('h', 0x2401), ('b', 14, 'attacker')]
    else:
        code += [('h', 0x2400 if index == 3 else 0x2402)]
    code += [('ldr', 0, 0x0202420C), ('h', 0x7800)] + _call(helper)
    code += [('h', 0x2800), ('b', 1, 'blocked'), ('h', 0x2C00), ('b', 1, 'old'),
             ('label', 'attacker'), ('ldr', 0, 0x0202420B), ('h', 0x7800)] + _call(helper)
    code += [('h', 0x2800), ('b', 0, 'old'), ('label', 'blocked')]
    if index == 1:
        code += _call(0x09D65C64)
    else:
        code += [('ldr', 0, 0x02024214), ('h', 0x6800, 0x3001)] + _call(0x09D3806A)
        code += [('ldr', 1, 0x02024214), ('h', 0x6008)]
    code += [('h', 0xBD10), ('label', 'old'), ('h', 0xBC10, 0xBC08, 0x469E)]
    code += [('ldr', 3, ORIGINALS[index]), ('h', 0x4718)]
    return _assemble(code + [('label', 'call'), ('h', 0x4718)])


def parts(base):
    data, offsets = bytearray(_helper()), []
    for i in range(8):
        offsets.append(len(data))
        data.extend(_native(i, base) if i < 4 else _command(i - 4, base))
    return bytes(data), offsets


def hook(target):
    return bytes.fromhex('004b1847') + struct.pack('<I', GBA_BASE + target + 1)


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256
            or any(rom.source[a:a + 8] != b for a, b in zip(HOOKS, BEFORE))
            or any(struct.unpack_from('<I', rom.source, a)[0] != p for a, p in zip(POINTERS, ORIGINALS))):
        raise RomError('Ability Shield requires the verified native ability dispatchers')
    for at, size in [(a, 8) for a in HOOKS] + [(a, 4) for a in POINTERS]:
        if not rom._writable(at, at + size):
            rom.authorize(at, at + size, 'UE55 Ability Shield protection')


def _runtime(rom):
    if rom.sha256 != VERIFIED_SHA256:
        raise RomError('Ability Shield source fingerprint differs')
    at = struct.unpack_from('<I', rom.read(HOOKS[0], 8), 4)[0] - GBA_BASE - 1
    _, preliminary = parts(GBA_BASE)
    at -= preliminary[0]
    payload, offsets = parts(GBA_BASE + at)
    if ((at, at + len(payload)) not in rom.allocations or rom.read(at, len(payload)) != payload
            or any(rom.read(a, 8) != hook(at + off) for a, off in zip(HOOKS, offsets[:4]))
            or any(rom.pointer(a) != at + off + 1 for a, off in zip(POINTERS, offsets[4:]))):
        raise RomError('Ability Shield hooks or complete registered runtime differ')
    return at


def recognized(rom, ident):
    if ident != ITEM:
        return False
    try:
        _runtime(rom)
        row = rom.pointer(0xD7490) + ITEM * 44
        return (decode_text(rom.read(row, 14)) == '特性护具'
                and rom.read(row + 18, 2) == bytes((EFFECT, 0)))
    except (RomError, ValueError, struct.error):
        return False


def approved_native_dependency(rom):
    """The existing Mycelium Might verifier accepts only this complete owner."""
    if rom.read(HOOKS[0], 8) == BEFORE[0]:
        return False
    _runtime(rom)
    _dependencies(rom)
    return True


def _dependencies(rom):
    for start, end in DEPENDENCIES:
        if rom.read(start, end - start) != rom.source[start:end]:
            raise RomError('Ability Shield raw item or script reader dependency differs')


def validate(project):
    rom = project.rom
    try:
        native = tuple(rom.read(a, 8) for a in HOOKS)
        pointers = tuple(rom.pointer(a) + GBA_BASE for a in POINTERS)
        row = project.item_addition.offset + ITEM * 44
        if native == BEFORE and pointers == ORIGINALS:
            if project.item_addition.new_id_count > ITEM - 800 and rom.read(row + 18, 1) == bytes((EFFECT,)):
                raise RomError('Ability Shield item is active without its runtime')
            return []
        _runtime(rom)
        _dependencies(rom)
        if decode_text(rom.read(row, 14)) != '特性护具' or rom.read(row + 18, 2) != bytes((EFFECT, 0)):
            raise RomError('Ability Shield item identity or held effect differs')
        if any(i != ITEM and rom.read(project.item_addition.offset + i * 44 + 18, 1) == bytes((EFFECT,))
               for i in range(800 + project.item_addition.new_id_count)):
            raise RomError('Ability Shield held effect belongs to another item')
        text, expected = rom.pointer(row + 20), encode_text(DESCRIPTION)
        if not matches_owned(rom, ITEM, text, expected):
            raise RomError('Ability Shield registered description differs')
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': 'Ability Shield: ' + str(error)}]


def install(project):
    rom = project.rom
    authorize(rom)
    table, row = project.item_addition.offset, project.item_addition.offset + ITEM * 44
    if (tuple(rom.read(a, 8) for a in HOOKS) != BEFORE
            or tuple(rom.pointer(a) + GBA_BASE for a in POINTERS) != ORIGINALS
            or project.item_addition.new_id_count <= ITEM - 800
            or decode_text(rom.read(row, 14)) != '特性护具' or rom.read(row + 18, 2) != b'\0\0'):
        raise RomError('Ability Shield requires its untouched inert item and dispatchers')
    if any(rom.read(table + i * 44 + 18, 1) == bytes((EFFECT,))
           for i in range(800 + project.item_addition.new_id_count)):
        raise RomError('Ability Shield held effect is already used')
    _dependencies(rom)
    with rom.transaction('Protect native ability queries and replacements with Ability Shield'):
        data, _ = parts(GBA_BASE)
        at = _allocate_best(rom, len(data), 0, len(rom.data))
        data, offsets = parts(GBA_BASE + at)
        rom.write(at, data)
        for a, off in zip(HOOKS, offsets[:4]):
            rom.write(a, hook(at + off))
        for a, off in zip(POINTERS, offsets[4:]):
            rom.write_pointer(a, at + off + 1)
        description = encode_text(DESCRIPTION)
        text = _allocate_best(rom, len(description), 0, len(rom.data))
        rom.write(text, description)
        rom.write_pointer(row + 20, text)
        rom.write(row + 18, bytes((EFFECT,)))
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'item': ITEM, 'effect': EFFECT, 'code': at, 'text': text,
            'runtime_bytes': len(data), 'bytes': len(data) + len(description)}
