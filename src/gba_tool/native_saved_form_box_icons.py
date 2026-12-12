"""Use saved Pokémon forms in the native PC icon cache."""

import struct

from . import native_bloodmoon_ursaluna_icons as bloodmoon_icons, native_box_form_icons as box
from . import native_gimmighoul_menu_icons as roaming_icons, native_gimmighoul_roaming as roaming
from . import native_maushold_menu_icons as mouse_icons, native_rare_evolution_forms as rare
from . import native_ogerpon_mask_icons as mask_icons, native_ogerpon_masks as masks
from . import native_paldean_wooper_icons as wooper_icons
from . import native_saved_form_party_icons as party
from . import native_squawkabilly_plumage as squawk, native_tauros_form as tauros
from . import native_tatsugiri_party_icons as pose_icons, native_tatsugiri_pose as pose
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call, _jump, hook


GET_BOX, HELD, FIRST_PARTY, REST_PARTY = 0xD1D5C, 0xCAFD0, 0xCB808, 0xCB84C
BEFORE = {GET_BOX: bytes.fromhex('4018291c98f788fc'),
          HELD: bytes.fromhex('00219ff7a1fa061c'),
          FIRST_PARTY: bytes.fromhex('9ef786fe011c0120'),
          REST_PARTY: bytes.fromhex('00219ef763fe011c')}
MAGIC = b'TAGBOX1\0'
MAGIC_TATSUGIRI = b'TAGBOX2\0'
MAGIC_MAUSHOLD = b'TAGBOX3\0'
MAGIC_ROAMING = b'TAGBOX4\0'
MAGIC_OGERPON = b'TAGBOX5\0'
MAGIC_BLOODMOON = b'TAGBOX6\0'
MAGIC_WOOPER = b'TAGBOX7\0'
MAGIC_REPAIR = b'TAGBOX8\0'
MAGIC_PLAIN = b'TAGBOX9\0'
VERSIONS = (MAGIC, MAGIC_TATSUGIRI, MAGIC_MAUSHOLD, MAGIC_ROAMING, MAGIC_OGERPON, MAGIC_BLOODMOON, MAGIC_WOOPER)
FORM_GROUPS = ((rare.MAUSHOLD, mouse_icons.ORDINAL, mouse_icons.icon_source, 1),
               (roaming.SPECIES, roaming_icons.ORDINAL, roaming_icons.icon_source, 1),
               (masks.SPECIES, mask_icons.ORDINAL, mask_icons.icon_source, len(mask_icons.ASSETS)),
               (bloodmoon_icons.art.SPECIES, bloodmoon_icons.ORDINAL, bloodmoon_icons.icon_source, 1),
               (wooper_icons.art.SPECIES, wooper_icons.ORDINAL, wooper_icons.icon_source, 1))
DIRECTORY = struct.Struct('<5I')
PROFILE, RENDER = 'profile', 'render'


def _profile(pose_tag=None, groups=(), exact_tags=()):
    # r0 is a verified native Pokémon record. Only private icon calls see the ordinal.
    head = [('h', 0x8C01)]
    tail = []
    if pose_tag is not None:
        head.extend([('ldr', 2, pose.SPECIES), ('h', 0x4291), ('b', 0, 'tatsugiri')])
        tail.extend([('label', 'tatsugiri'), ('h', 0xB500), *_call(pose_tag), ('h', 0x2800),
                     ('b', 0, 'tatsugiri_return'), ('h', 0x3006), ('label', 'tatsugiri_return'),
                     ('h', 0xBD00)])
    for species, ordinal, tag, _, _ in groups:
        entry, done = f'form_{ordinal}', f'done_{ordinal}'
        head.extend([('ldr', 2, species), ('h', 0x4291), ('b', 0, entry)])
        tail.extend([('label', entry), ('h', 0xB500), *_call(tag), ('h', 0x2800),
                     ('b', 0, done), ('h', 0x3000 | (ordinal - 1)), ('label', done), ('h', 0xBD00)])
    for species, ordinal, tag in exact_tags:
        entry = f'exact_{ordinal}'
        head.extend([('ldr', 2, species), ('h', 0x4291), ('b', 0, entry)])
        tail.extend([('label', entry), ('h', 0x8D40), ('ldr', 2, tag), ('h', 0x4290),
                     ('b', 1, 'base'), ('h', 0x2000 | ordinal, 0x4770)])
    if tail:
        tail.extend([('label', 'call'), ('h', 0x4718)])
    return _assemble([*head,
        ('ldr', 2, squawk.SPECIES), ('h', 0x4291), ('b', 0, 'squawk'),
        ('h', 0x2900 | tauros.SPECIES), ('b', 1, 'personality'),
        ('h', 0x8D40), ('ldr', 2, tauros.TAG_PREFIX + 1), ('h', 0x1A80, 0x2802), ('b', 8, 'base'),
        ('h', 0x3004, 0x4770),
        ('label', 'squawk'), ('h', 0x8D40), ('ldr', 2, squawk.TAG + 1),
        ('h', 0x1A80, 0x2802), ('b', 8, 'base'), ('h', 0x3001, 0x4770),
        ('label', 'base'), ('h', 0x2000, 0x4770),
        ('label', 'personality'), ('h', 0x6800, 0x4770),
        *tail,
    ])


