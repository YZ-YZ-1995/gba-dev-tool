"""Pinned item art in UE56's existing compressed icon table."""

import hashlib
import json
from pathlib import Path
import struct

from .adapters import encode_text
from .dragonize import _allocate_best
from .item_addition import (ICON_REFERENCES, ICON_TABLE, ITEM_STRIDE, NEW_ITEM_ID,
                            VERIFIED_TEMPLATE, item_layout)
from .native_item_icon_bounds import owner as _reader_owner
from .resources import ResourceError, lz77_decompress
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256


MANIFEST = Path(__file__).with_name('data') / 'item_icons.json'
MANIFEST_SHA256 = '047c6ebd76f559479a4638259fb4c6a98479052ca7effafd83e49906e76da366'
MEGA_MANIFEST = MANIFEST.with_name('stock_mega_item_icons.json')
MEGA_SHA256 = 'e153fe1514c1a30ac12fa848c24e3ad95f1239f260a1e6fe5883464b6a1de900'
MEGA_IDS = tuple(ident for ident in range(772, 800) if ident != 779)
NEXT86_MEGA_MANIFEST = MANIFEST.with_name('next86_mega_item_icons.json')
NEXT86_MEGA_SHA256 = 'f5dd2aa55920fb16c8a0048704858a6ff09a5fec128c9edd14b312c0eb49440e'
NEXT86_MEGA_IDS = (769, 770, 771, 245, 246)
MEGA_BANKS = ((MEGA_MANIFEST, MEGA_SHA256, MEGA_IDS),
              (NEXT86_MEGA_MANIFEST, NEXT86_MEGA_SHA256, NEXT86_MEGA_IDS))
READERS = ((0x1B0022, bytes.fromhex('044a8800d90040188018006802bc0847')),
           (0x1F00026, bytes.fromhex('c000284d2d182868')),
           (0x1F00034, bytes.fromhex('6868204912df')))
SHOP_ALIASES = dict(zip(range(754, 768), (533, 584, 556, 558, 202, 200, 198, 728,
                                       141, 142, 146, 715, 583, 538), strict=True))


def _manifest(path=MANIFEST, digest=MANIFEST_SHA256):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise RomError('Pinned item icon manifest differs')
    document = json.loads(raw)
    assets = {}
    for key, row in document['assets'].items():
        data = bytes.fromhex(row['data'])
        decoded = lz77_decompress(data, max_output_size=288)
        if (hashlib.sha256(data).hexdigest() != key or len(data) > 1024
                or len(decoded) != row['decoded_size']
                or hashlib.sha256(decoded).hexdigest() != row['decoded_sha256']):
            raise RomError('Pinned item icon stream differs')
        assets[key] = data
    return document, assets


def authorize(rom):
    """Recognize the original readers or the exact installed compact guards."""
    _reader_owner(rom)


def _reviewed(rom, document):
    from .item_numbering import FIRST, LAST, is_compact, legacy_id

    rows = {row['item']: row for row in document['items']}
    if not is_compact(rom):
        return rows
    return {ident: rows[old] for ident in range(FIRST, LAST + 1)
            if (old := legacy_id(rom, ident)) in rows}


def _owned(rom, at, data):
    return (at % 4 == 0 and (at, at + len(data)) in rom.allocations
            and rom.read(at, len(data)) == data)


def _register_owned_pair(rom, pair, keys, assets, installed, ident):
    for pointer, key in zip(struct.unpack('<II', pair), keys, strict=True):
        at = pointer - GBA_BASE
        if not _owned(rom, at, assets[key]):
            raise RomError(f'Item {ident} icon/palette is not its complete owned upstream pair')
        installed[key] = at


def _mega_manifest(path=MEGA_MANIFEST, digest=MEGA_SHA256, ids=MEGA_IDS):
    document, assets = _manifest(path, digest)
    rows = {row['item']: row for row in document['items']}
    if set(rows) != set(ids) or len(document['items']) != len(ids):
        raise RomError('Reviewed Mega Stone icon IDs differ')
    return rows, assets


def _shop_icon_pair(rom, items, ident, donor):
    if rom.read(items + ident * ITEM_STRIDE, 14) != rom.read(items + donor * ITEM_STRIDE, 14):
        raise RomError(f'Shop item {ident} and icon donor {donor} have different names')
    at = ICON_TABLE + donor * 8
    return rom.source[at:at + 8]


