"""Reviewed, no-heap static icons decoded by the main thread into native tiles."""
from pathlib import Path
import hashlib
import struct

from .rom import GBA_BASE, RomError
from .resources import ResourceError, _decode_lz77
from .species_addition import SOURCE_SHA256, SOURCE_COUNT
from .table_compaction import _holes

MIRROR_BASE = 0x0C000000
HEADER_SIZE = 32
MAGIC = b'UE56CIC1'
REFERENCE_CODE = 0x43C460
CODE_SIZE = 840
UPDATE_OFFSET = 52
OFFSETS = {'update': 52, 'epilogue': 244, 'copy': 268, 'sheet': 304, 'dma_entry': 612, 'window': 616, 'blit': 696, 'slice': 812}
FIXUPS = (80, 416, 592, 596)
TEMPLATE = Path(__file__).with_name('data').joinpath('compressed_static_icons.bin').read_bytes()
if len(TEMPLATE) != CODE_SIZE or hashlib.sha256(TEMPLATE).hexdigest() != '2cfe711bccea4a315de035fe37edb6fa2b8224be9e6289e3b03c90153b3a0368':
    raise RomError('Compressed static icon machine-code template differs')
ORIGINAL = {0xD30DC: bytes.fromhex('f0b54f464646c0b4'),
            0xD326C: bytes.fromhex('0eb018bc9846a146'),
            0xE68: bytes.fromhex('f0b557464e464546e0b48446'),
            0x84F8: bytes.fromhex('70b5051ca8884009'),
            0xCC1C4: bytes.fromhex('1af25eff'),
            0x19A2AE: bytes.fromhex('69f679fb'),
            0xD0824: bytes.fromhex('33f706fe'),
            0xF69E8: bytes.fromhex('680280301b18002e')}


def _jump(target, register=0):
    return struct.pack('<HHI', 0x4800 | register << 8, 0x4700 | register << 3, GBA_BASE + target + 1)


def _bl(at, target):
    delta = target - (at + 4)
    if delta % 2 or not -(1 << 22) <= delta < (1 << 22):
        raise RomError('Compressed icon code is outside a native Thumb BL range')
    return struct.pack('<HH', 0xF000 | ((delta >> 12) & 0x7FF), 0xF800 | ((delta >> 1) & 0x7FF))


def code(code_at, static_at):
    data = bytearray(TEMPLATE)
    for offset in FIXUPS:
        value = struct.unpack_from('<I', data, offset)[0] + code_at - REFERENCE_CODE
        struct.pack_into('<I', data, offset, value)
    from .static_icons import ANIM
    struct.pack_into('<I', data, OFFSETS['slice'] + 20, GBA_BASE + static_at + len(ANIM) + 1)
    return bytes(data)


def patches(code_at):
    target = {name: code_at + offset for name, offset in OFFSETS.items()}
    return {0xD30DC: _jump(target['update'], 3), 0xD326C: _jump(target['epilogue'], 3),
            0xE68: struct.pack('<4HI', 0xB410, 0x4C01, 0x4720, 0x46C0, GBA_BASE + target['dma_entry'] + 1),
            0x84F8: _jump(target['sheet'], 3), 0xCC1C4: _bl(0xCC1C4, target['copy']),
            0x19A2AE: _bl(0x19A2AE, target['window']), 0xD0824: _bl(0xD0824, target['blit']),
            0xF69E8: _jump(target['slice'])}


def authorize(rom):
    if rom.sha256 != SOURCE_SHA256:
        raise RomError('Compressed icons require the exact reviewed source ROM')
    for start, expected in ORIGINAL.items():
        end = start + len(expected)
        if rom.source[start:end] != expected:
            raise RomError('Compressed icon source hook differs from reviewed bytes')
        cursor = start
        for a, b, _ in sorted(rom.regions):
            if b <= cursor or a >= end:
                continue
            if cursor < a:
                rom.authorize(cursor, a, 'UE56 compressed static icons')
            cursor = max(cursor, b)
        if cursor < end:
            rom.authorize(cursor, end, 'UE56 compressed static icons')


