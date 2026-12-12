"""Track Palafin's battle-only Hero statistics through native switches."""

import hashlib
from pathlib import Path
import struct

from . import battle_party_tail, native_ability_restrictions, native_cud_chew, native_reuse_abilities
from .ability_summary_text import matches_text
from .adapters import decode_text, encode_text
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call

SPECIES, ABILITY = 1258, 353
SIZE, MERGED_SIZE, STATE = 0x150, 0x15C, 0x14C
OUTGOING, INCOMING = 0x1D77250, 0x1D77268
NATIVE_OUTGOING, NATIVE_INCOMING = 0x0804C895, 0x0804DAAD
HOOKS = {OUTGOING: NATIVE_OUTGOING, INCOMING: NATIVE_INCOMING}
LEVEL_REFRESH = 0x1D5AF98
LEVEL_BEFORE = bytes.fromhex('0236402df3d102e0')
LEVEL_LOOP, LEVEL_RESUME = 0x09D5AF87, 0x09D5AFA7
ZERO_STATS = bytes((100, 70, 72, 100, 53, 62))
HERO_STATS = bytes((100, 160, 97, 100, 106, 87))
BATTLE, OLD_BATTLE = 0x02024218, 0x0202449C
SCRIPT, EXEC = 0x02024214, 0x02024068
ACTIVE = 0x02024064
MONS, INDEXES = 0x02024084, 0x0202406E
PLAYER, ENEMY = 0x020244EC, 0x02024744
TRANSFORMED = 0x00200000
GET_MON_DATA, GET_SIDE = 0x0806A519, 0x080A6A31
MEMCPY, IS_ALIVE, IS_ABILITY = 0x082E93D5, 0x09D5B0A5, 0x09D497B9
CALCULATE_CONTINUE = 0x09F03AEF
MAGIC = b'PALAFIN1'
DESCRIPTION = '换下后以英雄形态的能力再次登场，直到战斗结束。'
PARTS = ('withdraw', 'arrive', 'refresh', 'member', 'apply', 'calculate', 'hero_stats', 'description')
DEPENDENCIES = (
    (0x4C894, 0x4C904),      # Native committed party replacement request
    (0x4DAAC, 0x4DB02),      # Start of the original switch-in effect command
    (0x3F3CC, 0x3F3D4),     # Entry to native script battler resolution
    (0x1D4AFA8, 0x1D4B018), # Native script battler resolution
    (0x1D5B0A4, 0x1D5B0D8), # Active and living battler predicate
    (0x1D5AF40, LEVEL_REFRESH), # Native active battler level/HP/stat writes
    (0x1D5AFA0, 0x1D5AFB0), # Native level-up command continuation
    (0x1D497B8, 0x1D497E0), # Effective ability predicate
    (0xA6A30, 0xA6A44),     # Native physical party side
    (0x1F03AB8, 0x1F03CF2), # CalculateMonStats frame and continuation
    (0x2E93D4, 0x2E9430),   # Native memcpy
)


def h(*words):
    return 'h', *words


def branch(condition, name):
    return 'b', condition, name


def literal(register, value):
    return 'ldr', register, value


def label(name):
    return 'label', name


def tail(address):
    return literal(3, address), h(0x4718)


def call_return():
    return label('call'), h(0x4718)


def member_code():
    # r0 battler -> r0 one of 12 party bits, r1 physical Pokemon*, r2 slot.
    # Split trainer battles partition each physical six-slot side into two
    # halves, so the side/slot key is already distinct for all trainers.
    return _assemble([
        h(0xB5F0, 0x1C04), *_call(IS_ALIVE), h(0x2800), branch(0, 'no'),
        h(0x2558, 0x4365), literal(0, MONS), h(0x182D, 0x8828),
        literal(1, SPECIES), h(0x4288), branch(1, 'no'),
        h(0x3550, 0x6828), literal(1, TRANSFORMED), h(0x4208), branch(1, 'no'),
        h(0x0062), literal(0, INDEXES), h(0x1810, 0x8805, 0x2D06), branch(2, 'no'),
        h(0x1C20), *_call(GET_SIDE), h(0x1C07, 0x2800), branch(0, 'player'),
        literal(6, ENEMY), branch(14, 'party'),
        label('player'), literal(6, PLAYER),
        label('party'), h(0x2064, 0x4368, 0x1836, 0x1C30, 0x210B, 0x2200),
        *_call(GET_MON_DATA), literal(1, SPECIES), h(0x4288), branch(1, 'no'),
        h(0x2006, 0x4378, 0x182D, 0x2001, 0x40A8, 0x1C31),
        # Return the physical index separately from the combined side index.
        h(0x2206, 0x437A, 0x1AAD, 0x1C2A, 0xBDF0),
        label('no'), h(0x2000, 0xBDF0), *call_return(),
    ])


