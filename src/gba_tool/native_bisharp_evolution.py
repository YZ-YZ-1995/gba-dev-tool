"""Track the Bisharp that delivers a finishing blow to a wild Crest holder."""

import hashlib
from pathlib import Path
import struct

from . import leaders_crest, native_primeape_evolution as primeape, native_rage_fist
from .adapters import encode_text
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .shop_descriptions import matches_replacement
from .wind_abilities import _assemble, _call, _jump


SPECIES, TARGET, ITEM = leaders_crest.SPECIES, leaders_crest.TARGET, leaders_crest.ITEM
METHOD, REQUIRED_KOS, TAG = 0x22, 3, 0xB5C0
ROW = {'method': METHOD, 'qualifier': 0, 'parameter': ITEM, 'target': TARGET, 'auxiliary': 0}
RECORD = struct.pack('<BBHHH', METHOD, 0, ITEM, TARGET, 0) + bytes(32)
DESCRIPTION = '劈斩司令击倒3只携带此物的同类后升级进化。'
HP_HOOK, EVO_HOOK = 0x1D77150, 0x1F0824C
HP_BEFORE, EVO_BEFORE = bytes.fromhex('0949d509'), bytes.fromhex('0c58f009')
BATTLE_FLAGS, EXEC, CURSOR, HIT_MARKER = 0x02022FEC, 0x02024068, 0x02024214, 0x02024280
ATTACKER, MONS, ENEMY = 0x0202420B, primeape.BATTLE_MONS, 0x02024744
DAMAGE, ABSENT = 0x020241F0, 0x02024210
EXCLUDED_BATTLES = primeape.EXCLUDED_BATTLES | 0x288  # Plus trainer, Safari and tutorial.
PASSIVE_HP_UPDATE = 0x00100000
ENCOUNTER = (34, 41)
PAYLOAD, SLOT, ORIGINAL = 0x9F4230, 7, 71


def _find_ko():
    # R4 receives the actual party record and R5 receives the target's live
    # BattleMon. A zero R4 means this invocation cannot earn a count.
    return _assemble([
        ('ldr', 0, EXEC), ('h', 0x6800, 0x2800), ('b', 1, 'ineligible'),
        ('ldr', 0, BATTLE_FLAGS), ('h', 0x6804), ('ldr', 1, EXCLUDED_BATTLES),
        ('h', 0x4221), ('b', 1, 'ineligible'),
        ('ldr', 0, HIT_MARKER), ('h', 0x6800), ('ldr', 1, PASSIVE_HP_UPDATE),
        ('h', 0x4208), ('b', 1, 'ineligible'),
        ('ldr', 0, DAMAGE), ('h', 0x6800, 0x2800), ('b', 13, 'ineligible'),
        ('ldr', 0, CURSOR), ('h', 0x6800, 0x7840, 0x2800), ('b', 1, 'ineligible'),
        ('ldr', 0, ATTACKER), ('h', 0x7806, 0x7847, 0x2E03), ('b', 8, 'ineligible'),
        ('h', 0x2F03), ('b', 8, 'ineligible'), ('ldr', 0, ABSENT),
        ('h', 0x7800, 0x2101, 0x40B9, 0x4208), ('b', 1, 'ineligible'),
        ('ldr', 0, primeape.POSITIONS), ('h', 0x5D81, 0x5DC2, 0x2903), ('b', 8, 'ineligible'),
        ('h', 0x2A03), ('b', 8, 'ineligible'),
        ('h', 0x2301, 0x4219), ('b', 1, 'ineligible'), ('h', 0x421A), ('b', 0, 'ineligible'),
        ('h', 0x2902), ('b', 1, 'positions'), ('ldr', 3, primeape.PARTNER_BATTLE),
        ('h', 0x421C), ('b', 1, 'ineligible'),
        ('label', 'positions'), ('ldr', 3, MONS),
        ('h', 0x2058, 0x4370, 0x18C0, 0x8801), ('ldr', 2, SPECIES),
        ('h', 0x4291), ('b', 1, 'ineligible'),
        ('h', 0x2558, 0x437D, 0x18ED, 0x8D28, 0x2800), ('b', 0, 'ineligible'),
        ('h', 0x8DE8), ('ldr', 1, ITEM), ('h', 0x4288), ('b', 1, 'ineligible'),
        ('ldr', 0, primeape.PARTY_INDEXES), ('h', 0x0079, 0x5A41, 0x2905), ('b', 8, 'ineligible'),
        ('h', 0x2264, 0x434A), ('ldr', 1, ENEMY), ('h', 0x1852, 0x8C12),
        ('ldr', 1, SPECIES), ('h', 0x428A), ('b', 1, 'ineligible'),
        ('h', 0x0071, 0x5A41, 0x2905), ('b', 8, 'ineligible'),
        ('h', 0x2464, 0x434C), ('ldr', 0, primeape.PARTY),
        ('h', 0x1824, 0x8C20), ('ldr', 1, SPECIES), ('h', 0x4288), ('b', 1, 'ineligible'),
        ('h', 0x7CE0, 0x2107, 0x4008, 0x2802), ('b', 1, 'ineligible'),
        ('h', 0x4770), ('label', 'ineligible'), ('h', 0x2400, 0x4770),
    ])


