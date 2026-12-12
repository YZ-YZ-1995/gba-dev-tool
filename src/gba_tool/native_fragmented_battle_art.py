"""Store small LZ10 tile streams in already approved gaps between ROM assets."""

import struct

from . import native_ogerpon_mask_art as art
from .dragonize import _allocate_best
from .icon_space_compaction import _references
from .resources import _decode_lz77
from .rom import GBA_BASE, RomError
from .wind_abilities import _assemble, _call


NODE = struct.Struct('<I8s')
MAX_NODES = 19
BUFFER = MAX_NODES * 8


def _loader(grouped=False):
    # Each node copies two 32-bit words. The native LZ10 call receives the
    # assembled stream in aligned stack space and the original destination.
    continuation = [('h', 0x2800), ('b', 1, 'nonzero'), ('h', 0x4770),
                    ('label', 'nonzero')] if grouped else []
    return _assemble([
        *continuation,
        ('h', 0x07C2), ('b', 5, 'stock'),
        ('h', 0xB570, 0xB080 | (BUFFER // 4), 0x1E44, 0x000D, 0x466E),
        ('label', 'node'), ('h', 0xCC07, 0xC606, 0x0004, 0x2C00), ('b', 1, 'node'),
        ('h', 0x4668, 0x0029), *_call(art.LZ_WORK_RAM),
        ('h', 0xB000 | (BUFFER // 4), 0xBD70),
        ('label', 'stock'), ('ldr', 3, art.LZ_WORK_RAM), ('h', 0x4718),
        ('label', 'call'), ('h', 0x4718),
    ])


def approved_loader(rom, current=None, *, require_grouped=False):
    stock = art._decompress()
    if current is None:
        seed = rom.pointer(art.SEED + 4) - 1
        marker = seed + len(art._seed(0))
        if rom.read(marker, len(art.MAGIC)) != art.MAGIC:
            raise RomError('Battle art runtime directory differs')
        directory = marker + len(art.MAGIC)
        _, _, _, decoder, _ = art.DIRECTORY.unpack(rom.read(directory, art.DIRECTORY.size))
        at = decoder - GBA_BASE
        if at & 3 or (at, at + len(stock)) not in rom.allocations:
            raise RomError('Battle art decoder lacks an aligned allocation')
        current = rom.read(at, len(stock))
    offset = stock.index(struct.pack('<I', art.LZ_WORK_RAM))
    pointer = struct.unpack_from('<I', current, offset)[0]
    start = pointer - GBA_BASE - 1
    if not start & 3 and current == art._decompress(pointer):
        variants = (True,) if require_grouped else (False, True)
        for grouped in variants:
            hook = _loader(grouped)
            if (start, start + len(hook)) in rom.allocations and rom.read(start, len(hook)) == hook:
                return pointer
    raise RomError('Battle art requires its exact native LZ10 loader')


def read_stream(rom, allocations, pointer):
    approved_loader(rom)
    chunks = []
    pointer &= ~1
    while pointer:
        at = pointer - GBA_BASE
        if at & 3 or allocations.get(at) != at + NODE.size or len(chunks) == MAX_NODES:
            raise RomError('Battle art fragment chain leaves its exact allocation')
        pointer, chunk = NODE.unpack(rom.read(at, NODE.size))
        chunks.append(chunk)
    packed = b''.join(chunks)
    decoded, size = _decode_lz77(packed, art.CHUNK_SIZE)
    if len(decoded) != art.CHUNK_SIZE or len(packed) - size >= 8 or any(packed[size:]):
        raise RomError('Battle art fragment chain contains trailing bytes')
    return packed[:size]


def write_stream(rom, stream, locations):
    if len(stream) > BUFFER or len(locations) != (len(stream) + 7) // 8:
        raise RomError('Battle art fragment count differs from its LZ stream')
    for i, location in enumerate(locations):
        following = GBA_BASE + locations[i + 1] if i + 1 < len(locations) else 0
        at = rom.allocate(NODE.size, 4, at=location)
        rom.write(at, NODE.pack(following, stream[8 * i:8 * i + 8]))
    return GBA_BASE + locations[0] + 1


def install(project, *, grouped=False):
    rom = project.rom
    current = art._owner(rom)
    payload = _loader(grouped)
    previous = current.get('fragment_loader')
    if previous is not None:
        if not grouped:
            return previous
        at = previous - GBA_BASE - 1
        if (at, at + len(payload)) in rom.allocations and rom.read(at, len(payload)) == payload:
            return previous
    start = current['decompress'] - GBA_BASE
    label = ('Accept grouped battle art LZ streams' if grouped
             else 'Reassemble small battle art LZ streams from approved ROM fragments')
    with rom.transaction(label):
        at = _allocate_best(rom, len(payload), 0, len(rom.data))
        rom.write(at, payload)
        pointer = GBA_BASE + at + 1
        rom.write(start, art._decompress(pointer))
        if previous is not None:
            old = previous - GBA_BASE - 1
            span = old, old + len(_loader())
            if not any(_references(rom.data, [span])):
                rom.release(*span)
        art._owner(rom)
    return pointer


def enable_grouped(project):
    return install(project, grouped=True)