def state_address():
    return [literal(0, BATTLE), h(0x6800, 0x2800), branch(0, 'restore'),
            literal(1, STATE), h(0x1845)]


def script_battler():
    return [literal(0, SCRIPT), h(0x6800, 0x7840), *_call(0x0803F3CD),
            h(0x1C04)]


def command_prefix():
    return [literal(0, EXEC), h(0x6800, 0x2800), branch(1, 'native'),
            h(0xB5F0), *state_address(), *script_battler()]


def unwind(native):
    return [label('restore'), h(0xBCF0, 0xBC08, 0x469E), label('native'),
            *tail(native), *call_return()]


def withdraw_code(member):
    return _assemble([
        *command_prefix(), *_call(member), h(0x2800), branch(0, 'restore'),
        h(0x1C06), literal(0, OLD_BATTLE), h(0x6800, 0x2800), branch(0, 'restore'),
        h(0x1900, 0x305C, 0x7800, 0x2806), branch(2, 'restore'),
        h(0x4290), branch(0, 'restore'),
        # The native status is checked before the original command changes the
        # party index or clears the departing battler's switches/volatiles.
        h(0x1C20), literal(1, ABILITY), *_call(IS_ABILITY), h(0x2800),
        branch(0, 'restore'), h(0x8828, 0x4330, 0x8028),
        *unwind(NATIVE_OUTGOING),
    ])


def arrive_code(member, apply):
    return _assemble([
        *command_prefix(), *_call(member), h(0x2800), branch(0, 'restore'),
        h(0x882A, 0x4202), branch(0, 'restore'),
        # Preserve the actual party data and all native side effects. Only raw
        # battle statistics are assigned before the native entry abilities.
        h(0x1C20), *_call(apply),
        *unwind(NATIVE_INCOMING),
    ])


def refresh_code(member, apply):
    # Rejoin each native stat write until the last one. The original active
    # battler then needs Hero stats only if it owns this exact level-up record.
    return _assemble([
        h(0x3602, 0x2D40), branch(1, 'loop'), h(0xB570), *state_address(),
        literal(0, ACTIVE), h(0x7800, 0x1C06), *_call(member),
        h(0x2800), branch(0, 'restore'), h(0x42A1), branch(1, 'restore'),
        h(0x882A, 0x4202), branch(0, 'restore'), h(0x1C30), *_call(apply),
        label('restore'), h(0xBC70, 0xBC08, 0x469E),
        *tail(LEVEL_RESUME), label('loop'), *tail(LEVEL_LOOP), *call_return(),
    ])


def level_hook(address):
    return struct.pack('<HHI', 0x4B00, 0x4718, address + 1)


def calculate_code():
    # r0 owns a temporary copy and r1 points to Hero base stats. Enter the
    # native CalculateMonStats continuation with its exact private frame.
    return _assemble([
        h(0xB5F0, 0x4644, 0x465F, 0x4656, 0x464D, 0xB4F0, 0xB087, 0x4680),
        literal(2, SPECIES), h(0x9201, 0x00D4, 0x9100),
        literal(3, SPECIES * 28), h(0x1ACB, 0x9302), *tail(CALCULATE_CONTINUE),
    ])


def apply_code(calculate, stats):
    # r0 battler and r1 original Pokemon*. The 100-byte buffer is natively
    # aligned and the copy owns every write by the stock stat calculator.
    return _assemble([
        h(0xB530, 0xB099, 0x2458, 0x4344), literal(5, MONS), h(0x1964, 0x4668, 0x2264),
        *_call(MEMCPY), h(0x4668), literal(1, stats), *_call(calculate),
        h(0xA916,
          0x8848, 0x8060,  # Attack: party+90 -> battle+2
          0x8888, 0x80A0,  # Defense: party+92 -> battle+4
          0x8908, 0x8120,  # Special Attack: party+96 -> battle+8
          0x8948, 0x8160,  # Special Defense: party+98 -> battle+10
          0xB019, 0xBD30),
        *call_return(),
    ])


def programs(addresses):
    result = {
        'withdraw': withdraw_code(addresses['member']),
        'arrive': arrive_code(addresses['member'], addresses['apply']),
        'refresh': refresh_code(addresses['member'], addresses['apply']),
        'member': member_code(),
        'apply': apply_code(addresses['calculate'], addresses['hero_stats']),
        'calculate': calculate_code(),
        'hero_stats': HERO_STATS + b'\x0B\x0B',
        'description': encode_text(DESCRIPTION),
    }
    result['withdraw'] += MAGIC + struct.pack(f'<{len(PARTS)}I', *(addresses[key] for key in PARTS))
    return result


