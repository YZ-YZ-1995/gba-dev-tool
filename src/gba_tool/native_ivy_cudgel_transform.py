"""Carry Ivy Cudgel's copied Ogerpon form through native Transform."""

import struct

from . import native_cud_chew, native_mega_feraligatr, native_ogerpon_masks as masks, native_zero_to_hero
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call


HOOK, NATIVE = 0x1D7738C, 0x0805205D
BEFORE = struct.pack('<I', NATIVE)
ATTACKER, TARGET, HEAP = 0x0202420B, 0x0202420C, 0x02024218
CACHE, TRANSFORMED = 0x14C, 0x00200000
LOW, HIGH = 0x1000, 0x100000  # The high nibbles of the Hero and Protean state.
PARTS = ('transform', 'variant', 'write', 'type')
DIRECTORY = struct.Struct('<4I')
TYPE_IDS = bytes((0, *(entry[1] for entry in masks.MASKS.values())))


def _variant():
    # r0 is the current battler. Use the transformed copy even after Soak,
    # and ignore anything the Pokémon using Transform holds itself.
    return _assemble([
        ('h', 0x2803), ('b', 8, 'none'), ('h', 0x2258, 0x4342), ('ldr', 1, masks.MONS),
        ('h', 0x1852, 0x8811), ('ldr', 3, masks.SPECIES), ('h', 0x4299), ('b', 1, 'none'),
        ('h', 0x6D11), ('ldr', 3, TRANSFORMED), ('h', 0x4219), ('b', 0, 'held'),
        ('ldr', 2, HEAP), ('h', 0x6812, 0x2A00), ('b', 0, 'none'),
        ('ldr', 3, CACHE), ('h', 0x18D2, 0x6812, 0x40C2, 0x2000),
        ('ldr', 3, LOW), ('h', 0x421A), ('b', 0, 'high'), ('h', 0x2001),
        ('label', 'high'), ('ldr', 3, HIGH), ('h', 0x421A), ('b', 0, 'done'),
        ('h', 0x3002), ('label', 'done'), ('h', 0x4770),
        ('label', 'held'), ('h', 0x8DD0), ('ldr', 1, min(masks.MASKS)-1),
        ('h', 0x1A40, 0x2803), ('b', 8, 'none'), ('h', 0x4770),
        ('label', 'none'), ('h', 0x2000, 0x4770),
    ])


def _write():
    # r0 is the copied variant (0..3), r1 is the actual active slot (0..3).
    # All four original bytes have existing consumers. Preserve their bits.
    return _assemble([
        ('h', 0xB510), ('ldr', 2, HEAP), ('h', 0x6812, 0x2A00), ('b', 0, 'done'),
        ('ldr', 3, CACHE), ('h', 0x18D2, 0x6814),
        ('ldr', 3, LOW | HIGH), ('h', 0x408B, 0x439C, 0x2301, 0x4218),
        ('b', 0, 'high'), ('ldr', 3, LOW), ('h', 0x408B, 0x431C),
        ('label', 'high'), ('h', 0x2302, 0x4218), ('b', 0, 'save'),
        ('ldr', 3, HIGH), ('h', 0x408B, 0x431C),
        ('label', 'save'), ('h', 0x6014), ('label', 'done'), ('h', 0xBD10),
    ])


def _transform(variant, write):
    # The stock command handles all failures, transformed data and copying.
    # Only the transition to STATUS2_TRANSFORMED can commit a new variant.
    return _assemble([
        ('h', 0xB570), ('ldr', 4, ATTACKER), ('h', 0x7824, 0x2C03), ('b', 8, 'call_native'),
        ('h', 0x2558, 0x4365), ('ldr', 0, masks.MONS), ('h', 0x182D),
        ('ldr', 6, TRANSFORMED), ('h', 0x6D28, 0x4230), ('b', 1, 'call_native'),
        *_call(NATIVE), ('h', 0x6D28, 0x4230), ('b', 0, 'done'),
        ('ldr', 0, TARGET), ('h', 0x7800), *_call(variant), ('h', 0x0021), *_call(write),
        ('label', 'done'), ('h', 0xBD70),
        ('label', 'call_native'), *_call(NATIVE), ('h', 0xBD70),
        ('label', 'call'), ('h', 0x4718),
    ])


def _type(variant, table):
    return _assemble([
        ('h', 0xB500), *_call(variant), ('ldr', 1, table), ('h', 0x5C08, 0xBD00),
        ('label', 'call'), ('h', 0x4718),
    ])


def _programs(at):
    return {
        'transform': _transform(at['variant'], at['write']) + DIRECTORY.pack(*(at[key] for key in PARTS)),
        'variant': _variant(), 'write': _write(),
        'type': _type(at['variant'], at['type']+len(_type(0, 0))) + TYPE_IDS,
    }


