"""Track White-Striped Basculin's committed move recoil in its party record."""

import hashlib
from pathlib import Path
import struct

from . import native_bisharp_evolution as bisharp, native_primeape_evolution as primeape
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call, _jump


SPECIES, MALE, FEMALE = 989, 891, 892
METHOD, DAMAGE_REQUIRED, TAG = 0x1F, 294, 0xBE00
READY = TAG + DAMAGE_REQUIRED
OLD_ROWS = ((22, 0, 40, MALE, 0), (23, 0, 40, FEMALE, 0))
NEW_ROWS = ((METHOD, 0, 0, MALE, 0), (METHOD, 0, 0, FEMALE, 0))
RECORD = struct.Struct('<BBHHH')
FIELDS = ('method', 'qualifier', 'parameter', 'target', 'auxiliary')
SCRIPT, FAINT, EVOLUTION = 0x1D05E0A, 0x570F4, 0x1F08240
COMMAND_ID = 0xAD
COMMAND = 0x1D79E50 + COMMAND_ID * 4
NATIVE_COMMAND, NATIVE_EVOLUTION = 0x09D62089, 0x09F05890
SCRIPT_BEFORE = bytes.fromhex('0c0119010000000000')
FAINT_BEFORE = bytes.fromhex('30b50006050e0f48')
COMMAND_BEFORE, EVOLUTION_BEFORE = struct.pack('<I', NATIVE_COMMAND), struct.pack('<I', NATIVE_EVOLUTION)
CURSOR, EXEC, ATTACKER = bisharp.CURSOR, bisharp.EXEC, bisharp.ATTACKER
FLAGS, MONS = primeape.BATTLE_FLAGS, primeape.BATTLE_MONS


def _lookup():
    # A battle actor must be a real player-controlled party slot. In-game
    # guest battles also use the player's side for their nonowned partners.
    return _assemble([
        ('h', 0x2803), ('b', 8, 'reject'), ('ldr', 2, FLAGS), ('h', 0x6812),
        ('ldr', 1, primeape.EXCLUDED_BATTLES), ('h', 0x420A), ('b', 1, 'reject'),
        ('ldr', 1, primeape.POSITIONS), ('h', 0x5C09, 0x2903), ('b', 8, 'reject'),
        ('h', 0x2301, 0x4219), ('b', 1, 'reject'), ('h', 0x2902), ('b', 1, 'slot'),
        ('ldr', 3, primeape.PARTNER_BATTLE), ('h', 0x421A), ('b', 1, 'reject'),
        ('label', 'slot'), ('ldr', 1, primeape.PARTY_INDEXES),
        ('h', 0x0040, 0x5A08, 0x2805), ('b', 8, 'reject'), ('h', 0x2164, 0x4348),
        ('ldr', 1, primeape.PARTY), ('h', 0x1840, 0x8C01), ('ldr', 2, SPECIES),
        ('h', 0x4291), ('b', 1, 'reject'), ('h', 0x7CC1, 0x2207, 0x4011, 0x2902),
        ('b', 1, 'reject'), ('h', 0x4770), ('label', 'reject'), ('h', 0x2000, 0x4770),
    ])


def _recoil(lookup, script, hp_command, add_progress):
    # The secondary entry is private to the relocated move-recoil script.
    # The dispatcher consumed the first three bytes, placing the cursor at
    # the original HP command. Rewind while the controller is presenting HP.
    # The HP delta excludes prevented damage and repeated script polling.
    return _assemble([
        ('h', 0xB40F), ('ldr', 0, CURSOR), ('h', 0x6801), ('ldr', 2, script + 3), ('h', 0x4291),
        ('b', 1, 'legacy'), ('ldr', 1, EXEC), ('h', 0x6809, 0x2900), ('b', 1, 'wait'),
        ('h', 0xBC0F, 0xB5F0), ('ldr', 0, ATTACKER), ('h', 0x7800, 0x0006),
        *_call(lookup), ('h', 0x0004, 0x2800), ('b', 0, 'commit'),
        ('h', 0x2558, 0x4375), ('ldr', 0, MONS), ('h', 0x182D, 0x8828),
        ('ldr', 1, SPECIES), ('h', 0x4288), ('b', 1, 'reject'),
        ('h', 0x8D2E), ('b', 14, 'commit'),
        ('label', 'reject'), ('h', 0x2400),
        ('label', 'commit'), *_call(hp_command),
        ('h', 0x2C00), ('b', 0, 'done'), ('h', 0x8D28, 0x2800), ('b', 0, 'done'),
        ('h', 0x1A36, 0x2E00), ('b', 13, 'done'),
        ('h', 0x0020, 0x0031), *_call(add_progress),
        ('label', 'done'), ('h', 0xBDF0), ('label', 'wait'), ('ldr', 1, script), ('h', 0x6001, 0xBC0F, 0x4770),
        ('label', 'legacy'), ('h', 0xBC0F), ('ldr', 3, NATIVE_COMMAND), ('h', 0x4718),
        ('label', 'call'), ('h', 0x4718),
    ])


