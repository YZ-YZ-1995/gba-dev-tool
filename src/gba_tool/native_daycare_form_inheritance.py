"""Preserve selected permanent forms through Day Care egg creation and hatching."""

import struct

from . import native_squawkabilly_plumage as squawk, native_tauros_form as tauros
from .adapters import encode_text
from .dragonize import _allocate_best
from .item_addition import ITEM_STRIDE, item_layout
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call, _jump, hook


COLLECT, HATCH, EGG_SPECIES = 0x708EC, 0x1F00DB4, 0x70850
SPECIAL, GIVE_EGG = 0x1DBD50, 0x08070AA9
INHERIT_IVS, COPY_MON = 0x08070261, 0x082E93D5
NATIVE_EGG_SPECIES = 0x08070005
BEFORE = {COLLECT: bytes.fromhex('6846311cfff7b6fc'), HATCH: struct.pack('<I', COPY_MON),
          EGG_SPECIES: bytes.fromhex('fff7d8fb0004040c')}
DITTO, EVERSTONE, TATSUGIRI = 132, 195, 1272
DAYCARE_STRIDE = 0x8C
TAG_RANGES = ((tauros.SPECIES, tauros.TAG_PREFIX+1, 2), (squawk.SPECIES, squawk.TAG+1, 2), (TATSUGIRI, 0x71C1, 1))
PARTS = ('tag', 'parent', 'collect', 'hatch')
MAGIC = b'DCFORM1\0'
TEA_MAGIC = b'DCFORM2\0'
WOOPER_MAGIC = b'DCFORM3\0'
GROUPS_MAGIC = b'DCFORM4\0'
DIRECTORY = struct.Struct('<4I')


def _tag(tea=False, wooper=False):
    # Return a known saved tag. Ordinary and old box rows
    # use the native default. The same byte range is used by Primeape's counter.
    code = [('h', 0x8C02, 0x8D43)]
    ranges = TAG_RANGES
    if tea:
        from .native_artisan_tea import POLTCHAGEIST, TAG
        ranges += ((POLTCHAGEIST, TAG, 0),)
    if wooper:
        from .native_paldean_wooper import SPECIES, TAG
        ranges += ((SPECIES, TAG, 0),)
    for species, first, extent in ranges:
        next_species = f'check_{species}'
        code.extend([('ldr', 1, species), ('h', 0x428A), ('b', 1, next_species),
                     ('ldr', 1, first), ('h', 0x1A58, 0x2800 | extent), ('b', 8, 'default'),
                     ('h', 0x0018, 0x4770), ('label', next_species)])
    return _assemble([*code, ('label', 'default'), ('h', 0x2000, 0x4770)])


