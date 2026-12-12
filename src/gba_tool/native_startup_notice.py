"""Track the old notice storage and restore the original pixels on boot."""

from functools import lru_cache
from hashlib import sha256
from struct import Struct, pack, unpack_from

from . import startup_notice_pixels, startup_notice_runtime as runtime
from .compressed_map_rows import _references
from .dragonize import _allocate_best
from .resources import _decode_lz77, lz77_compress
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .table_compaction import _holes


BASELINE_SHA256 = '5ccc6a1f4cb3d256b489f2ace211b184f6b81d8479a48998e74a5ac30aff0287'
DRAW_CALL = 0x16CD68
ORIGINAL_CALL = bytes.fromhex('fff782ff')
DISABLED_CALL = bytes.fromhex('c046c046')
RESTORE_SITE = 0x16CD60
ORIGINAL_SETUP = bytes.fromhex('5821090200200022')
RESTORED_MAGIC = b'NOTICE99'
RESTORED_DIRECTORY = Struct('<3I')
NATIVE_SETUP = ((0x16CCF4, RESTORE_SITE), (0x16CD6C, 0x16CDD0), (0x9A4, 0xB74),
                (0x2E7084, 0x2E7098), (0xDC3D54, 0xDC3D74))
LINK_MASK = 0x1FFFFFF
NOTICE_OWNERS = (
    ('notice renderer', 0x16CC70, 0x16CCB8,
     '92cf9462f57609251243d9c8f7c9c9191a6ab04c14c5b03f4a5c59fef6de7cd6'),
    ('notice tiles', 0xE24668, 0xE26522,
     '484d27bedf613f3da61e9c8ac3f491d6b33a535032c2a746a07681f423247d3d'),
    ('notice tilemap', 0xFA5920, 0xFA5ECE,
     '926a99b016c7209a924dcf2cef7ee54c93fdf5d92b55c9c31fe77710264125e0'),
)
ADJACENT_PADDING = ('padding between secondary tileset and notice tiles', 0xE23EE8, 0xE24668,
                    'a97445652c91c7b12838cdbe8545cdd1891a8eda7af5f1e8247c7592ae158401')
OWNERS = NOTICE_OWNERS + (ADJACENT_PADDING,)

# The previous stream is the role-1 compressed tileset at descriptor 0x3DF92C.
TILESET_START = 0xE22018
TILESET_SHA256 = '508a069f2861e32ca90c7f5d5be0fad00d4e311bad59b1c2f8fdaf2f35daa418'
TILESET_DECODED_SHA256 = '11b44726acb2215b2c3afea4f438441c4187b27edb621a6aff85a52827cc2e1a'

# Every literal-like byte sequence into the padding is embedded in existing
# compressed payloads, audio sample data, or overlapping CPU instructions.
SOURCE_PADDING_MATCHES = {
    0x2DF2D1: 0x08E24280, 0x889DDD: 0x0CE24125, 0x9AF188: 0x08E24280,
    0xDA67E3: 0x0AE2410B, 0x122ECD5: 0x08E2402A, 0x12319C1: 0x0AE24000,
    0x1F04481: 0x08E23FDC,
}
STAGE_PADDING_MATCHES = {**SOURCE_PADDING_MATCHES, 0x364CB5: 0x0CE24444}
OPCODE_CONTEXTS = {
    0x2DF2D1: (0x2DF2C8, '0890a0e1082082e0048042e2089049e0032012e2', 'overlapping ARM instructions'),
    0x9AF188: (0x9AF184, '82e000048042e208e04ee000', 'overlapping embedded ARM opcode bytes'),
    0x1F04481: (0x1F0447C, '059a9a4200dc3fe2089b002b00d1', 'overlapping Thumb instructions'),
}
LZ_CONTEXTS = {
    0xDA67E3: (0xDA6440, 0xDA68AA, 0x62AAFC),
    0x122ECD5: (0x122E988, 0x122EE25, 0x1D86A64),
    0x12319C1: (0x123174C, 0x1231C43, 0x1D86A8C),
    0x364CB5: (0x364BC4, 0x364CDB, 0x38CCF4),
}
SOURCE_LZ_ROOTS = {0x122ECD5: 0xF210C8, 0x12319C1: 0xF210F0}