def _render(include_pose=False, groups=()):
    # r0 species and r1 private icon argument. Return zero for every native form.
    head = [('ldr', 2, pose.SPECIES), ('h', 0x4290), ('b', 0, 'tatsugiri')] if include_pose else []
    tail = [('label', 'tatsugiri'), ('h', 0x1FC8, 0x2801), ('b', 8, 'base'),
            ('h', 0x0008, 0x4770)] if include_pose else []
    for species, ordinal, _, _, count in groups:
        entry = f'form_{ordinal}'
        head.extend([('ldr', 2, species), ('h', 0x4290), ('b', 0, entry)])
        tail.append(('label', entry))
        if count == 1:
            tail.extend([('h', 0x2900 | ordinal), ('b', 1, 'base'), ('h', 0x2000 | ordinal, 0x4770)])
        else:
            tail.extend([('h', 0x000A, 0x3A00 | ordinal, 0x2A00 | (count - 1)), ('b', 8, 'base'),
                         ('h', 0x0008, 0x4770)])
    return _assemble([*head,
        ('ldr', 2, squawk.SPECIES), ('h', 0x4290), ('b', 0, 'squawk'),
        ('h', 0x2800 | tauros.SPECIES), ('b', 1, 'base'),
        ('h', 0x1F08, 0x2802), ('b', 8, 'base'), ('h', 0x0008, 0x4770),
        ('label', 'squawk'), ('h', 0x1E48, 0x2802), ('b', 8, 'base'), ('h', 0x0008, 0x4770),
        ('label', 'base'), ('h', 0x2000, 0x4770),
        *tail,
    ])


def _get_box(profile):
    # The existing getter has already checked both indices and resolved the record.
    # Its saved return addresses identify PC initial, scroll, deposit and multi-icon reads.
    return _assemble([
        ('h', 0x1840, 0x2D00), ('b', 1, 'native'),
        ('h', 0x9B02), ('ldr', 1, 0x080CB065), ('h', 0x428B), ('b', 0, 'draw'),
        ('ldr', 1, 0x080CB737), ('h', 0x428B), ('b', 0, 'draw'),
        ('ldr', 1, 0x080D1DCF), ('h', 0x428B), ('b', 1, 'native'),
        ('h', 0x9B03), ('ldr', 1, 0x080CB19D), ('h', 0x428B), ('b', 0, 'draw'),
        ('ldr', 1, 0x080D07DD), ('h', 0x428B), ('b', 1, 'native'),
        ('label', 'draw'), *_call(profile), ('b', 14, 'resume'),
        ('label', 'native'), ('h', 0x0029), *_call(0x0806A674),
        ('label', 'resume'), *_jump(GBA_BASE + GET_BOX + 8),
        ('label', 'call'), ('h', 0x4718),
    ])


def _party_reads(profile):
    tails = {HELD: (0x0006,), FIRST_PARTY: (0x0001, 0x2001), REST_PARTY: (0x0001,)}
    return {at: _assemble([*_call(profile), ('h', *tail), *_jump(GBA_BASE + at + 8),
                           ('label', 'call'), ('h', 0x4718)]) for at, tail in tails.items()}


def _row_offset(rows, pose_rows, groups, packed=False):
    if packed or pose_rows is None:
        return [('h', 0x00C0), ('ldr', 1, rows)]
    # r0 is a zero-based index across the already installed party row tables.
    special = []
    for _, ordinal, _, row, count in groups:
        following = f'after_{ordinal}'
        if count == 1:
            special.extend([('h', 0x2800 | (ordinal - 1)), ('b', 1, following),
                            ('ldr', 1, row), ('h', 0x2000)])
        else:
            special.extend([('h', 0x0002, 0x3A00 | (ordinal - 1), 0x2A00 | (count - 1)),
                            ('b', 8, following), ('ldr', 1, row), ('h', 0x0010)])
        special.extend([('b', 14, 'indexed'), ('label', following)])
    return [*special, ('ldr', 1, rows), ('h', 0x2805), ('b', 9, 'indexed'), ('h', 0x3806),
            ('ldr', 1, pose_rows), ('label', 'indexed'), ('h', 0x00C0)]


