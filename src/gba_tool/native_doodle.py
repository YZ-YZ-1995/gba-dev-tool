"""Doodle reuses Role Play's cleanup, weather and switch-in ability scripts.

Both receivers are checked before the first write. The ordinary Role Play and
Skill Swap dispatcher, including Ability Shield, keeps its original behavior.
The extra two script phases select the living partner and restore the attacker;
they need no persistent RAM beyond the native Role Play scratch fields.
"""
import hashlib
import struct

from . import ability_shield, gen9
from .adapters import encode_text
from .dragonize import _allocate_best
from .move_addition import ANIMATIONS, DESCRIPTIONS, STATS
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call, _jump

MOVE, TEMPLATE = 954, 272
HOOK, EFFECT = 0x1D672CC, 0x1D045F0
BEFORE = bytes.fromhex('f0b57a4b1a681478')
EFFECT_BEFORE = bytes.fromhex('f659d009')
NUMERIC_ROW = bytes.fromhex('000000640a00000032000209')
ROW = bytes.fromhex('2a0000640a00000000010209')
TEMPLATE_ROW = bytes.fromhex('2a000e000a00000000010209')
DESCRIPTION = '描绘对手，让自己与存活同伴获得对手的特性。'
DEPENDENCIES = (
    (0x1D672CC, 0x1D674E4, '8de058ee33a55f68e9d76b03d42ccdc0781ec72140687252309fb98d383f8d70'),
    (0x1D79DFC, 0x1D79E48, '2f1a0c6353f379579e41a9f6db7889b457a54f93b3d30c3ff916647a346ccd57'),
    (0x1D6221C, 0x1D622A0, 'ac631629c02f9a96b0e1211b9d51bfa7507e08ac38b8ea9310ca427ef71263f2'),
    (0x1D059F6, 0x1D05A2F, 'e53cf0709b082bbe93840a05812decdddea03ba0942b7e01d9bed3a6e5d627a9'),
    (0x1D07326, 0x1D07343, '28fe9cf7551c499f034032d8db5a6cf4c7757152ca1d67f508cb64e87827e8ff'),
)


def partner():
    # r0=attacker -> living present partner, or 0xff. Explicitly reject unused
    # slots even if their old battle-mon bytes are nonzero in a fixture.
    return _assemble([
        ('h', 0xB510, 0x2202, 0x4050, 0x0004),
        ('ldr', 1, 0x0202406C), ('h', 0x7809, 0x4288), ('b', 2, 'none'),
        *_call(0x09D5B0A4), ('h', 0x2800), ('b', 0, 'none'),
        ('h', 0x0020, 0xBD10), ('label', 'none'), ('h', 0x20FF, 0xBD10),
        ('label', 'call'), ('h', 0x4718),
    ])


def receiver(shield_helper):
    # Use the native suppression list. Role Play's distinct overwrite list has
    # additional exceptions which do not apply to Doodle. The shared reviewed
    # membership helper supplies new Gen 9 entries; no second list is stored.
    return _assemble([
        ('h', 0xB510, 0x0004, 0x0040), ('ldr', 1, 0x0203F000),
        ('h', 0x5A08), ('ldr', 1, 0x09D79DBE), *_call(0x09D66E84),
        ('h', 0x2800), ('b', 1, 'blocked'),
        ('h', 0x0020), *_call(shield_helper),
        ('h', 0xBD10), ('label', 'blocked'), ('h', 0x2001, 0xBD10),
        ('label', 'call'), ('h', 0x4718),
    ])


