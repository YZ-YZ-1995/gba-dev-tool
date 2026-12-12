"""Expose the saved Bloodmoon form as a postgame Route 119 encounter."""

import struct
from types import SimpleNamespace

from . import native_dex_encounters, native_encounter_flags, native_paradox_encounters
from .adapters import encode_text
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .wind_abilities import _assemble, _call


SITE = SimpleNamespace(species=1061, level=70, flag=native_encounter_flags.BLOODMOON,
                       map_id=(0, 34), header=0x482870, field=0x482874, events=0xB0D800,
                       position=(4, 35), approach=(5, 35, 6))
PROMPT = '林边留下了赫月月月熊的爪印。{换行}要跟过去吗？'
ENEMY, RESULT = 0x02024744, 0x020375E0
DISPATCH = ((0x1DB67C, 0x1DBA08), (0x9934C, 0x9935C), (0x9B674, 0x9B6B8), (0xF93A0, 0xF9400))


def _prepare(stamp, tag):
    return _assemble([
        ('h', 0xB500), ('ldr', 0, ENEMY), *_call(stamp),
        ('ldr', 0, ENEMY + 0x2A), ('h', 0x8800), ('ldr', 1, tag), ('h', 0x4288),
        ('b', 1, 'reject'), ('h', 0x2001), ('b', 14, 'store'),
        ('label', 'reject'), ('h', 0x2000), ('label', 'store'),
        ('ldr', 1, RESULT), ('h', 0x8008, 0xBD00), ('label', 'call'), ('h', 0x4718),
    ])


def _core(rom):
    from . import native_bloodmoon_ursaluna as bloodmoon

    stamp = bloodmoon.routes(rom).get('stamp')
    if not stamp or not stamp & 1:
        raise RomError('Bloodmoon encounter needs its owned record writer')
    for start, end in DISPATCH:
        if rom.read(start, end - start) != rom.source[start:end]:
            raise RomError('Bloodmoon encounter native script dispatch differs')
    return stamp, bloodmoon.TAG


def authorize(rom):
    native_dex_encounters.authorize(rom, (SITE,))


def _verify(project):
    rom = project.rom
    stamp, tag = _core(rom)
    events = rom.pointer(SITE.field)
    original, backgrounds = native_dex_encounters._original_events(project, SITE, events)
    script = rom.pointer(events + 20 + len(backgrounds) + 8)
    prompt = rom.pointer(script + native_paradox_encounters.PROMPT_OPERAND)
    # The generated script has one callnative after SETWILDBATTLE.
    sample = native_paradox_encounters._program(script, prompt, SITE, prepare=GBA_BASE + 1)
    offset = sample.index(struct.pack('<BI', 0x23, GBA_BASE + 1)) + 1
    prepare = rom.pointer(script + offset) - 1
    program = native_paradox_encounters._program(script, prompt, SITE, prepare=GBA_BASE + prepare + 1)
    for at, payload in ((events, native_dex_encounters._events(events, original, backgrounds, SITE, script)),
                        (script, program), (prompt, encode_text(PROMPT)), (prepare, _prepare(stamp, tag))):
        native_paradox_encounters._owned(rom, at, payload)
    native_encounter_flags.assert_available(rom, (SITE.flag,), ((script, program),))


def validate(project):
    try:
        if project.rom.pointer(SITE.field) != SITE.events:
            _verify(project)
        return []
    except (RomError, ValueError, IndexError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Bloodmoon encounter: {error}'}]


def install(project):
    rom = project.rom
    stamp, tag = _core(rom)
    original, backgrounds = native_dex_encounters._original_events(project, SITE, SITE.events)
    native_encounter_flags.assert_available(rom, (SITE.flag,))
    message = encode_text(PROMPT)
    prepare = _prepare(stamp, tag)
    with rom.transaction('Add the postgame Bloodmoon encounter to Route 119'):
        prompt = _allocate_best(rom, len(message), 0, len(rom.data))
        native = _allocate_best(rom, len(prepare), 0, len(rom.data))
        size = len(native_paradox_encounters._program(0, prompt, SITE, prepare=GBA_BASE + native + 1))
        script = _allocate_best(rom, size, 0, len(rom.data))
        events = _allocate_best(rom, 20 + len(backgrounds) + native_paradox_encounters.BACKGROUND.size,
                                0, len(rom.data))
        rom.write(prompt, message)
        rom.write(native, prepare)
        rom.write(script, native_paradox_encounters._program(script, prompt, SITE, prepare=GBA_BASE + native + 1))
        rom.write(events, native_dex_encounters._events(events, original, backgrounds, SITE, script))
        rom.write_pointer(SITE.field, events)
        _verify(project)
    return {'map': SITE.map_id, 'position': SITE.position, 'level': SITE.level, 'flag': SITE.flag,
            'tag': tag, 'script': script, 'prompt': prompt}