def padding_proof(data, *, staging):
    _, start, end, digest = ADJACENT_PADDING
    preceding = data[TILESET_START:start]
    descriptor = bytes.fromhex('010100001820e2084088350854493b0844533b0800000000')
    if (data[0x3DF92C:0x3DF92C + len(descriptor)] != descriptor
            or sha256(preceding).hexdigest() != TILESET_SHA256
            or sha256(data[start:end]).hexdigest() != digest):
        raise RomError('Startup notice adjacent tileset or padding differs')
    decoded, consumed = _decode_lz77(preceding, 0x3D00)
    if consumed != len(preceding) or sha256(decoded).hexdigest() != TILESET_DECODED_SHA256:
        raise RomError('Startup notice preceding tileset stream boundary differs')
    matches = dict(_references(data, [{'start': start, 'end': end}]))
    wanted = STAGE_PADDING_MATCHES if staging else SOURCE_PADDING_MATCHES
    if matches != wanted:
        raise RomError('Startup notice adjacent padding references differ')

    origins = []
    for site, pointer in sorted(matches.items()):
        origin = {'site': site, 'literal_like_word': pointer}
        if site in OPCODE_CONTEXTS:
            at, witness, kind = OPCODE_CONTEXTS[site]
            raw = bytes.fromhex(witness)
            if data[at:at + len(raw)] != raw:
                raise RomError(f'Startup padding verified opcode context differs at {site:#x}')
            origin.update(kind=kind, start=at, end=at + len(raw))
        elif site in LZ_CONTEXTS:
            at, stop, root = LZ_CONTEXTS[site]
            if not staging:
                root = SOURCE_LZ_ROOTS.get(site, root)
            _, length = _decode_lz77(data[at:stop], 0x1000, allow_overrun=True)
            if (at + length != stop or not at <= site <= stop - 4
                    or unpack_from('<I', data, root)[0] != GBA_BASE + at):
                raise RomError(f'Startup padding original compressed context differs at {site:#x}')
            origin.update(kind='rooted compressed graphics payload', start=at, end=stop, root=root)
        else:
            at, root = 0x889304, 0xF49420
            header = bytes.fromhex('010000000040a40000000000081b0000')
            stop = at + len(header) + unpack_from('<I', header, 12)[0]
            if (data[at:at + len(header)] != header or not at + len(header) <= site <= stop - 4
                    or unpack_from('<I', data, root)[0] != GBA_BASE + at):
                raise RomError(f'Startup padding original audio sample context differs at {site:#x}')
            origin.update(kind='rooted stock audio sample', start=at, end=stop, root=root)
        origins.append(origin)
    return {'start': start, 'end': end, 'bytes': end - start, 'prior_tileset_descriptor': 0x3DF92C,
            'prior_tileset_start': TILESET_START, 'prior_tileset_encoded_bytes': consumed,
            'prior_tileset_decoded_bytes': len(decoded), 'literal_like_words': origins}


def authorize_owned(rom, authorize):
    """Register only the proven source owners so their journal can replay."""
    if (rom.sha256 != VERIFIED_SHA256
            or rom.source[DRAW_CALL:DRAW_CALL + len(ORIGINAL_CALL)] != ORIGINAL_CALL
            or rom.source[RESTORE_SITE:RESTORE_SITE+len(ORIGINAL_SETUP)] != ORIGINAL_SETUP):
        raise RomError('Startup notice source or call differs')
    for name, start, end, digest in OWNERS:
        if sha256(rom.source[start:end]).hexdigest() != digest:
            raise RomError(f'Startup {name} owner differs')
    padding_proof(rom.source, staging=False)
    authorize(RESTORE_SITE, RESTORE_SITE + len(ORIGINAL_SETUP))
    authorize(DRAW_CALL, DRAW_CALL + len(ORIGINAL_CALL))
    for _, start, end, _ in OWNERS:
        authorize(start, end)


def apply(project):
    """Remove rendering while leaving the native JoyBus boot sequence intact."""
    rom = project.rom
    if sha256(rom.data).hexdigest() != BASELINE_SHA256:
        raise RomError('Startup notice removal requires the exact next78 space stage')
    padding = padding_proof(rom.data, staging=True)
    authorize_owned(rom, project.space_recovery._authorize)
    with rom.transaction('Remove opening notice and retire its private resources'):
        # This is the renderer's only caller. The following native setup
        # keeps the serial handler, timers and handoff to the original intro.
        rom.write(DRAW_CALL, DISABLED_CALL, 'Disable the opening notice renderer')
        for _, start, end, _ in OWNERS:
            rom.recycle(start, end)
    return {
        'draw_call_offset': DRAW_CALL,
        'owners': [{'name': name, 'start': start, 'end': end}
                   for name, start, end, _ in OWNERS],
        'notice_bytes': sum(end - start for _, start, end, _ in NOTICE_OWNERS),
        'adjacent_padding_bytes': padding['bytes'],
        'bytes': sum(end - start for _, start, end, _ in OWNERS),
    }