def runtime(rom):
    first = rom.read(0xD30DC, 8)
    if first == ORIGINAL[0xD30DC]:
        if any(rom.read(at, len(value)) != value for at, value in ORIGINAL.items() if at != 0xF69E8):
            raise RomError('Compressed icon hooks are only partly installed')
        return None
    load, branch, pointer = struct.unpack('<HHI', first)
    if (load, branch) != (0x4B00, 0x4718) or not pointer & 1:
        raise RomError('Compressed icon entry is not the reviewed Thumb jump')
    code_at = pointer - GBA_BASE - 1 - UPDATE_OFFSET
    header_at = code_at - HEADER_SIZE
    magic, version, static_at, size, a, b, c = struct.unpack('<8s6I', rom.read(header_at, HEADER_SIZE))
    if (magic, version, size, a, b, c) != (MAGIC, 1, CODE_SIZE, 0, 0, 0):
        raise RomError('Compressed icon runtime header differs')
    from .static_icons import ANIM, CODE, SHEET_LITERAL, SLICE
    if ((header_at, code_at + CODE_SIZE) not in rom.allocations
            or rom.read(code_at, CODE_SIZE) != code(code_at, static_at)
            or any(rom.read(at, len(value)) != value for at, value in patches(code_at).items())
            or (static_at, static_at + len(CODE)) not in rom.allocations
            or rom.read(static_at, len(CODE)) != CODE
            or rom.read(0xD3140, 8) != _jump(static_at)
            or rom.read(SHEET_LITERAL, 4) != struct.pack('<I', GBA_BASE + static_at + len(ANIM) + len(SLICE) + 1)):
        raise RomError('Compressed icon runtime or preserved static helper differs')
    return {'offset': header_at, 'code_offset': code_at, 'bytes': HEADER_SIZE + CODE_SIZE,
            'static_helper': static_at}


def static_slice_override(rom, static_at):
    installed = runtime(rom)
    return installed is not None and installed['static_helper'] == static_at


def asset(rom, species_id, pointer, pointer_at):
    if (type(species_id) is not int or species_id < 0 or pointer % 4
            or not MIRROR_BASE <= pointer < MIRROR_BASE + len(rom.data) or runtime(rom) is None):
        raise ResourceError('Unverified compressed static icon pointer')
    at = pointer - MIRROR_BASE
    owned = next(((a, b) for a, b in rom.allocations if a == at), None)
    if owned is None:
        raise ResourceError('Compressed static icon has no complete owned allocation')
    payload = rom.read(at, owned[1] - at)
    decoded, consumed = _decode_lz77(payload, 512)
    if len(decoded) != 512 or owned[1] != at + ((consumed + 3) & ~3) or payload[consumed:] != b'\0' * (len(payload) - consumed):
        raise ResourceError('Compressed static icon stream, padding or ownership differs')
    return {'kind': 'icon', 'offset': at, 'size': len(payload), 'decoded_size': 512,
            'compressed': True, 'pointer_offset': pointer_at, 'width': 32, 'height': 32,
            'palette_count': None, 'frame_width': 32, 'frame_height': 32, 'frame_count': 1,
            'data': payload, 'decoded': decoded, 'static_icon': True}