def _parent(tag, tauros_stamp, wooper_stamp=None, *, squawk_groups=False):
    # Native first slot is the mother. When it has swapped Ditto into that
    # role for egg-move inheritance, the other record supplies the species.
    wooper = []
    if wooper_stamp is not None:
        from .native_paldean_wooper import CLODSIRE, SPECIES, TAG

        # A maternal Everstone wins in a same-family pairing. Ditto never supplies the form.
        wooper = [
            ('h', 0x2F00 | SPECIES), ('b', 1, 'other_species'),
            ('h', 0x2800 | DITTO), ('b', 0, 'other_wooper'),
            ('h', 0x8C69, 0x2900 | EVERSTONE), ('b', 0, 'check_wooper'),
            ('label', 'other_wooper'), ('h', 0x7850, 0x2801), ('b', 8, 'done'),
            ('h', 0x2100 | DAYCARE_STRIDE, 0x4348, 0x1835, 0x8C69, 0x2900 | EVERSTONE), ('b', 1, 'done'),
            ('label', 'check_wooper'), ('h', 0x8C28), ('ldr', 1, CLODSIRE), ('h', 0x4288), ('b', 0, 'stamp_wooper'),
            ('h', 0x2800 | SPECIES), ('b', 1, 'done'),
            ('h', 0x8D68), ('ldr', 1, TAG), ('h', 0x4288), ('b', 1, 'done'),
            ('label', 'stamp_wooper'), ('h', 0x0020), *_call(wooper_stamp), ('b', 14, 'done'),
            ('label', 'other_species'),
        ]
    canonical = []
    if squawk_groups:
        # Only newly generated eggs use canonical tags. Hatch readers must
        # still copy the exact saved tag from an older unhatched egg.
        canonical = [
            ('ldr', 1, squawk.SPECIES), ('h', 0x428F), ('b', 1, 'copy_tag'),
            ('ldr', 1, squawk.TAG + 1), ('h', 0x4288), ('b', 0, 'done'),
            ('ldr', 0, squawk.TAG + 2), ('label', 'copy_tag'),
        ]
    return _assemble([
        ('h', 0xB5F0, 0x0004, 0x000E, 0x8C07, 0x7810, 0x2801), ('b', 8, 'done'),
        ('h', 0x2100 | DAYCARE_STRIDE, 0x4348, 0x1835, 0x8C28), *wooper,
        ('h', 0x42B8), ('b', 0, 'chosen'),
        ('h', 0x2800 | DITTO), ('b', 1, 'done'),
        ('h', 0x7850, 0x2801), ('b', 8, 'done'),
        ('h', 0x4348, 0x1835, 0x8C28, 0x42B8), ('b', 1, 'done'),
        ('label', 'chosen'), ('h', 0x0028), *_call(tag), ('h', 0x2800), ('b', 0, 'done'),
        ('h', 0x2F00 | tauros.SPECIES), ('b', 1, 'copy'),
        # Hoenn breeds the ordinary Tauros unless the Paldean parent holds
        # Everstone. Stamp before native IV and move inheritance write the egg.
        ('h', 0x8C69, 0x2900 | EVERSTONE), ('b', 1, 'done'),
        ('ldr', 1, tauros.TAG_PREFIX), ('h', 0x1A41, 0x0020), *_call(tauros_stamp),
        ('b', 14, 'done'),
        ('label', 'copy'), *canonical, ('h', 0x8560, 0x8BA1, 0x1809, 0x83A1),
        ('label', 'done'), ('h', 0xBDF0), ('label', 'call'), ('h', 0x4718),
    ])


def _collect(parent):
    return _assemble([
        ('h', 0x4668, 0xB510, 0x0004, 0x0031, 0x002A), *_call(parent),
        ('h', 0x0020, 0x0031), *_call(INHERIT_IVS), ('h', 0xBC10, 0xBC08, 0x469E),
        *_jump(GBA_BASE+COLLECT+8), ('label', 'call'), ('h', 0x4718),
    ])


def _hatch(tag):
    # Destination still holds the egg, source is the newly built hatchling.
    # The stock hatching script copies moves/IVs and later recalculates stats.
    return _assemble([
        ('h', 0xB530, 0x0004, 0x000D, 0x8C22, 0x8C2B, 0x429A), ('b', 1, 'copy'),
        ('h', 0x8D68, 0x2800), ('b', 1, 'copy'),
        ('h', 0x0020), *_call(tag), ('h', 0x2800), ('b', 0, 'copy'),
        ('h', 0x8568, 0x8BA9, 0x1809, 0x83A9),
        ('label', 'copy'), ('h', 0x0020, 0x0029, 0x2264), *_call(COPY_MON),
        ('h', 0xBD30), ('label', 'call'), ('h', 0x4718),
    ])


def _egg_species():
    from .native_paldean_wooper import CLODSIRE, SPECIES

    # The published evolution table still contains only Johto's target.
    return _assemble([
        *_call(NATIVE_EGG_SPECIES), ('h', 0x0400, 0x0C04), ('ldr', 3, CLODSIRE),
        ('h', 0x429C), ('b', 1, 'native'), ('h', 0x2000 | SPECIES, 0x0400),
        ('label', 'native'), ('h', 0x0C04), ('ldr', 3, GBA_BASE + EGG_SPECIES + 5), ('h', 0x469E),
        *_jump(GBA_BASE + EGG_SPECIES + 8), ('label', 'call'), ('h', 0x4718),
    ])