def validate(rom):
    """Recognize the original, retired, and relocated notice states."""
    call = rom.read(DRAW_CALL, len(ORIGINAL_CALL))
    setup = rom.read(RESTORE_SITE, len(ORIGINAL_SETUP))
    spans = rom.recycled_ranges
    if call == ORIGINAL_CALL and setup == ORIGINAL_SETUP and not any(
            a < end and start < b for _, start, end, _ in OWNERS for a, b in spans):
        return []
    if is_retired(rom):
        if setup == ORIGINAL_SETUP:
            return []
        try:
            _restored_owner(rom)
        except (RomError, ValueError) as error:
            return [{'severity': 'error', 'message': f'Startup notice: {error}'}]
        return []
    return [{'severity': 'error', 'message': 'Startup notice removal and retired spans differ'}]


def is_retired(rom):
    """The original notice bank is still retired when a new renderer is installed."""
    return (rom.read(DRAW_CALL, len(DISABLED_CALL)) == DISABLED_CALL
            and all(any(a <= start and end <= b for a, b in rom.recycled_ranges)
                    for _, start, end, _ in OWNERS))


def _restore_hook(start):
    return pack('<HHI', 0x4B00, 0x4718, GBA_BASE + start + 1)


@lru_cache(maxsize=1)
def _packed_notice(old_tiles, old_map):
    tiles, consumed = _decode_lz77(old_tiles, 19200, allow_overrun=True)
    if consumed != len(old_tiles):
        raise RomError('Original notice tile stream boundary differs')
    tilemap, consumed = _decode_lz77(old_map, 1920, allow_overrun=True)
    expected = b''.join(pack('<32H', *range(row*30, row*30+30), 0, 0) for row in range(20))
    if consumed != len(old_map) or tilemap != expected + bytes(640):
        raise RomError('Original notice map cannot be rebuilt with sequential tiles')
    recipe = startup_notice_pixels.encode(tiles)
    if len(recipe) & 3 or startup_notice_pixels.decode(recipe) != tiles:
        raise RomError('Packed notice does not reproduce the original tiles')
    return lz77_compress(recipe), len(recipe)


def _restore_data(rom):
    if (rom.sha256 != VERIFIED_SHA256 or not is_retired(rom)
            or any(rom.read(start, end-start) != rom.source[start:end] for start, end in NATIVE_SETUP)):
        raise RomError('Restore requires the verified boot callback and recycled original banks')
    return _packed_notice(*(rom.source[start:end] for _, start, end, _ in NOTICE_OWNERS[1:]))


def _renderer(first, packed_size, recipe_size, paint, tiles):
    return (runtime.load(first, packed_size, recipe_size, paint, tiles) + RESTORED_MAGIC
            + RESTORED_DIRECTORY.pack(first, paint, tiles))


def _restored_owner(rom, *, with_spans=False):
    packed, recipe_size = _restore_data(rom)
    entry = rom.pointer(RESTORE_SITE+4) - 1
    size = len(runtime.load(0, 0, 0, 0, 0))
    directory = entry + size + len(RESTORED_MAGIC)
    allocations = dict(rom.allocations)
    if (entry & 3 or allocations.get(entry) != directory+RESTORED_DIRECTORY.size
            or rom.read(RESTORE_SITE, 8) != _restore_hook(entry)
            or rom.read(entry+size, len(RESTORED_MAGIC)) != RESTORED_MAGIC):
        raise RomError('Restored notice boot renderer allocation differs')
    first, paint, tiles = RESTORED_DIRECTORY.unpack(rom.read(directory, RESTORED_DIRECTORY.size))
    if rom.read(entry, allocations[entry]-entry) != _renderer(first, len(packed), recipe_size, paint, tiles):
        raise RomError('Restored notice boot renderer differs')
    for pointer, payload in ((paint, runtime.paint()), (tiles, runtime.tiles())):
        start = pointer - GBA_BASE
        if start & 3 or allocations.get(start) != start+len(payload) or rom.read(start, len(payload)) != payload:
            raise RomError('Restored notice pixel runtime differs')
    remaining, link, spans = packed, first, []
    while link:
        start, length = link & LINK_MASK, (link >> 25)*4
        if (start & 3 or not 0 < length <= len(remaining)
                or allocations.get(start) != start+4+length
                or rom.read(start+4, length) != remaining[:length]):
            raise RomError('Restored notice compressed fragment differs')
        link = unpack_from('<I', rom.read(start, 4))[0]
        remaining = remaining[length:]
        spans.append((start, start+4+length))
    if remaining:
        raise RomError('Restored notice compressed stream is incomplete')
    result = {'entry': entry, 'fragments': len(spans), 'packed_bytes': len(packed), 'recipe_bytes': recipe_size}
    return (result, spans) if with_spans else result