def validate_table(rom, table, count):
    """Only exact reviewed pairs may replace the new rows' template pair."""
    authorize(rom)
    item_table, live_count = item_layout(rom)
    if (count != live_count or not 1 <= count <= 388
            or [rom.pointer(at) for at in ICON_REFERENCES] != [table, table]
            or not any(a == table and table + (NEW_ITEM_ID + count) * 8 <= b
                       for a, b in rom.allocations)):
        raise RomError('Item icon table is outside the registered expanded layout')
    original = rom.source[ICON_TABLE:ICON_TABLE + NEW_ITEM_ID * 8]
    current = rom.read(table, len(original))
    installed = {}
    if current != original:
        expected = bytearray(original)
        for ident, donor in SHOP_ALIASES.items():
            at = ident * 8
            if current[at:at + 8] != original[at:at + 8]:
                expected[at:at + 8] = _shop_icon_pair(rom, item_table, ident, donor)
        for path, digest, ids in MEGA_BANKS:
            changed_mega = [ident for ident in ids
                            if current[ident * 8:ident * 8 + 8] != original[ident * 8:ident * 8 + 8]]
            if not changed_mega:
                continue
            rows, assets = _mega_manifest(path, digest, ids)
            for ident in changed_mega:
                row, at = rows[ident], ident * 8
                if rom.read(item_table + ident * ITEM_STRIDE, 14) != encode_text(row['name'], 14):
                    raise RomError(f'Mega Stone {ident} name differs from its icon identity')
                pair = current[at:at + 8]
                _register_owned_pair(rom, pair, row['assets'], assets, installed, ident)
                expected[at:at + 8] = pair
        from . import native_griseous_core
        start = native_griseous_core.ITEM * 8
        if current[start:start + 8] != original[start:start + 8]:
            pair = native_griseous_core.approved_icon_pair(rom)
            if pair is None:
                raise RomError('Original Griseous Core icon pair changed')
            expected[start:start + 8] = pair
        if current != expected:
            raise RomError('Original 800 item icon pairs changed')
    default = rom.source[ICON_TABLE + VERIFIED_TEMPLATE * 8:ICON_TABLE + (VERIFIED_TEMPLATE + 1) * 8]
    document, assets = _manifest()
    reviewed = _reviewed(rom, document)
    from .native_terastal_items import NAMES as TERA_NAMES, recognized as tera_recognized
    for ident in range(NEW_ITEM_ID, NEW_ITEM_ID + count):
        pair = rom.read(table + ident * 8, 8)
        if pair == default:
            continue
        row = reviewed.get(ident)
        name = row and row['name']
        if ident in TERA_NAMES and tera_recognized(rom, ident):
            name = TERA_NAMES[ident]
        if row is None or rom.read(item_table + ident * ITEM_STRIDE, 14) != encode_text(name, 14):
            raise RomError(f'Unreviewed item icon row {ident}')
        _register_owned_pair(rom, pair, row['assets'], assets, installed, ident)
    return installed


