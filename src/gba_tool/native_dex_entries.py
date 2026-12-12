"""Independent Gen 9 category and dimension rows in the packed dex table."""
import hashlib
import json
import struct
from functools import lru_cache
from pathlib import Path

from . import dex_alias_guard as guard, native_dex_packed as packed
from .adapters import encode_text
from .dragonize import _allocate_best
from .rom import RomError

FIRST, LAST = 906, 1025
DATA_SHA256 = 'a1d765eb4d669ca120f83b69e754d05b9f38176989587b5cb1b48ea6b03c15b9'
TEXT = Path(__file__).with_name('data') / 'gen9_dex_text_zh.txt'
TEXT_SHA256 = '0b920f62338526d9efad9810936757d8a59d0cfa23074b5a8d958a7b060b2b88'
DESCRIPTION = 16


@lru_cache(maxsize=1)
def entries():
    encoded = Path(__file__).with_suffix('.json').read_bytes()
    if hashlib.sha256(encoded).hexdigest() != DATA_SHA256:
        raise RomError('Independent Pokédex reference rows changed')
    rows = json.loads(encoded)['rows']
    if [row['number'] for row in rows] != list(range(FIRST, LAST + 1)):
        raise RomError('Independent Pokédex source rows are incomplete')
    return rows


@lru_cache(maxsize=1)
def descriptions():
    raw = TEXT.read_bytes()
    if hashlib.sha256(raw).hexdigest() != TEXT_SHA256:
        raise RomError('Reviewed Pokédex text differs')
    result = {}
    for expected, line in enumerate(raw.decode('utf-8').splitlines(), FIRST):
        number, *lines = line.split('|')
        if number != str(expected) or not 2 <= len(lines) <= 3 or not all(1 <= len(text) <= 17 for text in lines):
            raise RomError('Reviewed Pokédex text has an invalid number or line length')
        result[expected] = encode_text('\n'.join(lines))
    if len(result) != LAST - FIRST + 1 or len(set(result.values())) != len(result):
        raise RomError('Reviewed Pokédex descriptions are incomplete or repeated')
    return result


def row(rom, entry):
    # shortcut: retain native unknown scale fields until each sprite scale is verified.
    raw = bytearray(rom.source[guard.DEX_TABLE:guard.DEX_TABLE + 20]
                    + rom.source[guard.DEX_TABLE + 32 + 22:guard.DEX_TABLE + 32 + 30])
    raw[:12] = encode_text(entry['category'], 12).ljust(12, b'\0')
    struct.pack_into('<HH', raw, 12, entry['height'], entry['weight'])
    return bytes(raw)


def recognize(rom):
    if not packed.recognize(rom):
        return False
    table = guard._mapping(rom)
    return rom.read(table + 1199 * 2, 240) == struct.pack('<120H', *range(FIRST, LAST + 1))


def validate(project):
    rom = project.rom
    if not recognize(rom):
        return []
    try:
        has_descriptions = rom.read(guard.DEX_TABLE + FIRST * 28 + DESCRIPTION, 4) != row(rom, entries()[0])[16:20]
        text = descriptions() if has_descriptions else {}
        for entry in entries():
            number = entry['number']
            at = guard.DEX_TABLE + number * 28
            expected = row(rom, entry)
            current = rom.read(at, 28)
            if has_descriptions:
                owner = rom.pointer(at + DESCRIPTION)
                payload = text[number]
                if ((owner, owner + len(payload)) not in rom.allocations
                        or rom.read(owner, len(payload)) != payload):
                    raise RomError(f'Independent Pokédex description {number} differs')
                current = current[:16] + expected[16:20] + current[20:]
            if current != expected:
                raise RomError(f'Independent Pokédex row {number} differs')
        from . import native_dex_legacy_flags
        return native_dex_legacy_flags.validate(project)
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Independent Pokédex entries: {error}'}]


def install(project):
    rom = project.rom
    if not packed.recognize(rom) or packed.validate(project):
        raise RomError('The complete native packed Pokédex is required')
    if recognize(rom):
        raise RomError('Independent Pokédex entries are already installed')
    table = guard._mapping(rom)
    if any(n >= FIRST for n in struct.unpack('<1199H', rom.read(table, 2398))):
        raise RomError('An old species already uses the expanded national range')
    with rom.transaction('Use independent native Gen 9 Pokédex rows'):
        for entry in entries():
            rom.write(guard.DEX_TABLE + entry['number'] * 28, row(rom, entry))
        rom.write(table + 1199 * 2, struct.pack('<120H', *range(FIRST, LAST + 1)))
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    project.adapter._sync_layout()
    return {'independent_rows': 120, 'first': FIRST, 'last': LAST,
            'seen_caught_flags_enabled': False, 'independent_flavor_text': False}


def install_descriptions(project):
    rom = project.rom
    if not recognize(rom) or any(rom.read(guard.DEX_TABLE + entry['number'] * 28, 28) != row(rom, entry)
                                for entry in entries()):
        raise RomError('Independent Pokédex descriptions require the reviewed description placeholders')
    text = descriptions()
    with rom.transaction('Install original descriptions for all 120 Gen 9 Pokédex entries'):
        for number, payload in sorted(text.items(), key=lambda pair: -len(pair[1])):
            owner = _allocate_best(rom, len(payload), 0, len(rom.source))
            rom.write(owner, payload)
            rom.write_pointer(guard.DEX_TABLE + number * 28 + DESCRIPTION, owner)
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'descriptions': len(text), 'first': FIRST, 'last': LAST, 'bytes': sum(map(len, text.values()))}