def _key(render, rows, fallback, pose_rows, groups, packed=False):
    return _assemble([
        ('h', 0xB403), *_call(render), ('h', 0x2800), ('b', 0, 'native'),
        ('ldr', 6, box.BOX_ONLY), ('h', 0x1836, 0x3801), *_row_offset(rows, pose_rows, groups, packed),
        ('h', 0x1809, 0x6848), ('ldr', 1, box.PALETTE_0),
        ('h', 0x1840, 0xB002, 0x46B2, 0x466A, 0x8050), *_jump(0x080CC280),
        ('label', 'native'), ('h', 0xBC03), ('ldr', 3, fallback | 1), ('h', 0x4718),
        ('label', 'call'), ('h', 0x4718),
    ])


def _tiles(rows, fallback, pose_rows, groups, packed_count=0):
    last_index = 7 + sum(group[-1] for group in groups) if pose_rows is not None else 5
    if packed_count:
        last_index = packed_count - 1
    return _assemble([
        ('h', 0x0002), ('ldr', 3, box.BOX_ONLY + 1), ('h', 0x1AC0, 0x2800 | last_index), ('b', 8, 'native'),
        *_row_offset(rows, pose_rows, groups, bool(packed_count)), ('h', 0x5808, 0x0161), ('ldr', 2, 0x06010000),
        *_jump(0x080CC1C0),
        ('label', 'native'), ('h', 0x0010), ('ldr', 3, fallback | 1), ('h', 0x4718),
    ])


def _multi(render, rows, fallback, pose_rows, groups, packed=False):
    return _assemble([
        ('h', 0xB403), *_call(render), ('h', 0x2800), ('b', 0, 'native'),
        ('h', 0x3801), *_row_offset(rows, pose_rows, groups, packed), ('h', 0x1809, 0x680C, 0x6848, 0xB002),
        *_jump(0x080D07F2),
        ('label', 'native'), ('h', 0xBC03), ('ldr', 3, fallback | 1), ('h', 0x4718),
        ('label', 'call'), ('h', 0x4718),
    ])


def _readers(extra, groups):
    return {PROFILE: _profile(extra[0], groups), RENDER: _render(extra[1] is not None, groups)}


def _programs(at, fallback, rows, extra=(None, None), groups=()):
    profile, render = at[PROFILE], at[RENDER]
    pose_rows = extra[1]
    magic = VERSIONS[len(groups) + 1] if pose_rows is not None else MAGIC
    return {**_readers(extra, groups),
            GET_BOX: _get_box(profile) + magic + DIRECTORY.pack(profile, render, *fallback.values()),
            **_party_reads(profile), box.KEY: _key(render, rows, fallback[box.KEY], pose_rows, groups),
            box.TILES: _tiles(rows, fallback[box.TILES], pose_rows, groups),
            box.MULTI: _multi(render, rows, fallback[box.MULTI], pose_rows, groups)}


def _entry_hook(site, at):
    return box._entry_hook(site, at) if site in box.BEFORE else hook(at)


def _pose_sources(rom):
    rows = pose_icons.icon_rows(rom)
    tag = pose.routes(rom).get('tag')
    if not tag:
        raise RomError('Tatsugiri PC icon readers require persistent pose selection')
    return tag, rows


def _group_sources(rom, count):
    return tuple((species, ordinal, *source(rom), size) for species, ordinal, source, size in FORM_GROUPS[:count])


def _installed(rom):
    if all(rom.read(site, 8) == raw for site, raw in BEFORE.items()):
        return None
    sites = (*BEFORE, *box.BEFORE)
    at = {site: GBA_BASE + rom.pointer(site + 4) - 1 for site in sites}
    directory = at[GET_BOX] - GBA_BASE + len(_get_box(0))
    magic = rom.read(directory, len(MAGIC))
    if magic not in (*VERSIONS, MAGIC_REPAIR, MAGIC_PLAIN):
        raise RomError('The PC saved form icon directory differs')
    profile, render, *prior = DIRECTORY.unpack(rom.read(directory + len(MAGIC), DIRECTORY.size))
    at.update({PROFILE: profile, RENDER: render})
    fallback = dict(zip(box.BEFORE, prior))
    extra = _pose_sources(rom) if magic != MAGIC else (None, None)
    if magic in (MAGIC_REPAIR, MAGIC_PLAIN):
        from . import native_pc_icon_repair as repair

        rows, *parts = repair.DIRECTORY.unpack(rom.read(directory + len(MAGIC) + DIRECTORY.size, repair.DIRECTORY.size))
        badges = magic == MAGIC_REPAIR
        if badges:
            at.update(zip(repair.types.PARTS, parts, strict=True))
        elif any(parts):
            raise RomError('Plain PC icons retain an old type badge pointer')
        at['rows'] = rows
        programs = repair.owned_programs(rom, at, fallback, rows, extra, _group_sources(rom, len(FORM_GROUPS)),
                                         badges=badges)
    else:
        groups = _group_sources(rom, max(0, VERSIONS.index(magic) - 1))
        programs = _programs(at, fallback, party.icon_rows(rom), extra, groups)
    for name, code in programs.items():
        offset = at[name] - GBA_BASE
        if (offset & 3 or (offset, offset + len(code)) not in rom.allocations
                or rom.read(offset, len(code)) != code
                or name in sites and rom.read(name, len(_entry_hook(name, offset))) != _entry_hook(name, offset)):
            raise RomError('The PC saved form icon owner differs')
    return at, fallback, programs, magic


