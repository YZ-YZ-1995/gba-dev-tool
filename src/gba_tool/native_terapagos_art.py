"""Use the Terastal pictures for an active Terapagos battle record."""

from hashlib import sha256
import struct

from . import native_ogerpon_mask_art as art, native_ogerpon_mask_summary as summary
from . import native_saved_form_art as saved, native_tera_shift as shift
from .native_mega_battle_art import selector_code
from .rom import GBA_BASE, RomError
from .wind_abilities import _assemble, _call


PATH = 'graphics/pokemon/terapagos/terastal'
FILES = ('front.png', 'back.png', 'normal.pal', 'shiny.pal')
SOURCE = (
    '1e724ad0fab7ea18be98934628fc655c9e7a691ef1f9a213a56ce699ad950128',
    '6e17f4fdad56d2285a688e16eedf0ff75c9af1de06f0301a7c1503dfc3de446c',
    '9cda7ba84315104c9b6020e36037299e02975f6714b0166929b6519ad4c5ec2f',
    '8abf9c13443b5c1164f2bb233f98771b057cb8434675b485f498b2d2e9e08347',
)
RAW = (
    '720206b0155295ced7f1b3e56e05df10ce46928e4bff5165f89554be2e99ea76',
    '2bc1d71ff442da4358ef67f7b75f072633129d97e9747b4d803d7bca4be5d92d',
    '945580d14cb4d8e63d2e132248952f0d44fcd9966b1aef450f199b8a89f4eb02',
    '27ca48c339d767cb49e1d741e33e5e2e59e0259d50288aa1b3988de389e2c499',
)
BATTLE_FLAG, COUNT = 0x030026F9, 0x0202406C
MAGIC = b'TERAPIC1'
DIRECTORY = struct.Struct('<8sII')


def assets():
    return saved.assets(tuple(f'{PATH}/{filename}' for filename in FILES), SOURCE, RAW)


def _party():
    # Native send-out schedules the picture before its switch-in ability runs.
    # A distinct saved record or a summary copy cannot select this picture.
    return _assemble([
        ('h', 0xB510, 0x0004), ('ldr', 1, BATTLE_FLAG), ('h', 0x7809, 0x0789), ('b', 5, 'none'),
        ('ldr', 1, COUNT), ('h', 0x7809, 0x4288), ('b', 2, 'none'),
        ('h', 0x2158, 0x4361), ('ldr', 2, shift.MONS), ('h', 0x5A51),
        ('ldr', 2, shift.SPECIES), ('h', 0x4291), ('b', 1, 'none'),
        ('h', 0x0061), ('ldr', 2, shift.ABILITIES), ('h', 0x5A51),
        ('ldr', 2, shift.SHIFT), ('h', 0x1A89, 0x2901), ('b', 8, 'none'),
        ('h', 0x0020), *_call(shift.GET_RECORD), ('h', 0xBD10),
        ('label', 'none'), ('h', 0x2000, 0xBD10), ('label', 'call'), ('h', 0x4718),
    ])


def _program(fallback, rows, address):
    offset = len(selector_code(shift.SPECIES, 0, 0, 0))
    return (selector_code(shift.SPECIES, fallback, rows, address + offset)
            + _party() + DIRECTORY.pack(MAGIC, fallback, rows))


def owner(rom, selector):
    allocations = dict(rom.allocations)
    start = selector - GBA_BASE
    end = allocations.get(start)
    if start & 3 or end is None or end - start <= DIRECTORY.size:
        return None
    marker, fallback, rows = DIRECTORY.unpack(rom.read(end - DIRECTORY.size, DIRECTORY.size))
    if marker != MAGIC:
        return None
    shift.owner(rom)
    if rom.read(start, end - start) != _program(fallback, rows, selector):
        raise RomError('Terastal artwork requires its exact battle selector')
    if tuple(sha256(raw).hexdigest() for raw in art._paired_art(rom, allocations, rows)) != RAW:
        raise RomError('Installed Terastal artwork differs')
    return fallback, rows


def install(project):
    rom = project.rom
    current = art._owner(rom)
    key = 'terapagos_rows'
    if key in current:
        raise RomError('Terastal artwork is already installed')
    shift.owner(rom)
    previous = summary._programs(rom)
    summary._owner(rom)
    fallback = art.selector(rom, current)
    profile = assets()
    with rom.transaction('Show Terastal Terapagos in the original battle renderer'):
        placed = art.place_paired_art(project, (profile,), len(_program(fallback, 0, 0)),
                                      use_fragments=True,
                                      reuse_streams=saved._resident(project, current, shift.SPECIES, profile))
        rows, selector = placed['rows'], placed['selector']
        rom.write(selector - GBA_BASE, _program(fallback, rows, selector))
        rom.write(current[art.SEED] - GBA_BASE, art._seed(selector))
        if art._owner(rom).get(key) != rows:
            raise RomError('Terastal artwork did not reach the native battle renderer')
        summary.upgrade_forms(project, previous=previous)
    return placed