def storage_entry():
    return native_cud_chew.storage_entry(SIZE)


def _storage_site(rom):
    owner = battle_party_tail
    raw = rom.read(owner.HOOK, 8)
    if raw in (owner.SOURCE_BEFORE, owner.BEFORE):
        return None
    at = struct.unpack_from('<I', raw, 4)[0] - GBA_BASE - 1
    if at < 0 or at % 4 or raw != owner.hook(at) or (at, at + 32) not in rom.allocations:
        raise RomError('Zero to Hero battle heap owner differs')
    return at


def approved_storage(rom):
    return native_cud_chew.storage_size(rom) >= SIZE


def _rules():
    root = Path(__file__).resolve().parents[2] / 'references/ue56-upstream'
    source = (root / 'src/data/pokemon/form_change_tables.h').read_text(encoding='utf8')
    needle = source.index('static const struct FormChange sPalafinZeroFormChangeTable[]')
    body = source[needle:source.index('};', needle)]
    species = (root / 'src/data/pokemon/species_info/gen_9_families.h').read_bytes()
    if (hashlib.sha256(species).hexdigest() != '652cb3d1bbf2968d2e91a8ff7cad7274b15ac8fce3708efc3158c261b23217c1'
            or '{FORM_CHANGE_BATTLE_SWITCH_OUT, SPECIES_PALAFIN_HERO}' not in body
            or '{FORM_CHANGE_END_BATTLE,        SPECIES_PALAFIN_ZERO}' not in body):
        raise RomError('Zero to Hero pinned form data or lifecycle differs')


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256:
        raise RomError('Zero to Hero source fingerprint differs')
    _rules()
    for site, original in HOOKS.items():
        if struct.unpack_from('<I', rom.source, site)[0] != original:
            raise RomError('Zero to Hero native script command differs')
        if not rom._writable(site, site + 4):
            rom.authorize(site, site + 4, 'Native Zero to Hero battle switch lifecycle')
    if rom.source[LEVEL_REFRESH:LEVEL_REFRESH + 8] != LEVEL_BEFORE:
        raise RomError('Zero to Hero native active level stat refresh differs')
    if not rom._writable(LEVEL_REFRESH, LEVEL_REFRESH + 8):
        rom.authorize(LEVEL_REFRESH, LEVEL_REFRESH + 8, 'Preserve battle form through native level stat refresh')


def _dependencies(rom):
    if rom.sha256 != VERIFIED_SHA256:
        raise RomError('Zero to Hero source fingerprint differs')
    reuse = native_reuse_abilities
    ability_hook = reuse.HOOKS[0]
    ability_original = reuse.BEFORE[0]
    if rom.read(ability_hook, len(ability_original)) != ability_original:
        runtime, offsets = reuse._parts()
        owner = rom.pointer(ability_hook + 4) - 1
        if ((owner, owner + len(runtime)) not in rom.allocations
                or rom.read(owner, len(runtime)) != runtime
                or any(rom.read(site, 8) != reuse.hook(owner + offset)
                       for site, offset in zip(reuse.HOOKS, offsets))
                or rom.read(reuse.RECORD, 2) != reuse.RECORD_AFTER):
            raise RomError('Zero to Hero requires the complete native ability-query owner')
    for start, end in DEPENDENCIES:
        current = bytearray(rom.read(start, end - start))
        if start <= ability_hook < end:
            offset = ability_hook - start
            current[offset:offset + len(ability_original)] = ability_original
        if end == LEVEL_REFRESH and current != rom.source[start:end]:
            from . import native_transform_level_stats as transform
            if transform.approved_references(rom):
                offset = transform.HOOK - start
                current[offset:offset + len(transform.BEFORE)] = transform.BEFORE
        if start == LEVEL_REFRESH + 8 and current != rom.source[start:end]:
            from . import native_mega_feraligatr as feraligatr
            if feraligatr.native_dependency_hooks(rom):
                current = feraligatr._NativeView(rom).read(start, end - start)
        if start == 0x1F03AB8 and current != rom.source[start:end]:
            from . import native_oinkologne_form as oinkologne
            current = oinkologne.stat_calculator_view(rom)
        if current != rom.source[start:end]:
            raise RomError(f'Zero to Hero native dependency differs at {start:#x}')
    native_ability_restrictions.approved_native_dependency(rom)
    if (decode_text(rom.read(rom.pointer(0x1C0) + ABILITY * 13, 13)).strip() != '全能变身'
            or rom.read(rom.pointer(0x1BC) + SPECIES * 28, 6) != ZERO_STATS):
        raise RomError('Zero to Hero original species stats or ability identity differs')


