"""Count Primeape's Rage Fist uses in its existing BoxPokemon record."""

import hashlib
from pathlib import Path
import struct

from .dragonize import _allocate_best
from .native_rage_fist import MOVE
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _jump


SPECIES, TARGET, REQUIRED_USES = 57, 1273, 20
RECORD = struct.pack('<BBHHH', 16, 0, MOVE, TARGET, 0)
USE_HOOK, CHECK_HOOK = 0x46B2C, 0x1F08204
USE_BEFORE, CHECK_BEFORE = bytes.fromhex('0f48290109188878'), bytes.fromhex('c657f009')
CURRENT_MOVE, CHOSEN_MOVE, BATTLE_FLAGS = 0x020241EA, 0x020241EC, 0x02022FEC
POSITIONS, PARTY_INDEXES, PARTY, BATTLE_MONS = 0x02024076, 0x0202406E, 0x020244EC, 0x02024084
PARTNER_BATTLE = 0x400000
EXCLUDED_BATTLES = 0x07BF0902  # Link, reader, replay, Hill and Frontier.
# Growth substructure +0x0A. This ROM uses fixed, unencrypted substructures.
# The tagged range starts at one and the native all-zero value means no uses.
STORAGE, TAG = 0x2A, 0xA9E0
DEPENDENCIES = (
    (0x46A3C, 0x46A98, 'aad6e2393afbe892aab0b42b3516478de9f4afd3c70c422aaafe62c03b6e4c8e'),
    (0x46A9C, 0x46C18, '9a180c09f3898ae0ebaf200252d58aa9bf4caf99a223c1df28683b69b348bfd1'),
    (0x67A74, 0x67A8C, '6d19bc6a4f01d68fdc0b4ae2f3df123dacb06c1e6f92465f21a1702f1bc76672'),
    (0x67B4C, 0x67BBC, 'f0e27e38238d8a76d12f1f1ac63b5684ccd7f28abffcec1cc205c326bf8f12a6'),
    (0x67BBC, 0x67D6E, '7ccf000594e9796c2360c7a1cadc891403a778c3fcb72fcce49a7b45792c4240'),
    (0x6A228, 0x6A320, '6467080ec34ebdfeca43a9a051afb1cb27a5020ea0f3bb807ad1539376ba8f8e'),
    (0x6A4FC, 0x6A518, 'df4070c6bbf3e2c84411cc64a45d0f481ab13ab20c1e5b735a4d73c3706e457c'),
    (0x6A518, 0x6B400, '1e4b8da1f31db9b0323b3957018ddcb7897053ec00c9d3d44429514cf099dfb4'),
    (0x14A32A0, 0x14A3328, 'c4a39120501b2a1760822d6ced3041e255dc6384afbf0dc570a275ff6929fbe1'),
    (0x1F05C34, 0x1F05C84, '51135e2268221f6f5052f00fc5914826df31c715df720fd45e3feabd1af08275'),
    (0x181E820, 0x181E8A4, '37f2b3c08c52afcaf3596ef7f47ce8b49c245e7e28f2192a4d1f47fa60ee03f0'),
    (0x1F0552C, 0x1F05A50, 'e10d6c409bbc1b45d17f1c18cc74760bff2affa933e1d6c3408c656fdea72bfc'),
    (0x3E14C, 0x3E478, '695cda11185a902a44f4dc05e0e5a6250ed0adaeb443cf822e337eb796c5727f'),
)


