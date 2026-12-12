"""Add all saved Tatsugiri poses to the existing native Mega battle engine."""

from hashlib import sha256
import re
import struct

from . import native_mega_feraligatr as megas, native_tatsugiri_pose as poses
from .adapters import decode_text, encode_text
from .dragonize import _allocate_best
from .item_addition import ITEM_STRIDE, ITEM_TABLE, item_layout
from .rom import GBA_BASE, RomError


SPECIES, STONE, ABILITY, WEIGHT = poses.SPECIES, 772, 114, 240
NAME = '米立龙进化石'
DESCRIPTION = '让持有它的米立龙在战斗中超级进化。'
STATS = bytes((68, 65, 90, 92, 135, 125, 16, 11))
ORDINARY = bytes.fromhex('44323c52785f100b64a60002000000007f2332030c0c424100032200')
ORDINARY_ABILITIES = struct.pack('<3H', 354, 354, 114)
ROW = struct.pack('<4H', 0xFB, STONE, SPECIES, 0)
MAGIC = b'TATMEGA1'


def _references():
    from .gen9_assets import SOURCE_ROOT

    path = 'src/data/pokemon/species_info/gen_9_families.h'
    raw = (SOURCE_ROOT/path).read_bytes()
    if sha256(raw).hexdigest() != megas.RULES[path]:
        raise RomError('Pinned Mega Tatsugiri profiles differ')
    source = raw.decode('utf-8')
    for form in poses.POSES:
        symbol = f'TATSUGIRI_{form.upper()}'
        block = source.split(f'[SPECIES_{symbol}_MEGA] =', 1)[1].split('[SPECIES_', 1)[0]
        fields = ('HP', 'Attack', 'Defense', 'Speed', 'SpAttack', 'SpDefense')
        if (any(not re.search(rf'\.base{field}\s*=\s*{value},', block) for field, value in zip(fields, STATS))
                or not all(term in block for term in ('MON_TYPES(TYPE_DRAGON, TYPE_WATER)',
                           'ABILITY_STORM_DRAIN, ABILITY_NONE, ABILITY_STORM_DRAIN', '.weight = 240,'))):
            raise RomError(f'Pinned Mega Tatsugiri battle profile differs for {form}')
    path = 'src/data/pokemon/form_change_tables.h'
    raw = (SOURCE_ROOT/path).read_bytes()
    if (sha256(raw).hexdigest() != megas.RULES[path]
            or any(f'SPECIES_TATSUGIRI_{form.upper()}_MEGA, ITEM_TATSUGIRINITE'.encode() not in raw for form in poses.POSES)):
        raise RomError('Pinned Mega Tatsugiri stone bindings differ')


def _fields(rom):
    table, _ = item_layout(rom)
    evolution = rom.pointer(0x1D0020C)+40*SPECIES
    return table+ITEM_STRIDE*STONE, evolution


def _data(rom, description=0):
    names = rom.pointer(0x144)
    stats = rom.pointer(0x1BC)
    abilities = rom.pointer(0x1D73A50)
    dex = rom.pointer(0x6D448)
    if (rom.read(names+11*SPECIES, 11) != encode_text('米立龙', 11)
            or rom.read(stats+28*SPECIES, 28) != ORDINARY
            or rom.read(abilities+6*SPECIES, 6) != ORDINARY_ABILITIES
            or rom.read(dex+2*(SPECIES-1), 2) != struct.pack('<H', poses.DEX)
            or rom.read(rom.pointer(0x1C0)+13*ABILITY, 13) != encode_text('引水', 13)):
        raise RomError('Ordinary Tatsugiri or Storm Drain identity differs')
    item, evo = _fields(rom)
    original = rom.source[ITEM_TABLE+STONE*ITEM_STRIDE:ITEM_TABLE+(STONE+1)*ITEM_STRIDE]
    if (decode_text(original[:14]) != 'New Item' or original[18:20] != bytes(2) or original[40:] != bytes(4)):
        raise RomError('Tatsugirinite requires the verified unused native item row')
    expected = bytearray(original)
    if description:
        expected[:14] = encode_text(NAME, 14)
        expected[18] = 139
        struct.pack_into('<I', expected, 20, description)
        struct.pack_into('<I', expected, 40, SPECIES)
    if rom.read(item, ITEM_STRIDE) != expected or rom.read(evo, 40) != (ROW+bytes(32) if description else bytes(40)):
        raise RomError('The complete Tatsugirinite item or evolution row differs')


