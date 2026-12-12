"""Reuse native Torment move-selection checks for Gigaton Hammer and Blood Moon."""
from .gimmighoul_evolution import _assemble
from .rocky_payload import _bl
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .duplicate_map4270_recovery import START

MOVES = (980, 988)
HOOKS = ((0x3FC10, bytes.fromhex('85423dd1')), (0x3FFCE, bytes.fromhex('84450dd1')))
DESCRIPTIONS = ((980, '巨力锤', '抡起大锤猛击对手。{换行}不能连续使用。'),
                (988, '血月', '发射血色月光攻击对手。{换行}不能连续使用。'))


def code(menu):
    # Preserve the game's Torment check and use printed moves for these two moves:
    # this record survives a turn lost to sleep and clears on switching.
    if menu:
        prefix = [('h', 0xB403), ('ldr', 0, 0x02024240), ('h', 0x7839, 0x0049, 0x5A40, 0x4285)]
        test_move = [('ldr', 1, MOVES[0]), ('h', 0x428D), ('b', 0, 'blocked'),
                     ('ldr', 1, MOVES[1]), ('h', 0x428D), ('b', 0, 'blocked')]
        compare, allowed, blocked = 0x4285, 0x0803FC91, 0x0803FC29
    else:
        prefix = [('h', 0xB403, 0x2008, 0x4218), ('b', 0, 'original'),
                  ('ldr', 0, 0x02024240), ('h', 0x9905, 0x5A40, 0x4584)]
        test_move = [('h', 0x4661), ('ldr', 0, MOVES[0]), ('h', 0x4281), ('b', 0, 'blocked'),
                     ('ldr', 0, MOVES[1]), ('h', 0x4281), ('b', 0, 'blocked')]
        compare, allowed, blocked = 0x4584, 0x0803FFEF, 0x0803FFE7
    return _assemble(prefix + [('b', 1, 'original')] + test_move + [
        ('label', 'original'), ('h', 0xBC03, compare), ('b', 0, 'return'),
        ('h', 0xB401), ('ldr', 0, allowed), ('h', 0x4686, 0xBC01, 0x4770),
        ('label', 'blocked'), ('h', 0xBC03, 0xB401), ('ldr', 0, blocked),
        ('h', 0x4686, 0xBC01), ('label', 'return'), ('h', 0x4770)])


def offsets():
    first = START
    second = (first + len(code(True)) + 3) & ~3
    return first, second


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or any(rom.source[a:a+4] != b for a, b in HOOKS):
        raise RomError('Consecutive move restriction requires verified native Torment checks')
    for a, b in HOOKS:
        if not rom._writable(a, a+len(b)):
            rom.authorize(a, a+len(b), 'UE55 shared consecutive move restriction')
    from .native_repeat_selection import authorize as authorize_active_selection
    authorize_active_selection(rom)


def validate(project):
    from .native_repeat_selection import validate as validate_active_selection

    rom = project.rom
    try:
        if all(rom.read(a, 4) == b for a,b in HOOKS):
            return validate_active_selection(project)
        for (hook, _), at, menu in zip(HOOKS, offsets(), (True, False)):
            payload = code(menu)
            if (rom.read(hook,4) != _bl(GBA_BASE+hook,GBA_BASE+at)
                    or rom.read(at,len(payload)) != payload
                    or (at,at+len(payload)) not in rom.allocations):
                raise RomError('Consecutive move restriction hook or code differs')
        if not any(x.active and x.__class__.__name__ == 'DuplicateMap4270Recovery'
                   for x in project.space_recovery.extra_recompressed_sprites):
            raise RomError('Consecutive move restriction lacks its recovered map')
        return validate_active_selection(project)
    except (RomError, ValueError) as error:
        return [{'severity':'error','message':str(error)}]


def install_descriptions(project):
    adapter, rom = project.adapter, project.rom
    if all(rom.read(at, len(before)) == before for at, before in HOOKS) or validate(project):
        raise RomError('Consecutive-use descriptions need the verified move restrictions')
    for ident, name, _ in DESCRIPTIONS:
        row = adapter.get_record('moves', ident)
        if row['name'] != name or row['description'] != '用手或尾巴拍击对方。':
            raise RomError(f'Unexpected existing description for {name}')
    with rom.transaction('Describe the installed Gigaton Hammer and Blood Moon restrictions'):
        for ident, _, description in DESCRIPTIONS:
            adapter.update_record('moves', ident, {'description': description})
            if adapter.get_record('moves', ident)['description'] != description:
                raise RomError(f'Consecutive-use description readback differs for {ident}')
    return [ident for ident, _, _ in DESCRIPTIONS]


def install(project):
    rom = project.rom
    authorize(rom)
    if any(rom.read(a,4) != b for a,b in HOOKS):
        raise RomError('Consecutive move restriction hooks are occupied')
    for move, name in zip(MOVES, ('巨力锤','血月')):
        if project.adapter.get_record('moves',move)['name'].strip() != name:
            raise RomError('Consecutive move restriction move IDs differ')
    recovery = next(x for x in project.space_recovery.extra_recompressed_sprites
                    if x.__class__.__name__ == 'DuplicateMap4270Recovery')
    with rom.transaction('Reuse Torment to restrict consecutive moves'):
        recovery.apply()
        for (hook, _), at, menu in zip(HOOKS, offsets(), (True, False)):
            payload = code(menu)
            rom.allocate(len(payload), 4, at=at)
            rom.write(at, payload)
            rom.write(hook, _bl(GBA_BASE+hook, GBA_BASE+at))
        errors = [issue for issue in validate(project) if issue['severity'] == 'error']
        if errors:
            raise RomError(errors[0]['message'])
    return {'moves': MOVES, 'map': START, 'hooks': [a for a,_ in HOOKS]}