def command(partner_at, receiver_at):
    return _assemble([
        ('ldr', 0, 0x020241EA), ('h', 0x8800), ('ldr', 1, MOVE),
        ('h', 0x4288), ('b', 1, 'old'),
        ('ldr', 0, 0x02024214), ('h', 0x6800, 0x7800, 0x2804), ('b', 0, 'copy'),
        ('h', 0x2805), ('b', 0, 'next'), ('h', 0x2806), ('b', 0, 'restore'),
        ('label', 'old'), ('h', 0xB5F0), ('ldr', 3, 0x02024214),
        ('h', 0x681A, 0x7814), *_jump(0x09D672D4),
        ('label', 'copy'), ('h', 0xB5F0),
        ('ldr', 0, 0x0202420B), ('h', 0x7804, 0x7845),
        ('ldr', 3, 0x0203F000), ('h', 0x0068, 0x5A1E, 0x2E00), ('b', 0, 'fail'),
        ('h', 0x0060, 0x5A18, 0x42B0), ('b', 0, 'fail'),
        ('h', 0x0030), ('ldr', 1, 0x09D79E18), *_call(0x09D66E84),
        ('h', 0x2800), ('b', 1, 'fail'),
        ('h', 0x0020), *_call(receiver_at), ('h', 0x2800), ('b', 1, 'fail'),
        ('h', 0x0020), *_call(partner_at), ('h', 0x28FF), ('b', 0, 'write'),
        *_call(receiver_at), ('h', 0x2800), ('b', 1, 'fail'),
        ('label', 'write'),
        # Keep Role Play's own saved attacker/target and message selection.
        ('ldr', 3, 0x02024218), ('h', 0x681B, 0x33FF, 0x01A1,
                                  0x7D18, 0x223F, 0x4010, 0x4308, 0x7518,
                                  0x7D58, 0x2203, 0x4390, 0x4328, 0x7558),
        ('ldr', 3, 0x0203F000), ('h', 0x0060, 0x521E),
        ('ldr', 3, 0x0203F008), ('h', 0x801E),
        ('ldr', 3, 0x02024332), ('h', 0x2201, 0x715A),
        ('ldr', 3, 0x02024214), ('h', 0x681A, 0x3205, 0x601A),
        *_call(0x09D6221C), ('h', 0xBDF0),
        ('label', 'fail'), ('ldr', 3, 0x02024214), ('h', 0x6818, 0x3001),
        *_call(0x09D3806A), ('ldr', 3, 0x02024214), ('h', 0x6018, 0xBDF0),
        ('label', 'next'), ('h', 0xB510), ('ldr', 4, 0x0202420B),
        ('h', 0x7820), *_call(partner_at), ('h', 0x28FF), ('b', 0, 'end'),
        ('h', 0x7020), ('ldr', 0, 0x02024214), ('h', 0x6800, 0x3001),
        *_call(0x09D3806A), ('ldr', 1, 0x02024214), ('h', 0x6008, 0xBD10),
        ('label', 'end'), ('ldr', 0, 0x02024214), ('h', 0x6801, 0x3105, 0x6001, 0xBD10),
        ('label', 'restore'), ('ldr', 0, 0x0202420B), ('h', 0x7801, 0x2202, 0x4051, 0x7001),
        ('ldr', 3, 0x02024218), ('h', 0x681B, 0x33FF, 0x0189,
                                  0x7D18, 0x223F, 0x4010, 0x4308, 0x7518),
        ('ldr', 0, 0x02024214), ('h', 0x6801, 0x3101, 0x6001, 0x4770),
        ('label', 'call'), ('h', 0x4718),
    ])


def script(base):
    # Native success tail executes copied ability cleanup and entry effects.
    tail = bytes.fromhex('13b63dd70912400083330000833300018333000283330003412673d009')
    dispatch_size, first_size = 17, 8+8+4+len(tail)+8+5
    second = base+dispatch_size+first_size
    restore = second+8+len(tail)
    data = bytearray(struct.pack('<BBIHI', 0x2A, 0, 0x020241EA, MOVE, base+dispatch_size))
    data.extend(b'\x28'+struct.pack('<I', 0x09D059F6))
    data.extend(bytes.fromhex('00015e8a2d08000083330004')+struct.pack('<I', 0x082D9F1A))
    data.extend(bytes.fromhex('0203090a')+tail)
    data.extend(bytes.fromhex('83330005')+struct.pack('<I', second))
    data.extend(bytes.fromhex('284e8a2d08'))
    assert len(data) == second-base
    data.extend(bytes.fromhex('83330004')+struct.pack('<I', restore)+tail)
    assert len(data) == restore-base
    data.extend(bytes.fromhex('83330006284e8a2d08'))
    return bytes(data)


def parts(base, shield_helper):
    first, second = partner(), receiver(shield_helper)
    code = command(base, base+len(first))
    script_at = len(first)+len(second)+len(code)
    data = first+second+code+script(base+script_at)
    return data+encode_text(DESCRIPTION), (len(first)+len(second), script_at, len(data))


def hook(target):
    return bytes.fromhex('004b1847')+struct.pack('<I', GBA_BASE+target+1)


def _dependencies(rom):
    for start, end, digest in DEPENDENCIES:
        if hashlib.sha256(rom.source[start:end]).hexdigest() != digest:
            raise RomError('Doodle native source dependency differs')
        live = bytearray(rom.read(start, end-start))
        if start <= HOOK < end:
            live[:8] = BEFORE
            table_ref = 0x1D674C8
            if rom.pointer(table_ref) != rom.pointer(0x4E9F0):
                raise RomError('Doodle native move table reference differs')
            live[table_ref-start:table_ref+4-start] = rom.source[table_ref:table_ref+4]
        if hashlib.sha256(live).hexdigest() != digest:
            raise RomError('Doodle native live dependency differs')
    # This is the complete owning runtime, not an unchecked helper pointer.
    helper = ability_shield._runtime(rom)
    ability_shield._dependencies(rom)
    from . import native_ability_restrictions
    if not native_ability_restrictions.approved_native_dependency(rom):
        raise RomError('Doodle requires the complete native Gen 9 ability restrictions')
    return GBA_BASE+helper+1


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256 or rom.source[HOOK:HOOK+8] != BEFORE
            or rom.source[EFFECT:EFFECT+4] != EFFECT_BEFORE
            or rom.source[STATS+TEMPLATE*12:STATS+(TEMPLATE+1)*12] != TEMPLATE_ROW):
        raise RomError('Doodle requires the verified native Role Play dispatcher')
    for at, size in ((HOOK, 8), (EFFECT, 4)):
        if not rom._writable(at, at+size):
            rom.authorize(at, at+size, 'UE55 native Doodle copying')