def _extension(base, description, ability=ABILITY):
    return (base[:-2] + megas.PROFILE.pack(SPECIES, STONE, ability, WEIGHT, STATS)
            + bytes(2) + MAGIC + struct.pack('<I', description))


def profile_owner(rom, at, base, ability=ABILITY):
    start = at['profile_latest']-GBA_BASE
    if (start, start+len(base)) in rom.allocations and rom.read(start, len(base)) == base:
        item, evo = _fields(rom)
        if (rom.read(item+40, 4) == struct.pack('<I', SPECIES)
                or rom.read(evo, len(ROW)) == ROW):
            raise RomError('Tatsugirinite is present without its full Mega profile')
        return base, 0
    size = len(_extension(base, 0))
    end = start+size
    if (start, end) not in rom.allocations or rom.read(end-12, 8) != MAGIC:
        raise RomError('The native Mega profile bank differs')
    description = rom.pointer(end-4)+GBA_BASE
    payload = _extension(base, description, ability)
    text = encode_text(DESCRIPTION)
    text_at = description-GBA_BASE
    from .item_panel_descriptions import matches_replacement

    if (rom.read(start, size) != payload or (text_at, text_at+len(text)) not in rom.allocations
            or (rom.read(text_at, len(text)) != text and not matches_replacement(rom, STONE, text_at, text))):
        raise RomError('The Mega Tatsugiri profile or stone description differs')
    _data(rom, description)
    return payload, description


def _unused(rom):
    _data(rom)
    stats = rom.pointer(0x1BC)
    evo = rom.pointer(0x1D0020C)
    sizes = dict(rom.allocations)
    for species in range((sizes[stats]-stats)//28):
        if STONE in struct.unpack('<2H', rom.read(stats+28*species+12, 4)):
            raise RomError(f'Tatsugirinite is already carried by wild species {species}')
    for species in range((sizes[evo]-evo)//40):
        for method, item, target, _ in struct.iter_unpack('<4H', rom.read(evo+40*species, 40)):
            if (method and item == STONE) or (0xFA <= method <= 0xFD and target == SPECIES):
                raise RomError(f'Tatsugirinite or Mega Tatsugiri already has an evolution owner at species {species}')


def install(project):
    rom = project.rom
    _references()
    at = megas._owner(rom)
    if 'profile_latest' not in at or at.get('tatsugiri_text') or not poses.routes(rom).get('tag'):
        raise RomError('Mega Tatsugiri requires the native V9 engine and three saved poses')
    _unused(rom)
    base = megas.programs(at)['profile_latest']
    find_size = len(megas.find_latest_code(at['find_legacy'], at['profile_latest']))
    directory_offset = megas.PARTS_V9.index('profile_latest')*4
    with rom.transaction('Add the three Mega Tatsugiri poses using Tatsugirinite'):
        start = at['profile_latest']-GBA_BASE
        rom.release(start, start+len(base))
        target = _allocate_best(rom, len(_extension(base, 0)), 0, len(rom.data))
        text = encode_text(DESCRIPTION)
        description = _allocate_best(rom, len(text), 0, len(rom.data))
        rom.write(target, _extension(base, GBA_BASE+description))
        rom.write(description, text)
        finder = megas.find_latest_code(at['find_legacy'], GBA_BASE+target)
        if len(finder) != find_size:
            raise RomError('Mega shared finder changed size')
        rom.write(at['find']-GBA_BASE, finder)
        rom.write_pointer(at['directory']-GBA_BASE+directory_offset, target)
        item, evo = _fields(rom)
        rom.write(item, encode_text(NAME, 14))
        rom.write(item+18, b'\x8B')
        rom.write_pointer(item+20, description)
        rom.write(item+40, struct.pack('<I', SPECIES))
        rom.write(evo, ROW)
        if megas._owner(rom).get('tatsugiri_text') != GBA_BASE+description:
            raise RomError('Mega Tatsugiri did not reach the shared native engine')
    return {'species': SPECIES, 'stone': STONE, 'ability': ABILITY, 'poses': poses.POSES,
            'new_runtime_bytes': len(_extension(base, 0))-len(base)+len(text)}
