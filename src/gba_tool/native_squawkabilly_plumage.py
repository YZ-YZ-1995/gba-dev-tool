"""Persist newly encountered Squawkabilly plumage in its native box record."""

from hashlib import sha256
import struct

from .adapters import decode_text
from .dragonize import _allocate_best
from .native_primeape_evolution import STORAGE
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call, _jump, hook


SPECIES, TAG, SHEER_FORCE = 1225, 0x53C0, 125
WILD_RETURN, ABILITY = 0x1F061AC, 0x6B6F4
BEFORE = {WILD_RETURN: bytes.fromhex('06b01cbc90469946'), ABILITY: bytes.fromhex('011c0906090e201c')}
WILD_ENTRY, ENEMY = 0xB4E68, 0x02024744
HABITAT, WILD_SLOT, WILD_CELL, STOCK_DUPLICATE = (34, 41), 6, 0x9F424A, 0x9F4256
SOURCE_HASH = '652cb3d1bbf2968d2e91a8ff7cad7274b15ac8fce3708efc3158c261b23217c1'
ABI = struct.Struct('<8s3I')
SIGNATURE = b'SQWFORM1'
ROAMING_ABILITY = b'SQWFORM2'
GROUPS_WILD_MAGIC = b'PWOPWLD2'


def _stamp(tauros=0, tatsugiri=0, tea=0, roaming=0, gourgeist=0, wooper=0, *, groups=False):
    # r5 is the newly constructed wild mon. Use the upper PID bits without a second RNG draw.
    routes = tuple(target for target in (tauros, tatsugiri, tea, roaming, gourgeist, wooper) if target)
    plumage = [('h', 0x6828, 0x0FC0 if groups else 0x0F80), ('b', 0, 'return')]
    if groups:
        # The old top two bits yielded tags zero, blue, yellow and white.
        # Keep their original 50/50 split by writing only the yellow tag.
        plumage.append(('h', 0x0040))
    return _assemble([
        ('h', 0xB403, 0x8C28), ('ldr', 1, SPECIES), ('h', 0x4288), ('b', 1, 'return'),
        ('h', 0x8828 | (STORAGE // 2 << 6), 0x2800), ('b', 1, 'return'),
        *plumage,
        ('ldr', 1, TAG), ('h', 0x1840, 0x8028 | (STORAGE // 2 << 6)),
        ('label', 'return'),
        *[part for target in routes for part in (('h', 0x0028), *_call(target))],
        ('h', 0xBC03, 0xB006, 0xBC1C, 0x4690, 0x4699, 0x46A2, 0xBDF0),
        *((('label', 'call'), ('h', 0x4718)) if routes else ()),
    ])


def _ability(oinkologne=0, tauros=0, roaming=False):
    # Native r4 holds species, r5 is the original mon, and r0 is its ability slot.
    tauros_check = [
        ('label', 'other_species'), ('h', 0x2C80), ('b', 1, 'native'),
        ('h', 0xB403, 0x0028), *_call(tauros), ('h', 0x2800, 0xBC03), ('b', 0, 'native'),
        ('ldr', 0, 366), ('b', 14, 'last_ability'),
    ] if tauros else []
    resume = _jump(oinkologne) if oinkologne else [('h', 0x0020), *_jump(GBA_BASE + ABILITY + 8)]
    roaming_check = []
    if roaming:
        from . import native_gimmighoul_roaming as ghoul

        roaming_check = [
            ('ldr', 2, ghoul.SPECIES), ('h', 0x4294), ('b', 1, 'other_form'),
            ('h', 0x882A | (STORAGE // 2 << 6)), ('ldr', 3, ghoul.TAG), ('h', 0x429A),
            ('b', 1, 'other_form'), ('h', 0x2000 | ghoul.RUN_AWAY), ('b', 14, 'last_ability'),
            ('label', 'other_form'),
        ]
    return _assemble([
        *roaming_check,
        ('h', 0x0001, 0x0609, 0x0E09, 0x2902), ('b', 1, 'native'),
        ('ldr', 2, SPECIES), ('h', 0x4294), ('b', 1, 'other_species' if tauros else 'native'),
        ('h', 0x882A | (STORAGE // 2 << 6)), ('ldr', 3, TAG + 2),
        ('h', 0x1AD2, 0x2A01), ('b', 8, 'native'),
        ('h', 0x2000 | SHEER_FORCE), ('label', 'last_ability'), ('ldr', 3, 0x0203F008), ('h', 0x8018),
        *_jump(GBA_BASE + ABILITY + 12),
        *tauros_check, ('label', 'native'), *resume,
        *((('label', 'call'), ('h', 0x4718)) if tauros else ()),
    ])


def _source(rom):
    if (rom.sha256 != VERIFIED_SHA256
            or any(rom.source[at:at + len(before)] != before for at, before in BEFORE.items())):
        raise RomError('Squawkabilly requires the verified wild generator and mon ability paths')


def _dependencies(rom):
    _source(rom)
    for start, end in ((WILD_ENTRY, WILD_ENTRY + 8), (0x1F060F8, WILD_RETURN),
                       (WILD_RETURN + 8, 0x1F06248), (0x6B6D8, ABILITY), (ABILITY + 8, 0x6B70A)):
        if rom.read(start, end - start) != rom.source[start:end]:
            raise RomError('Squawkabilly native form dependency differs')
    ability_names = rom.pointer(0x1C0)
    ability_row = rom.pointer(0x1D73A50) + 6 * SPECIES
    if (rom.read(ability_row, 6) != struct.pack('<3H', 22, 55, 62)
            or decode_text(rom.read(ability_names + 13 * SHEER_FORCE, 13)).strip() != '强行'):
        raise RomError('Squawkabilly or Sheer Force identity differs')


def authorize(rom):
    _source(rom)
    for at, before in BEFORE.items():
        if not rom._writable(at, at + len(before)):
            rom.authorize(at, at + len(before), 'Squawkabilly saved plumage')


def _tauros(rom):
    from . import native_tauros_form

    installed = native_tauros_form.routes(rom)
    return (installed['wild'], installed['tag']) if installed else (0, 0)


def _owned_code(rom, site, code, current=None):
    current = rom.read(site, 8) if current is None else current
    at = struct.unpack_from('<I', current, 4)[0] - GBA_BASE - 1
    if (current != hook(at) or (at, at + len(code)) not in rom.allocations
            or rom.read(at, len(code)) != code):
        raise RomError('Squawkabilly installed form program differs')
    return at


def _wild_owner(rom, tauros):
    from . import native_artisan_tea as tea, native_gimmighoul_roaming as ghoul, native_tatsugiri_pose as poses
    from . import native_gourgeist_sizes as gourgeist
    from . import native_paldean_wooper_wild as wooper

    old = _stamp(tauros)
    start = rom.pointer(WILD_RETURN + 4) - 1
    end = dict(rom.allocations).get(start, start)
    if end - start == len(old):
        return _owned_code(rom, WILD_RETURN, old), {}
    wooper_magics = (wooper.WILD_MAGIC, GROUPS_WILD_MAGIC)
    with_wooper = (end - start >= wooper.WILD_DIRECTORY.size
                   and rom.read(end - wooper.WILD_DIRECTORY.size, 8) in wooper_magics)
    directory = wooper.WILD_DIRECTORY if with_wooper else gourgeist.WILD_DIRECTORY
    size = directory.size
    known = wooper_magics if with_wooper else (gourgeist.WILD_MAGIC, gourgeist.FAMILY_WILD_MAGIC)
    if end - start >= size and rom.read(end - size, 8) in known:
        trailer = rom.read(end - size, size)
        magic, tatsugiri, stamp, roaming, sizes, *habitat = directory.unpack(trailer)
        installed = poses._recognize(rom, tatsugiri)
        installed['tea'] = tea.recognize_wild(rom, stamp)
        installed['roaming'] = ghoul.recognize_wild(rom, roaming)
        installed['gourgeist'] = gourgeist.recognize_wild(rom, sizes, magic != gourgeist.WILD_MAGIC)
        if habitat:
            installed['wooper'] = wooper.recognize_wild(rom, habitat[0])
        code = _stamp(tauros, installed['wild'], stamp, installed['roaming']['wild'],
                      installed['gourgeist']['wild'], *habitat, groups=magic == GROUPS_WILD_MAGIC)
        return _owned_code(rom, WILD_RETURN, code + trailer), installed
    if end - start >= ghoul.DIRECTORY.size and rom.read(end - ghoul.DIRECTORY.size, 8) == ghoul.MAGIC:
        trailer = rom.read(end - ghoul.DIRECTORY.size, ghoul.DIRECTORY.size)
        _, tatsugiri, stamp, tag = ghoul.DIRECTORY.unpack(trailer)
        installed = poses._recognize(rom, tatsugiri)
        installed['tea'] = tea.recognize_wild(rom, stamp)
        installed['roaming'] = ghoul.recognize_wild(rom, tag)
        code = _stamp(tauros, installed['wild'], stamp, installed['roaming']['wild'])
        return _owned_code(rom, WILD_RETURN, code+trailer), installed
    if end - start >= tea.DIRECTORY.size and rom.read(end - tea.DIRECTORY.size, 8) == tea.MAGIC:
        trailer = rom.read(end - tea.DIRECTORY.size, tea.DIRECTORY.size)
        _, tag, stamp = tea.DIRECTORY.unpack(trailer)
        installed = poses._recognize(rom, tag)
        installed['tea'] = tea.recognize_wild(rom, stamp)
        return _owned_code(rom, WILD_RETURN, _stamp(tauros, installed['wild'], stamp) + trailer), installed
    if end - start < poses.DIRECTORY.size:
        raise RomError('The shared wild generator is not a registered allocation')
    trailer = rom.read(end - poses.DIRECTORY.size, poses.DIRECTORY.size)
    magic, tag = poses.DIRECTORY.unpack(trailer)
    if magic != poses.MAGIC:
        raise RomError('The shared wild form routes differ')
    installed = poses._recognize(rom, tag)
    return _owned_code(rom, WILD_RETURN, _stamp(tauros, installed['wild']) + trailer), installed


def _ability_owner(rom):
    from .native_bloodmoon_ursaluna import effective_hook

    current = effective_hook(rom, ABILITY, rom.read(ABILITY, 8))
    if current == BEFORE[ABILITY]:
        return None
    at = struct.unpack_from('<I', current, 4)[0] - GBA_BASE - 1
    end = dict(rom.allocations).get(at)
    if end is None or end - at < ABI.size:
        return None
    trailer = rom.read(end - ABI.size, ABI.size)
    magic, oinkologne, wild, tag = ABI.unpack(trailer)
    if magic not in (SIGNATURE, ROAMING_ABILITY):
        return None
    if (wild, tag) != _tauros(rom):
        raise RomError('The shared wild and ability form routes differ')
    if oinkologne:
        from . import native_oinkologne_form as oink

        prior = oinkologne - GBA_BASE
        previous = oink._ability()
        if (prior, prior + len(previous)) not in rom.allocations or rom.read(prior, len(previous)) != previous:
            raise RomError('The shared ability fallback is not the installed Oinkologne owner')
    return (_owned_code(rom, ABILITY, _ability(oinkologne, tag, magic == ROAMING_ABILITY) + trailer, current),
            oinkologne, wild)


def has_roaming_ability(rom):
    installed = _ability_owner(rom)
    if installed:
        start = installed[0]
        end = dict(rom.allocations)[start]
        return rom.read(end-ABI.size, 8) == ROAMING_ABILITY
    return False


def owner(rom):
    if rom.read(WILD_RETURN, 8) == BEFORE[WILD_RETURN]:
        return {}
    _dependencies(rom)
    if (rom.read(WILD_CELL, 2) != struct.pack('<H', SPECIES)
            or rom.read(STOCK_DUPLICATE - 2, 4) != struct.pack('<BBH', 50, 50, 71)):
        raise RomError('Squawkabilly forest slot or its retained duplicate differs')
    installed = _ability_owner(rom)
    if installed is None:
        raise RomError('The shared ability owner is missing')
    ability, _, wild = installed
    return {ABILITY: ability, WILD_RETURN: _wild_owner(rom, wild)[0]}


def validate(project):
    try:
        owner(project.rom)
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': str(error)}]


def install_groups(project):
    from .native_paldean_wooper_wild import WILD_DIRECTORY, WILD_MAGIC

    rom = project.rom
    active = owner(rom)
    if not active:
        raise RomError('Squawkabilly two-group generation requires saved wild forms')
    start = active[WILD_RETURN]
    end = dict(rom.allocations)[start]
    magic, pose, tea, roaming, sizes, wooper = WILD_DIRECTORY.unpack(rom.read(end-WILD_DIRECTORY.size, WILD_DIRECTORY.size))
    if magic != WILD_MAGIC:
        raise RomError('Squawkabilly two-group generation requires the original Wooper wild directory')
    tauros, _ = _tauros(rom)
    _, routes = _wild_owner(rom, tauros)
    code = _stamp(tauros, routes['wild'], tea, routes['roaming']['wild'], routes['gourgeist']['wild'],
                  wooper, groups=True)
    program = code + WILD_DIRECTORY.pack(GROUPS_WILD_MAGIC, pose, tea, roaming, sizes, wooper)
    with rom.transaction('Generate only the two Squawkabilly ability groups'):
        rom.release(start, end)
        at = _allocate_best(rom, len(program), 0, len(rom.data))
        rom.write(at, program)
        rom.write(WILD_RETURN, hook(at))
        owner(rom)
    return {'wild_handler': at, 'runtime_bytes': len(program), 'net_bytes': len(program)-(end-start)}


def install(project):
    from .gen9_assets import SOURCE_ROOT
    from . import native_oinkologne_form as oink
    from .native_dlc_end_encounters import _slot

    source = SOURCE_ROOT / 'src/data/pokemon/species_info/gen_9_families.h'
    if sha256(source.read_bytes()).hexdigest() != SOURCE_HASH:
        raise RomError('Pinned Squawkabilly form source differs')
    rom = project.rom
    authorize(rom)
    if owner(rom):
        raise RomError('Squawkabilly form support is already installed')
    previous = oink._owner(rom).get(ABILITY) if rom.read(ABILITY, 8) != BEFORE[ABILITY] else None
    fallback = GBA_BASE + previous if previous is not None else 0
    wild, tag = _tauros(rom)
    programs = {WILD_RETURN: _stamp(wild), ABILITY: _ability(fallback, tag) + ABI.pack(SIGNATURE, fallback, wild, tag)}
    _slot(project, WILD_CELL, WILD_SLOT, HABITAT, (50, 50), 71, 71)
    with rom.transaction('Record wild Squawkabilly plumage and select its native hidden ability'):
        size = 0
        for site, code in programs.items():
            at = _allocate_best(rom, len(code), 0, len(rom.data))
            rom.write(at, code)
            rom.write(site, hook(at))
            size += len(code)
        rom.write(WILD_CELL, struct.pack('<H', SPECIES))
        return {'programs': owner(rom), 'runtime_bytes': size, 'wild_map': HABITAT, 'wild_slot': WILD_SLOT}