def _egg_species_hook(collect):
    return hook(collect - GBA_BASE + len(_collect(0)) + len(MAGIC) + DIRECTORY.size)


def _programs(at, stamp, tea=False, wooper_stamp=None, *, squawk_groups=False):
    magic = WOOPER_MAGIC if wooper_stamp is not None else TEA_MAGIC if tea else MAGIC
    if squawk_groups:
        magic = GROUPS_MAGIC
    egg_species = _egg_species() if wooper_stamp is not None else b''
    return {'tag': _tag(tea, wooper_stamp is not None),
            'parent': _parent(at['tag'], stamp, wooper_stamp, squawk_groups=squawk_groups),
            'collect': _collect(at['parent']) + magic + DIRECTORY.pack(*(at[key] for key in PARTS)) + egg_species,
            'hatch': _hatch(at['tag'])}


def _dependencies(rom):
    for start, end in ((0x708C8, COLLECT), (COLLECT+8, 0x7094E), (0x71348, 0x714B6),
                       (0x1F00D90, HATCH), (HATCH+4, 0x1F00DBC)):
        if rom.read(start, end-start) != rom.source[start:end]:
            raise RomError(f'Native Day Care egg processing differs at {start:#x}')
    table, _ = item_layout(rom)
    if (rom.read(SPECIAL, 4) != struct.pack('<I', GIVE_EGG)
            or rom.read(table+ITEM_STRIDE*EVERSTONE, 16) != encode_text('不变之石', 14) + struct.pack('<H', EVERSTONE)):
        raise RomError('Original Day Care special or Everstone identity differs')
    at = tauros.routes(rom)
    if not at or not squawk.owner(rom):
        raise RomError('Tag inheritance requires the installed Tauros and Squawkabilly forms')
    return at['stamp']


def _wooper_stamp(rom):
    from .native_paldean_wooper import routes
    from .native_paldean_wooper_teaching import egg_owner

    for start, end in ((0x707EC, EGG_SPECIES), (EGG_SPECIES + 8, 0x708C8)):
        if rom.read(start, end - start) != rom.source[start:end]:
            raise RomError(f'Native parent and egg species selection differs at {start:#x}')
    form = routes(rom)
    if not form or egg_owner(rom) is None:
        raise RomError('Wooper inheritance requires the saved form and its Egg Move reader')
    return form['stamp']


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256
            or any(rom.source[site:site+len(expected)] != expected for site, expected in BEFORE.items())):
        raise RomError('Day Care form inheritance requires the verified native egg constructor')
    for site, expected in BEFORE.items():
        if not rom._writable(site, site+len(expected)):
            rom.authorize(site, site+len(expected), 'Inherit saved Day Care form at egg creation and hatch')


def _owner(rom):
    if all(rom.read(site, len(raw)) == raw for site, raw in BEFORE.items()):
        return {}
    stamp = _dependencies(rom)
    start = rom.pointer(COLLECT+4)-1
    trailer = start + len(_collect(0))
    magic = rom.read(trailer, len(MAGIC))
    if magic not in (MAGIC, TEA_MAGIC, WOOPER_MAGIC, GROUPS_MAGIC):
        raise RomError('Day Care form inheritance directory differs')
    if magic != MAGIC:
        from .native_artisan_tea import owns_dispatch
        if not owns_dispatch(rom):
            raise RomError('Tea inheritance requires the native Artisan evolution')
    wooper_stamp = _wooper_stamp(rom) if magic in (WOOPER_MAGIC, GROUPS_MAGIC) else None
    at = dict(zip(PARTS, DIRECTORY.unpack(rom.read(trailer+len(MAGIC), DIRECTORY.size))))
    for key, blob in _programs(at, stamp, magic != MAGIC, wooper_stamp, squawk_groups=magic == GROUPS_MAGIC).items():
        pos = at[key]-GBA_BASE
        if pos % 4 or (pos, pos+len(blob)) not in rom.allocations or rom.read(pos, len(blob)) != blob:
            raise RomError(f'Day Care form inheritance runtime differs for {key}')
    if (rom.read(COLLECT, 8) != hook(at['collect']-GBA_BASE)
            or rom.read(HATCH, 4) != struct.pack('<I', at['hatch']+1)
            or rom.read(EGG_SPECIES, 8) != (_egg_species_hook(at['collect']) if wooper_stamp is not None
                                           else BEFORE[EGG_SPECIES])):
        raise RomError('Day Care form inheritance dispatch differs')
    return at