def _uninstalled(rom):
    return (all(rom.read(site, 4) == struct.pack('<I', original) for site, original in HOOKS.items())
            and rom.read(LEVEL_REFRESH, 8) == LEVEL_BEFORE)


def description_cell(rom):
    return rom.pointer(0x1C4) + ABILITY * 4


def _owner(rom):
    _dependencies(rom)
    if not approved_storage(rom):
        raise RomError('Zero to Hero requires its exact 0x150 battle heap')
    at = rom.pointer(OUTGOING) - 1
    directory = rom.read(at + len(withdraw_code(0)), len(MAGIC) + len(PARTS) * 4)
    if not directory.startswith(MAGIC):
        raise RomError('Zero to Hero runtime directory differs')
    addresses = dict(zip(PARTS, struct.unpack_from(f'<{len(PARTS)}I', directory, len(MAGIC))))
    if addresses['withdraw'] != GBA_BASE + at or len(set(addresses.values())) != len(addresses):
        raise RomError('Zero to Hero runtime addresses differ')
    for key, blob in programs(addresses).items():
        start = addresses[key] - GBA_BASE
        if (start % 4 or (start, start + len(blob)) not in rom.allocations
                or (not matches_text(rom, start, blob) if key == 'description'
                    else rom.read(start, len(blob)) != blob)):
            raise RomError(f'Zero to Hero owned {key} differs')
    if (rom.pointer(INCOMING) + GBA_BASE != addresses['arrive'] + 1
            or rom.read(LEVEL_REFRESH, 8) != level_hook(addresses['refresh'])
            or rom.pointer(description_cell(rom)) + GBA_BASE != addresses['description']):
        raise RomError('Zero to Hero incoming dispatch, level refresh or description differs')
    return addresses


def approved_references(rom):
    try:
        addresses = _owner(rom)
        references = {OUTGOING: addresses['withdraw'] + 1, INCOMING: addresses['arrive'] + 1,
                      LEVEL_REFRESH + 4: addresses['refresh'] + 1,
                      description_cell(rom): addresses['description']}
        # The two generated blocks refer to the same owned stats row.
        stats = addresses['hero_stats']
        blobs = programs(addresses)
        for key in ('withdraw', 'apply'):
            blob = blobs[key]
            for offset in range(0, len(blob) - 3, 4):
                if struct.unpack_from('<I', blob, offset)[0] == stats:
                    references[addresses[key] - GBA_BASE + offset] = stats
        return references
    except (RomError, ValueError, struct.error):
        return {}


def validate(project):
    try:
        if not _uninstalled(project.rom):
            _owner(project.rom)
        elif native_cud_chew.storage_size(project.rom) == SIZE:
            raise RomError('Zero to Hero battle storage is reserved without the switch runtime')
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Zero to Hero: {error}'}]


def install(project):
    rom = project.rom
    authorize(rom)
    _dependencies(rom)
    size = native_cud_chew.storage_size(rom)
    at = _storage_site(rom)
    desc = description_cell(rom)
    original_text = encode_text('效果待实现')
    if (not _uninstalled(rom) or at is None or size not in (native_cud_chew.SIZE, MERGED_SIZE)
            or project.adapter.get_record('species', SPECIES)['name'].strip() != '海豚侠'
            or rom.read(rom.pointer(desc), len(original_text)) != original_text):
        raise RomError('Zero to Hero needs the original switch handlers, Palafin and an exact supported heap')
    if size == MERGED_SIZE:
        from . import champions_freeze
        champions_freeze._owner(rom)
    sizes = {key: len(data) for key, data in programs(dict.fromkeys(PARTS, 0)).items()}
    with rom.transaction('Apply Palafin Hero stats through the native battle switch and stat calculator'):
        if size == native_cud_chew.SIZE:
            rom.write(at, storage_entry())
        addresses = {key: GBA_BASE + _allocate_best(rom, sizes[key], 0, len(rom.data))
                     for key in sorted(PARTS, key=sizes.get, reverse=True)}
        for key, blob in programs(addresses).items():
            rom.write(addresses[key] - GBA_BASE, blob)
        rom.write_pointer(OUTGOING, addresses['withdraw'] - GBA_BASE + 1)
        rom.write_pointer(INCOMING, addresses['arrive'] - GBA_BASE + 1)
        rom.write(LEVEL_REFRESH, level_hook(addresses['refresh']))
        rom.write_pointer(desc, addresses['description'] - GBA_BASE)
        _owner(rom)
    return {'ability': ABILITY, 'species': SPECIES, 'battle_heap_size': max(SIZE, size),
            'state_offset': STATE, 'runtime_bytes': sum(sizes.values()), 'addresses': addresses,
            'hero_base_stats': list(HERO_STATS), 'display': 'reuse existing Palafin appearance'}