def _add_progress():
    # R0 points at the actual party record. R1 holds committed HP loss.
    load = 0x8802 | (primeape.STORAGE // 2) << 6
    store = 0x8002 | (primeape.STORAGE // 2) << 6
    return _assemble([
        ('h', load, 0x2A00), ('ldr', 3, TAG), ('b', 1, 'existing'),
        ('h', 0x001A), ('b', 14, 'add'),
        ('label', 'existing'), ('h', 0x429A), ('b', 9, 'done'),
        ('ldr', 3, READY), ('h', 0x429A), ('b', 2, 'done'),
        ('label', 'add'), ('h', 0x1852), ('ldr', 3, READY), ('h', 0x429A),
        ('b', 9, 'store'), ('h', 0x001A), ('label', 'store'), ('h', store),
        ('label', 'done'), ('h', 0x4770),
    ])


def _faint(lookup):
    # The native player-faint branch calls this before its normal friendship
    # adjustment. Clear only a counter that actually belongs to this feature.
    read = 0x8801 | (primeape.STORAGE // 2) << 6
    store = 0x8001 | (primeape.STORAGE // 2) << 6
    return _assemble([
        ('h', 0xB50F), *_call(lookup), ('h', 0x2800), ('b', 0, 'native'),
        ('h', read), ('ldr', 2, TAG), ('h', 0x4291), ('b', 9, 'native'),
        ('ldr', 2, READY), ('h', 0x4291), ('b', 8, 'native'), ('h', 0x2100, store),
        ('label', 'native'), ('h', 0xBC0F, 0xBC08, 0x469E, 0xB530, 0x0600, 0x0E05),
        ('ldr', 0, FLAGS), *_jump(GBA_BASE + FAINT + 8),
        ('label', 'call'), ('h', 0x4718),
    ])


def _level():
    read = 0x8800 | (primeape.STORAGE // 2) << 6
    # IP identifies the species, R5 the exact row, SL the mon, FP the mode.
    return _assemble([
        ('h', 0xB40F, 0x4662), ('ldr', 0, SPECIES), ('h', 0x4282), ('b', 1, 'legacy'),
        ('h', 0x6828, 0x2100 | METHOD, 0x4288), ('b', 1, 'legacy'),
        ('h', 0x686B), ('ldr', 1, MALE), ('h', 0x428B), ('b', 0, 'gate'),
        ('ldr', 1, FEMALE), ('h', 0x428B), ('b', 1, 'legacy'),
        ('label', 'gate'), ('h', 0x465A, 0x2A00), ('b', 1, 'failed'),
        ('h', 0x4650, read), ('ldr', 1, READY), ('h', 0x4288), ('b', 1, 'failed'),
        ('ldr', 1, MALE), ('h', 0x428B), ('b', 1, 'female'),
        ('ldr', 3, 0x09F05957), ('b', 14, 'resume'),
        ('label', 'female'), ('ldr', 3, 0x09F05947), ('b', 14, 'resume'),
        ('label', 'failed'), ('ldr', 3, 0x09F05629), ('b', 14, 'resume'),
        ('label', 'legacy'), ('ldr', 3, NATIVE_EVOLUTION | 1),
        ('label', 'resume'), ('h', 0x469E, 0xBC0F, 0x4770),
    ])


def _goto(address):
    return b'\x28' + struct.pack('<I', address)


def _fragment():
    return b'\x83' + struct.pack('<H', COMMAND_ID) + SCRIPT_BEFORE + _goto(GBA_BASE + SCRIPT + len(SCRIPT_BEFORE))


def _jump_bytes(address):
    return bytes.fromhex('004b1847') + struct.pack('<I', address | 1)


HOOKS = {SCRIPT: SCRIPT_BEFORE, FAINT: FAINT_BEFORE, COMMAND: COMMAND_BEFORE, EVOLUTION: EVOLUTION_BEFORE}


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or any(rom.source[at:at + len(raw)] != raw for at, raw in HOOKS.items()):
        raise RomError('Basculin recoil evolution requires the verified native ROM')
    for at, raw in HOOKS.items():
        if not rom._writable(at, at + len(raw)):
            rom.authorize(at, at + len(raw), 'Native Basculin recoil evolution')


def _dependencies(rom):
    if (rom.sha256 != VERIFIED_SHA256 or not bisharp.approved_hp_dispatch(rom)
            or rom.read(0x1D53140, 4) != struct.pack('<I', GBA_BASE + FAINT + 1)
            or rom.read(0x1D62148, 4) != rom.read(0x1CC, 4)):
        raise RomError('Basculin requires the installed native HP and player-faint paths')
    for start, end in ((SCRIPT - 10, SCRIPT), (SCRIPT + len(SCRIPT_BEFORE), 0x1D05E20),
                       (FAINT + len(FAINT_BEFORE), 0x571C4), (0x1D62088, 0x1D62148), (0x1D6214C, 0x1D62154)):
        if rom.read(start, end - start) != rom.source[start:end]:
            raise RomError(f'Basculin recoil evolution dependency differs at {start:#x}')


def _rows(rom):
    return rom.read(rom.pointer(0x6D140) + SPECIES * 40, 40)


def _table(rows):
    return b''.join(RECORD.pack(*row) for row in rows).ljust(40, b'\0')


def owner(rom):
    _dependencies(rom)
    script = rom.pointer(SCRIPT + 1)
    faint = rom.pointer(FAINT + 4) - 1
    command = rom.pointer(COMMAND) - 1
    level = rom.pointer(EVOLUTION)
    lookup = rom.pointer(faint + len(_faint(GBA_BASE)) - 20) - 1
    progress = rom.pointer(command + len(_recoil(GBA_BASE, GBA_BASE, GBA_BASE, GBA_BASE)) - 12) - 1
    if (rom.read(SCRIPT, len(SCRIPT_BEFORE)) != _goto(GBA_BASE + script).ljust(len(SCRIPT_BEFORE), b'\0')
            or rom.read(FAINT, len(FAINT_BEFORE)) != _jump_bytes(GBA_BASE + faint)
            or _rows(rom) != _table(NEW_ROWS)):
        raise RomError('Basculin evolution hook or exact male/female rows differ')
    hp = GBA_BASE + rom.pointer(bisharp.HP_HOOK)
    for at, raw in ((script, _fragment()), (lookup, _lookup()), (progress, _add_progress()),
                    (command, _recoil(GBA_BASE + lookup, GBA_BASE + script, hp, GBA_BASE + progress)),
                    (faint, _faint(GBA_BASE + lookup)), (level, _level())):
        if at & 3 or (at, at + len(raw)) not in rom.allocations or rom.read(at, len(raw)) != raw:
            raise RomError(f'Basculin evolution runtime differs at {at:#x}')
    return script, lookup, command, faint, level


def validate(project):
    rom = project.rom
    try:
        if all(rom.read(at, len(raw)) == raw for at, raw in HOOKS.items()):
            if any(row[0] == METHOD and row[3] in (MALE, FEMALE) for row in RECORD.iter_unpack(_rows(rom))):
                raise RomError('Basculin’s recoil rows are present without their runtime')
        else:
            owner(rom)
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Basculin evolution: {error}'}]
    return []


def install(project):
    rom = project.rom
    authorize(rom)
    _dependencies(rom)
    if any(rom.read(at, len(raw)) != raw for at, raw in HOOKS.items()) or _rows(rom) != _table(OLD_ROWS):
        raise RomError('Basculin evolution requires the stock script and level-40 rows')
    # These bytes were never a separate script entry. Exclude ambiguous
    # interior references before moving the two native commands.
    for at in range(SCRIPT, SCRIPT + len(SCRIPT_BEFORE)):
        if struct.pack('<I', GBA_BASE + at) in rom.data:
            raise RomError('Basculin recoil script has a live interior reference')
    reference = (Path(__file__).resolve().parents[2] /
                 'references/ue56-upstream/src/data/pokemon/species_info/gen_5_families.h').read_bytes()
    if hashlib.sha256(reference).hexdigest() != 'd4d8412de615d6cc957256c6d3074bef590eee636d99ccee3259d131a89232ad':
        raise RomError('Pinned White-Striped Basculin recoil rule differs')
    with rom.transaction('Use move recoil for White-Striped Basculin evolution'):
        lookup, script, progress = _lookup(), _fragment(), _add_progress()
        lookup_at = _allocate_best(rom, len(lookup), 0, len(rom.source))
        script_at = _allocate_best(rom, len(script), 0, len(rom.source))
        progress_at = _allocate_best(rom, len(progress), 0, len(rom.source))
        hp = GBA_BASE + rom.pointer(bisharp.HP_HOOK)
        command = _recoil(GBA_BASE + lookup_at, GBA_BASE + script_at, hp, GBA_BASE + progress_at)
        faint, level = _faint(GBA_BASE + lookup_at), _level()
        command_at = _allocate_best(rom, len(command), 0, len(rom.source))
        faint_at = _allocate_best(rom, len(faint), 0, len(rom.source))
        level_at = _allocate_best(rom, len(level), 0, len(rom.source))
        for at, raw in ((lookup_at, lookup), (script_at, script), (progress_at, progress), (command_at, command),
                        (faint_at, faint), (level_at, level)):
            rom.write(at, raw)
        rom.write(SCRIPT, _goto(GBA_BASE + script_at).ljust(len(SCRIPT_BEFORE), b'\0'))
        rom.write_pointer(COMMAND, command_at + 1)
        rom.write(FAINT, _jump_bytes(GBA_BASE + faint_at))
        rom.write_pointer(EVOLUTION, level_at)
        project.adapter.update_record('evolutions', SPECIES, {'evolutions': [dict(zip(FIELDS, row)) for row in NEW_ROWS]})
        owner(rom)
    return {'species': SPECIES, 'targets': [MALE, FEMALE], 'recoil_hp': DAMAGE_REQUIRED,
            'runtime_bytes': sum(map(len, (lookup, script, progress, command, faint, level))), 'extra_ram': 0}