def _fragment_slots(holes):
    return sorted(((min(508, (end-((start+3) & ~3)-4) & ~3), (start+3) & ~3)
                   for start, end in holes), reverse=True)


def _place_fragments(rom, packed, slots):
    fragments, remaining = [], packed
    for capacity, start in slots:
        if not remaining or capacity < 4:
            break
        length = min(capacity, len(remaining))
        rom.allocate(length+4, 4, at=start)
        fragments.append((start, remaining[:length]))
        remaining = remaining[length:]
    if remaining:
        raise RomError('Approved gaps cannot hold the complete original notice')
    link = 0
    for start, chunk in reversed(fragments):
        rom.write(start, pack('<I', link) + chunk)
        link = start | ((len(chunk)//4) << 25)
    return link


def restore(project):
    rom = project.rom
    packed, recipe_size = _restore_data(rom)
    if rom.read(RESTORE_SITE, len(ORIGINAL_SETUP)) != ORIGINAL_SETUP:
        raise RomError('Original startup page is already restored or has an unknown hook')
    with rom.transaction('Restore the original 5.5 startup notice'):
        paint, tiles = runtime.paint(), runtime.tiles()
        paint_at = _allocate_best(rom, len(paint), 0, len(rom.data))
        tiles_at = _allocate_best(rom, len(tiles), 0, len(rom.data))
        at = _allocate_best(rom, len(_renderer(0, 0, 0, 0, 0)), 0, len(rom.data))
        pools = [(start, end) for start, end, _ in rom.free_ranges] + rom.recycled_ranges
        first = _place_fragments(rom, packed, _fragment_slots(_holes(sorted(pools), rom.allocations)))
        rom.write(paint_at, paint)
        rom.write(tiles_at, tiles)
        rom.write(at, _renderer(first, len(packed), recipe_size, GBA_BASE+paint_at, GBA_BASE+tiles_at))
        rom.write(RESTORE_SITE, _restore_hook(at))
        result = _restored_owner(rom)
    return {**result, 'draw_hook': RESTORE_SITE, 'source_graphics': 'original 5.5',
            'allocated_bytes': len(packed) + 4*result['fragments'] + len(paint) + len(tiles)
                               + len(_renderer(0, 0, 0, 0, 0))}


def repack_fragments(project):
    """Free the largest hole while retaining the verified notice byte stream."""
    rom = project.rom
    previous, spans = _restored_owner(rom, with_spans=True)
    packed, recipe_size = _restore_data(rom)
    entry = previous['entry']
    at = dict(rom.allocations)[entry] - RESTORED_DIRECTORY.size
    _, paint, tiles = RESTORED_DIRECTORY.unpack(rom.read(at, RESTORED_DIRECTORY.size))
    pools = [(start, end) for start, end, _ in rom.free_ranges] + rom.recycled_ranges
    occupied = set(rom.allocations) - set(spans)
    holes = _holes(sorted(pools), occupied)
    reserved = max(holes, key=lambda span: span[1]-((span[0]+3) & ~3))
    slots = _fragment_slots(span for span in holes if span != reserved)
    if sum(capacity for capacity, _ in slots if capacity > 0) < len(packed):
        raise RomError('The original notice cannot fit around the largest approved gap')

    with rom.transaction('Repack the startup notice fragments'):
        for start, end in spans:
            rom.release(start, end)
        first = _place_fragments(rom, packed, slots)
        rom.write(entry, _renderer(first, len(packed), recipe_size, paint, tiles))
        result = _restored_owner(rom)
    start, end = reserved
    start = (start+3) & ~3
    return {**result, 'previous_fragments': previous['fragments'],
            'workspace_start': start, 'workspace_end': end, 'workspace_bytes': end-start}