def validate(project):
    try:
        _owner(project.rom)
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': str(error)}]


def install_squawkabilly_groups(project):
    rom = project.rom
    authorize(rom)
    prior = _owner(rom)
    if not prior or rom.read(prior['collect']-GBA_BASE+len(_collect(0)), len(MAGIC)) != WOOPER_MAGIC:
        raise RomError('Squawkabilly two-group breeding requires the installed Wooper inheritance')
    stamp, wooper_stamp = _dependencies(rom), _wooper_stamp(rom)
    previous = _programs(prior, stamp, True, wooper_stamp)
    upgraded = _programs(prior, stamp, True, wooper_stamp, squawk_groups=True)
    at = prior.copy()
    with rom.transaction('Inherit canonical Squawkabilly tags in newly generated eggs'):
        for key in ('parent', 'collect'):
            start = prior[key] - GBA_BASE
            rom.release(start, start + len(previous[key]))
        for key in ('parent', 'collect'):
            at[key] = GBA_BASE + _allocate_best(rom, len(upgraded[key]), 0, len(rom.data))
        programs = _programs(at, stamp, True, wooper_stamp, squawk_groups=True)
        for key in ('parent', 'collect'):
            rom.write(at[key]-GBA_BASE, programs[key])
        rom.write(COLLECT, hook(at['collect']-GBA_BASE))
        rom.write(EGG_SPECIES, _egg_species_hook(at['collect']))
        _owner(rom)
    return {'addresses': at, 'runtime_bytes': sum(map(len, upgraded.values())),
            'net_bytes': len(upgraded['parent'])-len(previous['parent'])}


def install(project, *, upgrade_tea=False, upgrade_wooper=False):
    rom = project.rom
    authorize(rom)
    prior = _owner(rom)
    if upgrade_wooper:
        if (upgrade_tea or not prior
                or rom.read(prior['collect']-GBA_BASE+len(_collect(0)), len(MAGIC)) != TEA_MAGIC):
            raise RomError('Wooper inheritance requires the installed Artisan Tea inheritance')
    elif upgrade_tea:
        from .native_artisan_tea import owns_dispatch
        if not prior or not owns_dispatch(rom):
            raise RomError('Tea inheritance requires the installed Day Care and Artisan tea')
        if rom.read(prior['collect']-GBA_BASE+len(_collect(0)), len(MAGIC)) != MAGIC:
            raise RomError('Tea inheritance is already installed')
    elif prior:
        raise RomError('Day Care form inheritance is already installed')
    stamp = _dependencies(rom)
    wooper_stamp = _wooper_stamp(rom) if upgrade_wooper else None
    tea = upgrade_tea or upgrade_wooper
    sizes = {key: len(blob) for key, blob in
             _programs(dict.fromkeys(PARTS, GBA_BASE), stamp, tea, wooper_stamp).items()}
    with rom.transaction('Make Day Care eggs inherit selected permanent forms'):
        if prior:
            for key, data in _programs(prior, stamp, upgrade_wooper).items():
                start = prior[key] - GBA_BASE
                rom.release(start, start + len(data))
        at = {key: GBA_BASE+_allocate_best(rom, sizes[key], 0, len(rom.data))
              for key in sorted(PARTS, key=sizes.get, reverse=True)}
        for key, blob in _programs(at, stamp, tea, wooper_stamp).items():
            rom.write(at[key]-GBA_BASE, blob)
        rom.write(COLLECT, hook(at['collect']-GBA_BASE))
        rom.write_pointer(HATCH, at['hatch']-GBA_BASE+1)
        if upgrade_wooper:
            rom.write(EGG_SPECIES, _egg_species_hook(at['collect']))
        _owner(rom)
    return {'addresses': at, 'runtime_bytes': sum(sizes.values())}