def native_fallbacks(rom):
    installed = _installed(rom)
    return {site: prior - GBA_BASE for site, prior in installed[1].items()} if installed else {}


def authorize(rom):
    from . import native_pc_type_icons

    if rom.sha256 != VERIFIED_SHA256:
        raise RomError('PC saved form icons need the verified native source')
    for at, raw in BEFORE.items():
        if rom.source[at:at + 8] != raw:
            raise RomError('The native PC record reader differs')
        if not rom._writable(at, at + 8):
            rom.authorize(at, at + 8, 'Native PC saved form icon readers')
    native_pc_type_icons.authorize(rom)


def _write(rom, fallback, rows, extra=(None, None), groups=()):
    at = {key: GBA_BASE + _allocate_best(rom, len(code), 0, len(rom.data))
          for key, code in _readers(extra, groups).items()}
    programs = _programs(at, fallback, rows, extra, groups)
    for name, code in sorted(programs.items(), key=lambda entry: len(entry[1]), reverse=True):
        offset = at[name] - GBA_BASE if name in at else _allocate_best(rom, len(code), 0, len(rom.data))
        rom.write(offset, code)
        if name in (*BEFORE, *box.BEFORE):
            rom.write(name, _entry_hook(name, offset))
    box._owner(rom)
    return sum(map(len, programs.values()))


def install(project):
    rom = project.rom
    authorize(rom)
    box.authorize(rom)
    if native_fallbacks(rom) or not box._owner(rom):
        raise RomError('Install the native female PC icon cache before the saved form readers')
    rows = party.icon_rows(rom)
    fallback = {site: GBA_BASE + rom.pointer(site + 4) - 1 for site in box.BEFORE}
    with rom.transaction('Display saved Squawkabilly and Tauros forms in the native PC boxes'):
        runtime = _write(rom, fallback, rows)
    return {'forms': 6, 'icon_payload_bytes': 0, 'runtime_bytes': runtime}


def _upgrade(project, expected, label):
    rom = project.rom
    authorize(rom)
    box.authorize(rom)
    installed = _installed(rom)
    if installed is None or installed[3] != expected or not box._owner(rom):
        raise RomError('The PC icon upgrade requires the preceding verified saved form readers')
    old, fallback, programs, _ = installed
    rows, extra = party.icon_rows(rom), _pose_sources(rom)
    groups = _group_sources(rom, VERSIONS.index(expected))
    with rom.transaction(label):
        for name, code in programs.items():
            offset = old[name] - GBA_BASE
            rom.release(offset, offset + len(code))
        runtime = _write(rom, fallback, rows, extra, groups)
    return {'icon_payload_bytes': 0, 'runtime_bytes': runtime,
            'net_runtime_bytes': runtime - sum(map(len, programs.values()))}


def install_tatsugiri(project):
    return {'forms': 3, **_upgrade(project, MAGIC, 'Show all three saved Tatsugiri poses in the native PC boxes')}


def install_maushold(project):
    return {'forms': 1, **_upgrade(project, MAGIC_TATSUGIRI, 'Show four-member Maushold in the native PC boxes')}


def install_gimmighoul(project):
    return {'forms': 1, **_upgrade(project, MAGIC_MAUSHOLD, 'Show Roaming Gimmighoul in the native PC boxes')}


def install_ogerpon(project):
    return {'forms': len(mask_icons.ASSETS), **_upgrade(
        project, MAGIC_ROAMING, 'Show Ogerpon held masks in the native PC boxes')}


def install_bloodmoon(project):
    return {'forms': 1, **_upgrade(project, MAGIC_OGERPON, 'Show Bloodmoon Ursaluna in the native PC boxes')}


def install_paldean_wooper(project):
    return {'forms': 1, **_upgrade(project, MAGIC_BLOODMOON, 'Show Paldean Wooper in the native PC boxes')}


def validate(project):
    try:
        if native_fallbacks(project.rom) and not box._owner(project.rom):
            raise RomError('The PC saved form readers lost their native female cache fallback')
        return []
    except (RomError, ValueError, IndexError, struct.error) as error:
        return [{'severity': 'error', 'message': str(error)}]
