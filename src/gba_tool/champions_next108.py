"""Install the selected Champions M-D rules on the verified next107 image."""

from hashlib import sha256

from . import (
    champions_flash_fire, champions_md_battle_bond, champions_md_commander,
    champions_md_learnsets, champions_md_toxic_boost, champions_stalwart,
)
from .adapters import decode_text, encode_text
from .champions_remaining_move_values import DECEMBER_ROWS
from .native_trainer_integrity import refresh
from .rom import GBA_BASE, RomError, RomImage


PREVIOUS = 'c2725e1ba86c24483e900df6b89bbdfad9b681cd2500d86079dcb8af9fc28c8c'


def verify_december(rom):
    """Read the previously installed v1.3.0 move values and ability programs."""
    moves = rom.pointer(0x1CC)
    names = rom.pointer(0x148)
    fields = {'accuracy': 3, 'chance': 5}
    values = {}
    for ident, name, field, _, expected in DECEMBER_ROWS:
        actual = rom.read(moves + 12 * ident + fields[field], 1)[0]
        if decode_text(rom.read(names + 13 * ident, 13)).strip() != name or actual != expected:
            raise RomError(f'December Champions move value differs: {name} {field}')
        values.setdefault(str(ident), {})[field] = actual

    descriptions = rom.pointer(0x1C4)
    abilities = ((champions_flash_fire, '免疫火招式并提升火力。{换行}超级进化后保留火力。'),
                 (champions_stalwart, '无视吸引招式{换行}和目标的替身。'))
    for feature, wording in abilities:
        entry = rom.pointer(feature.HOOK + 4) - 1
        expected_hook = feature.hook(entry)
        if rom.read(feature.HOOK, len(expected_hook)) != expected_hook:
            raise RomError(f'December Champions ability hook differs: {feature.ABILITY}')
        if feature is champions_flash_fire:
            pointer = entry + len(feature._entry(0))
            mega = rom.pointer(pointer)
            program = feature._entry(GBA_BASE + mega)
            mega_check = feature._mega()
            if rom.read(mega, len(mega_check)) != mega_check:
                raise RomError('December Champions Flash Fire Mega check differs')
        else:
            program = feature._entry()
        text = encode_text(wording)
        if (rom.read(entry, len(program)) != program
                or rom.read(rom.pointer(descriptions + 4 * feature.ABILITY), len(text)) != text):
            raise RomError(f'December Champions ability program differs: {feature.ABILITY}')
    return {'move_values': values, 'ability_programs': ['flash_fire', 'stalwart']}


def install(project):
    rom = project.rom
    if sha256(rom.data).hexdigest() != PREVIOUS:
        raise RomError('Champions M-D requires the exact next107 standard ROM')
    result = {'december_balance': verify_december(rom),
              'toxic_boost': champions_md_toxic_boost.install(project),
              'commander': champions_md_commander.install(project),
              'battle_bond': champions_md_battle_bond.install(project),
              'reminder': champions_md_learnsets.install_md(project)}
    result['trainer_integrity'] = refresh(project)
    return result


def verify(image):
    return {'december_balance': verify_december(RomImage(image)),
            'toxic_boost': champions_md_toxic_boost.verify(image),
            'commander': champions_md_commander.verify(image),
            'battle_bond': champions_md_battle_bond.verify(image)}