def icon_pointer(rom, pointer_at, pointer):
    """Resolve C/D pointers only from complete cells of the owned native icon table."""
    table = struct.unpack('<I', rom.read(0xD3048, 4))[0] - GBA_BASE
    owner = next(((a, b) for a, b in rom.allocations if a == table), None)
    if (owner is None or (owner[1] - table) % 4 or pointer_at % 4
            or not table <= pointer_at < owner[1]):
        raise RomError('Compressed mirror is only valid in an owned native icon-table cell')
    return asset(rom, (pointer_at - table) // 4, pointer, pointer_at)['offset']


def approved_references(rom, adapter, start, end):
    """Classify references/data only after exact code and complete stream validation."""
    installed = runtime(rom)
    if installed is None:
        return {}
    expected = {}
    def add_data(at, payload):
        for offset in range(len(payload) - 3):
            value = struct.unpack_from('<I', payload, offset)[0]
            if 8 <= value >> 24 <= 13 and start <= ((value - GBA_BASE) & 0x1FFFFFF) < end:
                expected[at + offset] = value
    add_data(installed['offset'], rom.read(installed['offset'], installed['bytes']))
    for at, payload in patches(installed['code_offset']).items():
        add_data(at, payload)
    table = struct.unpack('<I', rom.read(0xD3048, 4))[0] - GBA_BASE
    for species_id in range(adapter.species_count):
        cell = table + species_id * 4
        pointer = struct.unpack('<I', rom.read(cell, 4))[0]
        if pointer >> 25 != 6:
            continue
        current = asset(rom, species_id, pointer, cell)
        if start <= current['offset'] < end:
            expected[cell] = pointer
        add_data(current['offset'], current['data'])
    from .resource_manager import ICON_PALETTE_TABLE
    for index in (3, 5):
        cell = ICON_PALETTE_TABLE + index * 8
        pointer = struct.unpack('<I', rom.read(cell, 4))[0]
        at = pointer - GBA_BASE
        if (at, at + 32) in rom.allocations:
            if start <= at < end:
                expected[cell] = pointer
            add_data(at, rom.read(at, 32))
    return expected


def compress_frame(frame):
    if not isinstance(frame, bytes) or len(frame) != 512:
        raise ResourceError('Compressed static icons require one 512-byte frame')
    # SWI 0x12 has not committed the current VRAM halfword; distance-one tokens are unsafe.
    out, positions, cur = bytearray(b'\x10\x00\x02\x00'), {}, 0
    while cur < len(frame):
        flag = len(out)
        out.append(0)
        for bit in range(7, -1, -1):
            if cur == len(frame):
                break
            length, dist = 0, 0
            key = frame[cur:cur + 3]
            if len(key) == 3:
                for prev in reversed(positions.get(key, ())):
                    if cur - prev < 2:
                        continue
                    n = 3
                    while n < 18 and cur + n < len(frame) and frame[prev + n] == frame[cur + n]:
                        n += 1
                    if n > length:
                        length, dist = n, cur - prev
            if length >= 3:
                out[flag] |= 1 << bit
                out.extend(struct.pack('>H', ((length - 3) << 12) | (dist - 1)))
            else:
                length = 1
                out.append(frame[cur])
            for at in range(cur, cur + length):
                if at + 3 <= len(frame):
                    positions.setdefault(frame[at:at + 3], []).append(at)
            cur += length
    out.extend(b'\0' * (-len(out) % 4))
    if _decode_lz77(bytes(out), 512)[0] != frame:
        raise ResourceError('Compressed static icon round-trip differs')
    return bytes(out)


def install(project, species_map, *, at=None):
    from .gen9_assets import _load, _sources, SOURCE_ROOT, MANIFEST_PATH
    from .resource_manager import ICON_PALETTE_IDS
    from .static_icons import helper, ANIM
    rom, resources = project.rom, project.resources
    if (rom.sha256 != SOURCE_SHA256 or not isinstance(species_map, dict) or not species_map
            or len(set(species_map.values())) != len(species_map)
            or any(type(i) is not int or not SOURCE_COUNT <= i < resources._species_count() for i in species_map.values())):
        raise ResourceError('Compressed icon batch requires distinct allocated new species')
    old = runtime(rom)
    static_at = helper(rom)
    if static_at is None:
        raise ResourceError('Install the reviewed original static icon helper first')
    if old is None:
        for site, expected in ORIGINAL.items():
            wanted = _jump(static_at + len(ANIM)) if site == 0xF69E8 else expected
            if rom.read(site, len(wanted)) != wanted:
                raise ResourceError('Compressed icon caller differs before install')
    for i in range(resources._species_count()):
        value = struct.unpack('<I', rom.read(resources._pointer_at(i, 'icon'), 4))[0]
        if value >> 25 == 6:
            if old is None:
                raise ResourceError('Icon table already uses the reserved compressed mirror')
            asset(rom, i, value, resources._pointer_at(i, 'icon'))
    root, records, hashes = _sources(SOURCE_ROOT, MANIFEST_PATH)
    prepared, palettes = [], {}
    for symbol, species_id in species_map.items():
        art = _load(symbol, root, records, hashes)
        index, palette = art['icon_palette_index'], art['icon_palette']
        if index in palettes and palettes[index] != palette:
            raise ResourceError('Compressed icon batch requests conflicting palette colors')
        palettes[index] = palette
        if index in (3, 5):
            resources.plan_icon_palette(index, palette)
        elif resources._icon_palette_reference(species_id)['index'] == index:
            if resources._icon_palette(species_id) != palette:
                raise ResourceError('Protected native icon palette differs')
        else:
            from .resource_manager import ICON_PALETTE_TABLE
            if rom.read(rom.pointer(ICON_PALETTE_TABLE + index * 8), 32) != palette:
                raise ResourceError('Protected native icon palette differs')
        prepared.append((species_id, art, compress_frame(art['assets']['icon'][:512])))
    size = HEADER_SIZE + CODE_SIZE
    if old is not None:
        if at is not None and at != old['offset']:
            raise ResourceError('Installed compressed icon runtime cannot move during asset append')
        at = old['offset']
    elif at is None:
        pools = [(a, b) for a, b, _ in rom.free_ranges] + rom.recycled_ranges
        for a, b in _holes(pools, rom.allocations):
            candidate = (a + 3) & ~3
            if candidate + size > b:
                continue
            try:
                patches(candidate + HEADER_SIZE)
            except RomError:
                continue
            at = candidate
            break
    if at is None or at % 4:
        raise ResourceError('No approved nearby space fits compressed static icon runtime')
    code_at = at + HEADER_SIZE
    sites = patches(code_at)
    with rom.transaction('Install compressed static icon batch'):
        if old is None:
            rom.allocate(size, at=at)
            rom.write(at, struct.pack('<8s6I', MAGIC, 1, static_at, CODE_SIZE, 0, 0, 0) + code(code_at, static_at))
            for site, payload in sites.items():
                rom.write(site, payload)
        for index, palette in palettes.items():
            if index in (3, 5):
                resources.install_icon_palette(index, palette)
        result = []
        palette_ids = resources._layout_offset('icon_palette', ICON_PALETTE_IDS)
        for species_id, art, payload in prepared:
            offset = rom.allocate(len(payload), alignment=4)
            rom.write(offset, payload)
            pointer_at = resources._pointer_at(species_id, 'icon')
            rom.write(pointer_at, struct.pack('<I', MIRROR_BASE + offset))
            rom.write(palette_ids + species_id, bytes([art['icon_palette_index']]))
            current = asset(rom, species_id, MIRROR_BASE + offset, pointer_at)
            if current['decoded'] != art['assets']['icon'][:512]:
                raise ResourceError('Compressed icon installed pixels differ from pinned source')
            result.append({'species_id': species_id, 'source_symbol': art['source_symbol'],
                           'offset': offset, 'bytes': len(payload), 'palette_index': art['icon_palette_index']})
    return {'runtime': runtime(rom), 'icons': result, 'icons_count': len(result),
            'compressed_bytes': sum(row['bytes'] for row in result)}


def validate(project):
    try:
        installed = runtime(project.rom)
        if installed is not None:
            for species_id in range(project.resources._species_count()):
                at = project.resources._pointer_at(species_id, 'icon')
                pointer = struct.unpack('<I', project.rom.read(at, 4))[0]
                if pointer >> 25 == 6:
                    asset(project.rom, species_id, pointer, at)
    except (ResourceError, RomError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Compressed static icons: {error}'}]
    return []