def _hp_command(find_at):
    # Native runs exactly once. A transition from nonzero HP to zero is the
    # finishing blow. Substitute, immunity and previously fainted targets fail.
    load_progress = 0x8821 | (primeape.STORAGE // 2) << 6
    store_progress = 0x8021 | (primeape.STORAGE // 2) << 6
    return _assemble([
        ('h', 0xB5F0), *_call(find_at), *_call(0x09D54909),
        ('h', 0x2C00), ('b', 0, 'done'), ('h', 0x8D28, 0x2800), ('b', 1, 'done'),
        ('h', load_progress, 0x2900), ('ldr', 2, TAG), ('b', 1, 'tagged'),
        ('h', 0x0011), ('b', 14, 'add'),
        ('label', 'tagged'), ('h', 0x4291), ('b', 9, 'done'),
        ('h', 0x3200 | REQUIRED_KOS, 0x4291), ('b', 2, 'done'),
        ('label', 'add'), ('h', 0x3101, store_progress),
        ('label', 'done'), ('h', 0xBDF0), ('label', 'call'), ('h', 0x4718),
    ])


def _check_evolution():
    load_progress = 0x8800 | (primeape.STORAGE // 2) << 6
    return _assemble([
        ('h', 0xB40F, 0x4662), ('ldr', 0, SPECIES), ('h', 0x4282), ('b', 1, 'other'),
        ('h', 0x6828), ('ldr', 1, int.from_bytes(RECORD[:4], 'little')),
        ('h', 0x4288), ('b', 1, 'other'), ('h', 0x6868), ('ldr', 1, TARGET),
        ('h', 0x4288), ('b', 1, 'other'),
        ('h', 0x4650, load_progress), ('ldr', 1, TAG + REQUIRED_KOS),
        ('h', 0x4288), ('b', 1, 'failed'), ('h', 0xBC0F), *_jump(0x09F055F6),
        ('label', 'failed'), ('h', 0xBC0F), *_jump(0x09F05628),
        ('label', 'other'), ('h', 0xBC0F), *_jump(0x09F0580C),
    ])


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256 or rom.source[HP_HOOK:HP_HOOK + 4] != HP_BEFORE
            or rom.source[EVO_HOOK:EVO_HOOK + 4] != EVO_BEFORE):
        raise RomError('Native Bisharp evolution requires the verified dispatch source')
    for site in (HP_HOOK, EVO_HOOK):
        if not rom._writable(site, site + 4):
            rom.authorize(site, site + 4, 'Bisharp finishing blow and evolution dispatch')


def _owned_at(rom, site, offset, code):
    if offset & 3 or (offset, offset + len(code)) not in rom.allocations or rom.read(offset, len(code)) != code:
        raise RomError(f'Native Bisharp evolution runtime differs at {site:#x}')


def approved_hp_dispatch(rom):
    if rom.read(HP_HOOK, 4) == HP_BEFORE:
        return False
    if rom.sha256 != VERIFIED_SHA256:
        raise RomError('Native Bisharp evolution source differs')
    primeape.owner(rom)
    if not native_rage_fist.approved_native_dependency(rom):
        raise RomError('Bisharp evolution requires the native HP writer and Rage Fist owner')
    hp_at = rom.pointer(HP_HOOK) - 1
    prototype = _hp_command(GBA_BASE)
    find_at = rom.pointer(hp_at + len(prototype) - 12) - 1
    _owned_at(rom, HP_HOOK, hp_at, _hp_command(GBA_BASE + find_at))
    _owned_at(rom, HP_HOOK, find_at, _find_ko())
    return True


def owner(project):
    rom, adapter = project.rom, project.adapter
    if not approved_hp_dispatch(rom):
        raise RomError('Native Bisharp evolution HP command is missing')
    check_at = rom.pointer(EVO_HOOK)
    _owned_at(rom, EVO_HOOK, check_at, _check_evolution())
    table = rom.pointer(0x6D140)
    if rom.read(table + SPECIES * 40, len(RECORD)) != RECORD:
        raise RomError('Bisharp’s native level evolution row differs')
    leaders_crest._identity(project)
    text = rom.pointer(project.item_addition.offset + ITEM * 44 + 20)
    if (adapter.get_record('items', ITEM)['description'] != DESCRIPTION
            and not matches_replacement(rom, ITEM, text, encode_text(DESCRIPTION))):
        raise RomError('Leader’s Crest native evolution description differs')
    if (adapter.get_record('species', SPECIES)['items'] != [ITEM, ITEM]
            or adapter.get_record('species', leaders_crest.CARRIER)['items'] != [0, ITEM]):
        raise RomError('Leader’s Crest acquisition differs')
    wild = project.wild_encounters
    encounter = wild._tables.get(PAYLOAD)
    if (not encounter or not encounter['candidate_eligible'] or encounter['maps'] != [ENCOUNTER]
            or wild._species(encounter)[SLOT] != SPECIES):
        raise RomError('Wild Bisharp encounter differs')
    return check_at


def validate(project):
    rom = project.rom
    try:
        if rom.read(HP_HOOK, 4) == HP_BEFORE and rom.read(EVO_HOOK, 4) == EVO_BEFORE:
            table = rom.pointer(0x6D140)
            rows = rom.read(table + SPECIES * 40, len(RECORD))
            if any(row[0] == METHOD and row[3] == TARGET for row in struct.iter_unpack('<BBHHH', rows)):
                raise RomError('Bisharp’s count-based evolution is present without its runtime')
        else:
            owner(project)
    except (RomError, AttributeError, ValueError, KeyError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Bisharp evolution: {error}'}]
    return []


def install(project):
    rom, adapter, wild = project.rom, project.adapter, project.wild_encounters
    authorize(rom)
    primeape.owner(rom)
    if not native_rage_fist.approved_native_dependency(rom):
        raise RomError('Bisharp evolution requires the verified native HP command')
    if rom.read(HP_HOOK, 4) != HP_BEFORE or rom.read(EVO_HOOK, 4) != EVO_BEFORE:
        raise RomError('Bisharp evolution requires the original dispatch entries')
    leaders_crest._identity(project)
    rows = adapter.get_record('evolutions', SPECIES)['evolutions']
    if rows[:3] != leaders_crest.rows() or any(any(row.values()) for row in rows[3:]):
        raise RomError('Bisharp’s verified historical evolution rows differ')
    if adapter.get_record('species', SPECIES)['items'] != [0, 0]:
        raise RomError('Bisharp already has held items')
    encounter = wild._tables.get(PAYLOAD)
    if not encounter or not encounter['candidate_eligible'] or encounter['maps'] != [ENCOUNTER]:
        raise RomError('Wild Bisharp requires the private reviewed land table')
    species = wild._species(encounter)
    if species[SLOT] != ORIGINAL or species.count(ORIGINAL) < 2 or SPECIES in species:
        raise RomError('Wild Bisharp requires the original duplicate slot')
    path = Path(__file__).resolve().parents[2] / 'references/ue56-upstream/src/data/pokemon/species_info/gen_5_families.h'
    reference = path.read_bytes()
    if (hashlib.sha256(reference).hexdigest() != 'd4d8412de615d6cc957256c6d3074bef590eee636d99ccee3259d131a89232ad'
            or b'{IF_DEFEAT_X_WITH_ITEMS, SPECIES_BISHARP, ITEM_LEADERS_CREST, 3}' not in reference):
        raise RomError('Pinned Bisharp evolution rule differs')
    find, evo, description = _find_ko(), _check_evolution(), encode_text(DESCRIPTION)
    with rom.transaction('Count Bisharp finishing blows on wild Leader’s Crest holders'):
        find_at = _allocate_best(rom, len(find), 0, len(rom.source))
        hp = _hp_command(GBA_BASE + find_at)
        hp_at = _allocate_best(rom, len(hp), 0, len(rom.source))
        evo_at = _allocate_best(rom, len(evo), 0, len(rom.source))
        text_at = _allocate_best(rom, len(description), 0, len(rom.source))
        for at, data in ((find_at, find), (hp_at, hp), (evo_at, evo), (text_at, description)):
            rom.write(at, data)
        rom.write_pointer(HP_HOOK, hp_at + 1)
        rom.write_pointer(EVO_HOOK, evo_at)
        rom.write(PAYLOAD + SLOT * 4 + 2, struct.pack('<H', SPECIES))
        adapter.update_record('species', SPECIES, {'items': [ITEM, ITEM]})
        adapter.update_record('evolutions', SPECIES, {'evolutions': [ROW]})
        rom.write_pointer(project.item_addition.offset + ITEM * 44 + 20, text_at)
        owner(project)
    return {'species': SPECIES, 'target': TARGET, 'item': ITEM, 'defeats': REQUIRED_KOS,
            'map': ENCOUNTER, 'slot': SLOT, 'runtime_bytes': len(find) + len(hp) + len(evo), 'extra_ram': 0}