def use_code():
    # Native Cmd_ppreduce has already accepted this deduction. R5 is the
    # attacker, R7 points to the move slot. Preserve the live IP pointer.
    read_progress = 0x8801 | (STORAGE // 2) << 6
    store_progress = 0x8001 | (STORAGE // 2) << 6
    return _assemble([
        ('h', 0xB410), ('ldr', 0, CURRENT_MOVE), ('h', 0x8801, 0x8842),
        ('ldr', 0, MOVE), ('h', 0x4281), ('b', 1, 'native'),
        ('h', 0x4282), ('b', 1, 'native'),
        ('ldr', 4, BATTLE_FLAGS), ('h', 0x6824), ('ldr', 0, EXCLUDED_BATTLES),
        ('h', 0x4220), ('b', 1, 'native'),
        ('h', 0x2D03), ('b', 8, 'native'), ('ldr', 0, POSITIONS),
        ('h', 0x5D41, 0x2903), ('b', 8, 'native'),
        ('h', 0x2001, 0x4201), ('b', 1, 'native'),
        ('h', 0x2902), ('b', 1, 'battle_species'), ('ldr', 0, PARTNER_BATTLE),
        ('h', 0x4220), ('b', 1, 'native'),
        ('label', 'battle_species'), ('ldr', 2, BATTLE_MONS),
        ('h', 0x2058, 0x4368, 0x5A10, 0x2800 | SPECIES), ('b', 1, 'native'),
        ('ldr', 0, PARTY_INDEXES), ('h', 0x0069, 0x5A41, 0x2905),
        ('b', 8, 'native'), ('h', 0x2064, 0x4348), ('ldr', 1, PARTY),
        ('h', 0x1840, 0x8C01, 0x2900 | SPECIES), ('b', 1, 'native'),
        ('h', 0x7CC1, 0x2207, 0x4011, 0x2902), ('b', 1, 'native'),
        # Verify that the real Pokémon supplied the original move slot. This
        # excludes copied moves from temporary battle-only movesets.
        ('h', 0x7839, 0x2903), ('b', 8, 'native'),
        ('h', 0x0049, 0x0002, 0x322C, 0x5A51), ('ldr', 2, MOVE),
        ('h', 0x4291), ('b', 1, 'native'),
        ('h', read_progress, 0x2900), ('ldr', 2, TAG), ('b', 1, 'tagged'),
        ('h', 0x0011), ('b', 14, 'increment'),
        ('label', 'tagged'), ('h', 0x4291), ('b', 9, 'native'),
        ('h', 0x3200 | REQUIRED_USES, 0x4291), ('b', 2, 'native'),
        ('label', 'increment'), ('h', 0x3101, store_progress),
        ('label', 'native'), ('h', 0xBC10), ('ldr', 0, 0x0202433C),
        ('h', 0x0129, 0x1809, 0x7888), *_jump(GBA_BASE + USE_HOOK + 8),
    ])


def check_code():
    # The row and species are live in R5 and IP at native method-16 dispatch.
    # SL holds the actual party object. Keep the shared game-mode result gate.
    load_progress = 0x8800 | (STORAGE // 2) << 6
    return _assemble([
        ('h', 0xB40F, 0x4662, 0x2A00 | SPECIES), ('b', 1, 'other'),
        ('h', 0x6828), ('ldr', 1, int.from_bytes(RECORD[:4], 'little')),
        ('h', 0x4288), ('b', 1, 'other'),
        ('h', 0x6868), ('ldr', 1, TARGET), ('h', 0x4288), ('b', 1, 'other'),
        ('h', 0x4650, load_progress), ('ldr', 1, TAG + REQUIRED_USES),
        ('h', 0x4288), ('b', 1, 'failed'), ('h', 0xBC0F), *_jump(0x09F055F6),
        ('label', 'failed'), ('h', 0xBC0F), *_jump(0x09F05628),
        ('label', 'other'), ('h', 0xBC0F), *_jump(0x09F057C6),
    ])


def _jump_bytes(at):
    return bytes.fromhex('004b1847') + struct.pack('<I', GBA_BASE + at + 1)


def _source(rom):
    if (rom.sha256 != VERIFIED_SHA256
            or rom.source[USE_HOOK:USE_HOOK + 8] != USE_BEFORE
            or rom.source[CHECK_HOOK:CHECK_HOOK + 4] != CHECK_BEFORE):
        raise RomError('Rage Fist evolution requires the verified native ROM')


def authorize(rom):
    _source(rom)
    for site, size in ((USE_HOOK, 8), (CHECK_HOOK, 4)):
        if not rom._writable(site, site + size):
            rom.authorize(site, site + size, 'Native Rage Fist use-count evolution')


def _dependencies(rom):
    _source(rom)
    if (rom.read(0x46A98, 4) != rom.read(0x1CC, 4)
            or rom.read(0x1D7712C, 4) != struct.pack('<I', 0x08046A3D)):
        raise RomError('Native PP reduction dispatch or move table differs')
    for start, end, digest in DEPENDENCIES:
        current = bytearray(rom.read(start, end - start))
        if start <= USE_HOOK < end:
            at = USE_HOOK - start
            current[at:at + 8] = USE_BEFORE
        if start == 0x6A518:
            from . import native_rare_evolution_forms as rare_forms
            at = rare_forms.SITE - start
            original = rare_forms.original_species_setter(rom)
            current[at:at + len(original)] = original
        if start == 0x3E14C:
            from . import champions_first_turn
            at = champions_first_turn.ACTION - start
            original = champions_first_turn.HOOKS[champions_first_turn.ACTION]
            if current[at:at + len(original)] != original:
                champions_first_turn.owner(rom)
                current[at:at + len(original)] = original
        if hashlib.sha256(current).hexdigest() != digest:
            raise RomError(f'Rage Fist evolution dependency differs at {start:#x}')
    table = rom.pointer(0x6D140)
    if rom.read(table + SPECIES * 40, len(RECORD)) != RECORD:
        raise RomError('Primeape’s verified level evolution row differs')


def owner(rom):
    _dependencies(rom)
    use = rom.pointer(USE_HOOK + 4) - 1
    check = rom.pointer(CHECK_HOOK)
    if rom.read(USE_HOOK, 8) != _jump_bytes(use):
        raise RomError('Rage Fist use-count hook differs')
    for at, code in ((use, use_code()), (check, check_code())):
        if at & 3 or (at, at + len(code)) not in rom.allocations or rom.read(at, len(code)) != code:
            raise RomError('Rage Fist evolution runtime differs')
    return use, check


def validate(project):
    rom = project.rom
    if rom.read(USE_HOOK, 8) == USE_BEFORE and rom.read(CHECK_HOOK, 4) == CHECK_BEFORE:
        return []
    try:
        owner(rom)
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Rage Fist evolution: {error}'}]
    return []


def install(project):
    rom = project.rom
    authorize(rom)
    _dependencies(rom)
    if rom.read(USE_HOOK, 8) != USE_BEFORE or rom.read(CHECK_HOOK, 4) != CHECK_BEFORE:
        raise RomError('Rage Fist evolution requires the original hook bytes')
    for relative, digest in (
        ('src/battle_move_resolution.c', 'cc0a6af0c37621759fa633ab131e82c608ed032b52b1b5be25daa63dda1eb9de'),
        ('src/data/pokemon/species_info/gen_1_families.h',
         '17a6eaa188036905ecb88b2aeb69d27a46dd035bb33ed4de8b81a02bcc411f1e'),
    ):
        path = Path(__file__).resolve().parents[2] / 'references/ue56-upstream' / relative
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise RomError('Pinned Rage Fist evolution source differs')
    use, check = use_code(), check_code()
    with rom.transaction('Count Rage Fist uses for Primeape evolution'):
        use_at = _allocate_best(rom, len(use), 0, len(rom.source))
        rom.write(use_at, use)
        rom.write(USE_HOOK, _jump_bytes(use_at))
        check_at = _allocate_best(rom, len(check), 0, len(rom.source))
        rom.write(check_at, check)
        rom.write_pointer(CHECK_HOOK, check_at)
        owner(rom)
    return {'species': SPECIES, 'target': TARGET, 'move': MOVE, 'uses': REQUIRED_USES,
            'bytes': len(use) + len(check), 'extra_ram': 0}