def _dependencies(rom):
    if rom.sha256 != VERIFIED_SHA256 or rom.source[HOOK:HOOK+4] != BEFORE:
        raise RomError('Ivy Cudgel Transform requires the verified source dispatch')
    if native_cud_chew.storage_size(rom) < 0x15C:
        raise RomError('Ivy Cudgel Transform requires the reviewed expanded battle heap')
    native_zero_to_hero._owner(rom)
    if 'protean' not in native_mega_feraligatr._owner(rom):
        raise RomError('Ivy Cudgel Transform requires the exact Protean packed state')
    # Successful Transform's set flag and target data are owned by the same
    # original command which transfers the existing Rage Fist counter.
    from . import native_rage_fist
    if not native_rage_fist.approved_references(rom):
        raise RomError('Ivy Cudgel Transform requires the existing Transform command owner')


def _payload_owner(rom):
    from .native_tauros_form import saved_hook

    start = struct.unpack('<I', saved_hook(rom, HOOK))[0]-1
    directory_at = start-GBA_BASE+len(_transform(0, 0))
    at = dict(zip(PARTS, DIRECTORY.unpack(rom.read(directory_at, DIRECTORY.size))))
    if at['transform'] != start or len(set(at.values())) != len(PARTS):
        raise RomError('Ivy Cudgel Transform runtime directory differs')
    for key, data in _programs(at).items():
        offset = at[key]-GBA_BASE
        if offset % 4 or (offset, offset+len(data)) not in rom.allocations or rom.read(offset, len(data)) != data:
            raise RomError(f'Ivy Cudgel Transform owned {key} differs')
    return at


def type_lookup(rom, ordinary):
    # The mask legality check is itself used by Protean's full validation.
    # Only verify the complete local payload on that dependency path.
    return ordinary if rom.read(HOOK, 4) == BEFORE else _payload_owner(rom)['type']


def _owner(rom):
    _dependencies(rom)
    return _payload_owner(rom)


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or rom.source[HOOK:HOOK+4] != BEFORE:
        raise RomError('Ivy Cudgel Transform source fingerprint differs')
    if not rom._writable(HOOK, HOOK+4):
        rom.authorize(HOOK, HOOK+4, 'Retain the copied Ivy Cudgel form during Transform')


def approved_references(rom):
    if rom.read(HOOK, 4) == BEFORE:
        return {}
    try:
        at = _owner(rom)
        existing, _ = masks._owner(rom)
        menu = masks._menu_owner(rom, existing['lookup'])
        references = {HOOK: struct.unpack('<I', rom.read(HOOK, 4))[0]}
        for base, code in ((existing['move_type']-GBA_BASE, masks.move_type_code(at['type'])),
                           (menu, masks.menu_code(at['type']))):
            ref, = (offset for offset in range(0, len(code), 4)
                    if struct.unpack_from('<I', code, offset)[0] == at['type']+1)
            references[base+ref] = at['type']+1
        return references
    except (RomError, ValueError, struct.error):
        return {}


def validate(project):
    try:
        if project.rom.read(HOOK, 4) != BEFORE:
            if not approved_references(project.rom):
                raise RomError('Ivy Cudgel Transform owner or mask routes differ')
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': str(error)}]
    return []


def install(project):
    rom = project.rom
    authorize(rom)
    if rom.read(HOOK, 4) != BEFORE:
        raise RomError('Ivy Cudgel Transform already owns this command')
    _dependencies(rom)
    existing, _ = masks._owner(rom)
    menu = masks._menu_owner(rom, existing['lookup'])
    sizes = {key: len(blob) for key, blob in _programs(dict.fromkeys(PARTS, 0)).items()}
    with rom.transaction('Copy Ivy Cudgel form through Transform'):
        at = {key: GBA_BASE+_allocate_best(rom, sizes[key], 0, len(rom.data))
              for key in sorted(PARTS, key=sizes.get, reverse=True)}
        for key, data in _programs(at).items():
            rom.write(at[key]-GBA_BASE, data)
        rom.write_pointer(HOOK, at['transform']-GBA_BASE+1)
        rom.write(existing['move_type']-GBA_BASE, masks.move_type_code(at['type']))
        rom.write(menu, masks.menu_code(at['type']))
        masks._owner(rom)
        masks._menu_owner(rom, existing['lookup'])
    return {'move': masks.MOVE, 'addresses': at, 'storage': CACHE,
            'storage_mask': (LOW | HIGH)*15, 'runtime_bytes': sum(sizes.values())}