def _installed(rom):
    helper = _dependencies(rom)
    _, offsets = parts(GBA_BASE, helper)
    base = struct.unpack_from('<I', rom.read(HOOK, 8), 4)[0]-GBA_BASE-1-offsets[0]
    payload, offsets = parts(GBA_BASE+base, helper)
    if ((base, base+len(payload)) not in rom.allocations
            or rom.read(base, len(payload)) != payload
            or rom.read(HOOK, 8) != hook(base+offsets[0])
            or rom.pointer(EFFECT) != base+offsets[1]
            or rom.pointer(rom.pointer(0x1C3EFC)+(MOVE-1)*4) != base+offsets[2]):
        raise RomError('Doodle registered runtime, script or description differs')
    return base


def recognize(rom, ident, row, animation):
    if ident != MOVE or row != ROW or animation != rom.source[ANIMATIONS+TEMPLATE*4:ANIMATIONS+(TEMPLATE+1)*4]:
        return False
    try:
        _installed(rom)
        return True
    except (RomError, ValueError, struct.error):
        return False


def valid_description(rom, ident, row, start, end):
    if not recognize(rom, ident, row, rom.read(ANIMATIONS+ident*4, 4)):
        return False
    base = _installed(rom)
    _, offsets = parts(GBA_BASE, _dependencies(rom))
    return start == base+offsets[2] and end == start+len(encode_text(DESCRIPTION))


def validate(project):
    try:
        rom, manager = project.rom, project.move_addition
        if rom.read(HOOK, 8) == BEFORE and rom.read(EFFECT, 4) == EFFECT_BEFORE:
            if (manager.active and manager.layout['count'] > MOVE
                    and rom.read(manager.offset('stats')+MOVE*12, 12) == ROW):
                raise RomError('Doodle row is active without its native runtime')
            return []
        if (not manager.active or manager.layout['count'] <= MOVE
                or not recognize(rom, MOVE, rom.read(manager.offset('stats')+MOVE*12, 12),
                                 rom.read(ANIMATIONS+MOVE*4, 4))):
            raise RomError('move, animation or full native runtime differs')
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': 'Doodle: '+str(error)}]


def install(project):
    rom, manager = project.rom, project.move_addition
    source = next(x for x in gen9.load_pack()['moves'] if x['key'] == 'doodle')
    at, desc = manager.offset('stats')+MOVE*12, manager.offset('descriptions')+(MOVE-1)*4
    baseline_desc = struct.unpack_from('<I', rom.source, DESCRIPTIONS)[0]-GBA_BASE
    authorize(rom)
    helper = _dependencies(rom)
    if (source['fields'] != {'power':0, 'accuracy':100, 'pp':10, 'priority':0}
            or source['type_name'] != 'NORMAL' or source['category_name'] != 'STATUS'
            or source['reference_effect'] != 'EFFECT_DOODLE' or source['target'] != 'TARGET_SELECTED'
            or project.adapter.get_record('moves', MOVE)['name'].strip() != '描绘'
            or rom.read(at, 12) != NUMERIC_ROW
            or rom.read(HOOK, 8) != BEFORE or rom.read(EFFECT, 4) != EFFECT_BEFORE
            or rom.pointer(desc) != baseline_desc
            or rom.read(ANIMATIONS+MOVE*4, 4) != rom.source[ANIMATIONS+4:ANIMATIONS+8]):
        raise RomError('Doodle requires its untouched numeric move and native dispatch')
    with rom.transaction('Reuse native Role Play for Doodle and its living partner'):
        payload, _ = parts(GBA_BASE, helper)
        base = _allocate_best(rom, len(payload), 0, len(rom.data))
        payload, offsets = parts(GBA_BASE+base, helper)
        rom.write(base, payload)
        rom.write(HOOK, hook(base+offsets[0]))
        rom.write_pointer(EFFECT, base+offsets[1])
        rom.write(at, ROW)
        rom.write(ANIMATIONS+MOVE*4, rom.source[ANIMATIONS+TEMPLATE*4:ANIMATIONS+(TEMPLATE+1)*4])
        rom.write_pointer(desc, base+offsets[2])
        errors = validate(project)
        if errors:
            raise RomError(errors[0]['message'])
    return {'move':MOVE, 'payload':base, 'bytes':len(payload), 'extra_ram':0,
            'limitations':['Role Play animation/messages', 'full natural battle and hardware not tested']}
