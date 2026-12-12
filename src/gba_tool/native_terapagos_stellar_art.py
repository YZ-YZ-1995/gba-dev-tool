"""Select the pinned Stellar Terapagos pictures while the party member is active."""

from hashlib import sha256
import struct

from . import native_ogerpon_mask_art as art, native_ogerpon_mask_summary as summary
from . import native_pc_form_portraits as pc, native_saved_form_art as saved
from . import native_tera_shift as shift, native_terapagos_art as terastal, native_terastal as state
from .native_mega_battle_art import selector_code
from .rom import GBA_BASE, RomError
from .wind_abilities import _assemble, _call


PATH = 'graphics/pokemon/terapagos/stellar'
SOURCE = (
    '9a23a09eff9d766684a81adb1eed379c2b30cdc188dc07219b36b69eef244a9b',
    '660a39cb133b55ca174f60e7319db3d393afe138e91695f1ab2faf5d2fd56308',
    '3f38a762e2b567dcc1a1145dc14dec682803e4d237d0d69b6a67a9cd36f6efcb',
    'cff8a55544447c603ad7a304565a57f8ac9cd589b2a1c5c87369430f49826fd2',
)
RAW = (
    '6c5816613f02306671150d748087a370ffb48ddcda43bc8b92f458936ecfd05c',
    'b4546fe51cfe2c21e8e530b54541b9082e83853a8abf80c7acedad144260e136',
    '740a54868abcf449ade3f85c5554db6d42c7137f75ce3fa55a9b2b0af760a4ff',
    'd271870c2e31aa938981d29d0f76972499c6aa782fcd79a01cb4a2ce901b5d32',
)
MAGIC = b'STELPIC1'
DIRECTORY = struct.Struct('<8sII')


def assets():
    return saved.assets(tuple(f'{PATH}/{filename}' for filename in terastal.FILES), SOURCE, RAW)


def _party(active_type):
    # The send-out renderer can run before Terapagos's own ability is loaded.
    # The side's Terastal state remembers the party slot across switches.
    return _assemble([
        ('h', 0xB510, 0x0004), ('ldr', 1, terastal.BATTLE_FLAG), ('h', 0x7809, 0x0789),
        ('b', 5, 'none'), *_call(active_type), ('h', 0x2800 | (state.STELLAR + 1)), ('b', 1, 'none'),
        ('h', 0x0020), *_call(shift.GET_RECORD), ('h', 0xBD10),
        ('label', 'none'), ('h', 0x2000, 0xBD10), ('label', 'call'), ('h', 0x4718),
    ])


def _program(fallback, rows, address, active_type):
    offset = len(selector_code(shift.SPECIES, 0, 0, 0))
    return (selector_code(shift.SPECIES, fallback, rows, address + offset)
            + _party(active_type) + DIRECTORY.pack(MAGIC, fallback, rows))


def owner(rom, selector):
    allocations = dict(rom.allocations)
    start = selector - GBA_BASE
    end = allocations.get(start)
    if start & 3 or end is None or end - start <= DIRECTORY.size:
        return None
    marker, fallback, rows = DIRECTORY.unpack(rom.read(end - DIRECTORY.size, DIRECTORY.size))
    if marker != MAGIC:
        return None
    active_type = state.routes(rom).get('active_type')
    if active_type is None or rom.read(start, end - start) != _program(fallback, rows, selector, active_type):
        raise RomError('Stellar artwork requires the owned active Terastal state and battle selector')
    if tuple(sha256(raw).hexdigest() for raw in art._paired_art(rom, allocations, rows)) != RAW:
        raise RomError('Installed Stellar Terapagos artwork differs')
    return fallback, rows


def install(project):
    rom = project.rom
    current = art._owner(rom)
    active_type = state.routes(rom).get('active_type')
    if active_type is None or 'terapagos_rows' not in current or 'terapagos_stellar_rows' in current:
        raise RomError('Stellar art requires the original Terastal form and battle state')
    summary._owner(rom)
    previous = summary._programs(rom)
    pc_readers = pc._owner(rom)
    fallback = art.selector(rom, current)
    with rom.transaction('Show Stellar Terapagos in the native battle renderer'):
        placed = art.place_paired_art(project, (assets(),), len(_program(fallback, 0, 0, active_type)),
                                      tile_runs=((4,) * 4,) * 2)
        rows, selector = placed['rows'], placed['selector']
        rom.write(selector - GBA_BASE, _program(fallback, rows, selector, active_type))
        rom.write(current[art.SEED] - GBA_BASE, art._seed(selector))
        if art._owner(rom).get('terapagos_stellar_rows') != rows:
            raise RomError('Stellar artwork did not reach the native battle renderer')
        summary.upgrade_forms(project, previous=previous)
        if pc_readers is not None:
            rom.write(pc_readers[pc.COLLECT], pc._collect(selector))
            pc._owner(rom)
    return placed