def validate(project):
    try:
        rom = project.rom
        _, count = item_layout(rom)
        if count:
            validate_table(rom, rom.pointer(ICON_REFERENCES[0]), count)
        else:
            authorize(rom)
        return []
    except (RomError, ResourceError, OSError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': f'item icons: {error}'}]


def approved_references(rom):
    """Return exact new native pointer slots only after every pair validates."""
    if rom.sha256 != VERIFIED_SHA256:
        return {}
    _, count = item_layout(rom)
    if not count:
        return {}
    table = rom.pointer(ICON_REFERENCES[0])
    validate_table(rom, table, count)
    document, _ = _manifest()
    default = rom.source[ICON_TABLE + VERIFIED_TEMPLATE * 8:ICON_TABLE + (VERIFIED_TEMPLATE + 1) * 8]
    references = {}
    for ident in (*SHOP_ALIASES, *MEGA_IDS, *NEXT86_MEGA_IDS):
        at = table + ident * 8
        source_at = ICON_TABLE + ident * 8
        if rom.read(at, 8) != rom.source[source_at:source_at + 8]:
            references.update((at + i * 4, value)
                              for i, value in enumerate(struct.unpack('<II', rom.read(at, 8))))
    for ident in _reviewed(rom, document):
        at = table + ident * 8
        if ident < NEW_ITEM_ID + count and rom.read(at, 8) != default:
            references.update((at + i * 4, value)
                              for i, value in enumerate(struct.unpack('<II', rom.read(at, 8))))
    return references


def install_shop_aliases(project):
    rom = project.rom
    items, count = item_layout(rom)
    table = rom.pointer(ICON_REFERENCES[0])
    validate_table(rom, table, count)
    pairs = {ident: _shop_icon_pair(rom, items, ident, donor) for ident, donor in SHOP_ALIASES.items()}
    with rom.transaction('Restore matching native icons to the competitive shop items'):
        for ident, pair in pairs.items():
            rom.write(table + ident * 8, pair)
        validate_table(rom, table, count)
    return {'items': list(pairs), 'allocated_bytes': 0}


def install_mega_icons(project):
    rom = project.rom
    item_table, count = item_layout(rom)
    table = rom.pointer(ICON_REFERENCES[0])
    existing = validate_table(rom, table, count)
    rows, assets = _mega_manifest()
    fallback = rom.source[ICON_TABLE:ICON_TABLE + 8]
    for ident in rows:
        at = table + ident * 8
        if rom.read(at, 8) != fallback:
            raise RomError(f'Mega Stone {ident} no longer uses the reviewed placeholder')
    return _install_pairs(project, item_table, table, count, existing, rows, assets, MEGA_IDS,
                          'Install reviewed Mega Stone artwork in the original item bank', MEGA_SHA256)


def install_next86_mega_icons(project):
    rom = project.rom
    item_table, count = item_layout(rom)
    table = rom.pointer(ICON_REFERENCES[0])
    existing = validate_table(rom, table, count)
    rows, assets = _mega_manifest(NEXT86_MEGA_MANIFEST, NEXT86_MEGA_SHA256, NEXT86_MEGA_IDS)
    return _install_pairs(project, item_table, table, count, existing, rows, assets, NEXT86_MEGA_IDS,
                          'Install original next86 Mega Stone artwork', NEXT86_MEGA_SHA256)


def install(project, item_ids=None):
    """Install all available pairs, or a selected reviewed subset, atomically."""
    rom = project.rom
    table = rom.pointer(ICON_REFERENCES[0])
    item_table, count = item_layout(rom)
    existing = validate_table(rom, table, count)
    document, assets = _manifest()
    reviewed = _reviewed(rom, document)
    selected = list(reviewed if item_ids is None else item_ids)
    if (not selected or any(type(ident) is not int or ident not in reviewed
                          or ident >= NEW_ITEM_ID + count for ident in selected)
            or len(set(selected)) != len(selected)):
        raise RomError('Item icons require unique reviewed active new item IDs')
    selected.sort()
    return _install_pairs(project, item_table, table, count, existing, reviewed, assets, selected,
                          'Install pinned upstream item icon pairs', MANIFEST_SHA256)


def _install_pairs(project, item_table, table, count, existing, reviewed, assets, selected, label, digest):
    rom = project.rom
    for ident in selected:
        if rom.read(item_table + ident * ITEM_STRIDE, 14) != encode_text(reviewed[ident]['name'], 14):
            raise RomError(f'Item {ident} name differs from the reviewed target map')
    added, changed = {}, []
    with rom.transaction(label):
        for ident in selected:
            pointers = []
            for key in reviewed[ident]['assets']:
                if key not in existing:
                    data = assets[key]
                    at = _allocate_best(rom, len(data), 0, len(rom.data))
                    rom.write(at, data)
                    existing[key] = added[key] = at
                pointers.append(GBA_BASE + existing[key])
            pair = struct.pack('<II', *pointers)
            at = table + ident * 8
            if rom.read(at, 8) != pair:
                rom.write(at, pair)
                changed.append(ident)
        validate_table(rom, table, count)
        errors = project.item_addition.validate()
        if errors:
            raise RomError(errors[0]['message'])
    return {'items': changed, 'allocations': added,
            'allocation_bytes': sum(len(assets[key]) for key in added),
            'manifest_sha256': digest}
