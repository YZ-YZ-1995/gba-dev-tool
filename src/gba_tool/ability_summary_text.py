"""Keep ability descriptions inside the original two-line summary window."""

from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
from struct import pack, unpack_from

from .ability_addition import DESCRIPTION_REFERENCES
from .adapters import encode_text
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256


MANIFEST = Path(__file__).with_name('data') / 'ability_summary_text.json'
MANIFEST_SHA256 = 'b85b4661c18a3a8ac68c9b27cded360467127762c5d1434f74ce040caf68e160'
CUD_CHEW = 366
PARADOX_TEXT = {
    356: '晴天或消耗驱劲能量\n最高项×1.3(速度×1.5)',
    357: '电气场地或消耗驱劲能量\n最高项×1.3(速度×1.5)',
}


@lru_cache(maxsize=1)
def _rows():
    raw = MANIFEST.read_bytes()
    if sha256(raw).hexdigest() != MANIFEST_SHA256:
        raise RomError('Reviewed ability summary text manifest differs')
    rows = json.loads(raw)['rows']
    for row in rows:
        row['before'] = bytes.fromhex(row['before'])
        row['after'] = bytes.fromhex(row['after'])
    return {row['start']: row for row in rows}


def paradox_text(row):
    payload = encode_text(PARADOX_TEXT[row['id']])
    length = len(row['before'])
    if len(payload) > length:
        raise RomError('Paradox ability description exceeds its owned allocation')
    return payload.ljust(length, b'\xff')


def matches_text(rom, start, expected):
    """Match an owner's original bytes or the exact reflow at the same address."""
    actual = rom.read(start, len(expected))
    if actual == expected:
        return True
    row = _rows().get(start) if rom.sha256 == VERIFIED_SHA256 else None
    return (row is not None and row['id'] != CUD_CHEW and row['before'] == expected
            and (row['after'] == actual or row['id'] in PARADOX_TEXT and paradox_text(row) == actual))


def _references(data, start):
    for mirror in (GBA_BASE, 0x0A000000, 0x0C000000):
        word = pack('<I', mirror + start)
        at = data.find(word)
        while at != -1:
            yield at
            at = data.find(word, at + 1)


def _description_table(project):
    rom = project.rom
    table = project.ability_addition.layout['descriptions']
    if (rom.sha256 != VERIFIED_SHA256 or project.ability_addition.layout['count'] != 388
            or any(rom.pointer(at) != table for at in DESCRIPTION_REFERENCES)
            or rom.read(0x61CCDC, 8) != bytes.fromhex('000b09120606e501')
            or rom.read(0x1C3054, 20) != bytes.fromhex('0849a400641821680022009201921123fff79efa')):
        raise RomError('Ability summary requires the original two-line native window')
    return table


def _check_rows(rom, table, rows, version):
    image = rom.data
    for row in rows:
        start, original, cell = row['start'], row[version], row['cell']
        if (cell != table + row['id'] * 4 or rom.pointer(cell) != start
                or (start, start + len(original)) not in rom.allocations
                or rom.read(start, len(original)) != original
                or sorted(_references(image, start)) != row['incoming']):
            raise RomError(f"Reviewed description placement differs for ability {row['id']}")


def install(project):
    from .dragonize import _allocate_best

    rom = project.rom
    rows = _rows().values()
    _check_rows(rom, _description_table(project), rows, 'before')
    with rom.transaction('Fit current ability descriptions in the native summary window'):
        extra_bytes = 0
        for row in rows:
            start = row['start']
            replacement = row['after']
            if row['id'] == CUD_CHEW:
                # Other abilities and item descriptions still use the old placeholder.
                extra_bytes = len(replacement)
                start = _allocate_best(rom, extra_bytes, 0, len(rom.data))
                rom.write_pointer(row['cell'], start)
            rom.write(start, replacement)

    return {'abilities': [row['id'] for row in rows], 'allocated_bytes': extra_bytes,
            'manifest_sha256': MANIFEST_SHA256, 'window_pixels': [144, 48], 'description_rows': 2}


def install_paradox_booster(project):
    from .native_paradox_abilities import approved_native_dependency

    rom = project.rom
    rows = [row for row in _rows().values() if row['id'] in PARADOX_TEXT]
    _check_rows(rom, _description_table(project), rows, 'after')
    if not approved_native_dependency(rom):
        raise RomError('Paradox ability descriptions require the installed Booster Energy mechanic')
    with rom.transaction('Explain Booster Energy in the two Paradox ability descriptions'):
        for row in rows:
            rom.write(row['start'], paradox_text(row))
        assert approved_native_dependency(rom)
    return {'abilities': list(PARADOX_TEXT), 'descriptions': PARADOX_TEXT, 'allocated_bytes': 0}


def verify(before, after):
    """Check all displayed text and all unedited description pointers."""
    from .adapters import decode_text

    rows = {row['id']: row for row in _rows().values()}
    table = unpack_from('<I', before, DESCRIPTION_REFERENCES[0])[0] - GBA_BASE
    assert all(before[at:at + 4] == after[at:at + 4] for at in DESCRIPTION_REFERENCES)
    for ident in range(388):
        cell = table + ident * 4
        old = unpack_from('<I', before, cell)[0] - GBA_BASE
        new = unpack_from('<I', after, cell)[0] - GBA_BASE
        if ident != CUD_CHEW:
            assert old == new, ident
        if ident not in rows:
            if 0 <= old < len(before):
                end = before.find(b'\xff', old, min(old + 4096, len(before)))
                if end != -1:
                    assert before[old:end + 1] == after[new:end + 1], ident
            continue
        row = rows[ident]
        assert old == row['start'] and before[old:old + len(row['before'])] == row['before']
        assert after[new:new + len(row['after'])] == row['after'], ident
        assert decode_text(after[new:new + len(row['after'])]) == row['text'].replace('|', '{换行}')
        assert len(row['max_widths']) == 2 and max(row['max_widths']) <= 144
        if ident == CUD_CHEW:
            assert old != new and after[old:old + len(row['before'])] == row['before']
    return {'status': 'pass', 'rom_sha256': sha256(after).hexdigest(), 'baseline_sha256': sha256(before).hexdigest(),
            'verified_descriptions': len(rows), 'unmodified_descriptions': 388 - len(rows),
            'maximum_width': max(max(row['max_widths']) for row in rows.values())}
