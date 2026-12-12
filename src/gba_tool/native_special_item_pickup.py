"""Put supported evolution items in original, one-time hidden-item events."""

import re
import struct

from . import kubfu_scrolls, native_artisan_tea, native_griseous_core
from . import native_champions_mega_pickup as events
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256


SCROLLS = (
    events.Pickup(810, (3, 5), 0x482C98, 0x52DD9C, (3, 5), 3, 0x4CC - events.HIDDEN_FLAGS_START),
    events.Pickup(811, (3, 5), 0x482C98, 0x52DD9C, (3, 4), 3, 0x4D3 - events.HIDDEN_FLAGS_START),
)
GRISEOUS_CORE = (
    events.Pickup(native_griseous_core.ITEM, (13, 11), 0x48376C, 0x531EE0,
                  (4, 5), 3, 0x4D8 - events.HIDDEN_FLAGS_START),
)
MASTERPIECE_TEACUP = (
    events.Pickup(native_artisan_tea.ITEM, (24, 18), 0x4840B8, 0x534FF0,
                  (8, 7), 3, 0x52F - events.HIDDEN_FLAGS_START),
)
GROUPS = (SCROLLS, GRISEOUS_CORE, MASTERPIECE_TEACUP)
MAP_EVIDENCE = {
    SCROLLS: ((0x427794, 0x427864), (0x52DD5C, 0x52DDB0), (0x9CA1F4, 0x9CA2AC),
              (0x9CA2E8, 0x9CA2FC), (0x3EA734, 0x3EA736), (0x3EA75C, 0x3EA75E)),
    GRISEOUS_CORE: ((0x426D7C, 0x426E48), (0x531EB8, 0x531EF4), (0xA5DED0, 0xA5E168),
                    (0x3E3DC4, 0x3E3DC6), (0x3E3E64, 0x3E3E66)),
    MASTERPIECE_TEACUP: ((0x4349BC, 0x434B0E), (0x434B10, 0x434B28), (0x534F90, 0x535004)),
}
ENGINE_EVIDENCE = ((0x271CD0, 0x271D52), (0x9D6EC, 0x9D7B4), (0x1F00CEC, 0x1F00D88))


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256:
        raise RomError('Special item pickups require the verified source ROM')
    for group in GROUPS:
        row = group[0]
        field = row.header + 4
        if (rom.source[field:field + 4] != struct.pack('<I', GBA_BASE + row.events)
                or rom.source[row.events + 3] != row.original_backgrounds):
            raise RomError('Special item pickup source event table differs')
        if not rom._writable(field, field + 4):
            rom.authorize(field, field + 4, 'Native one-time special item pickups')


def _mega_species_literals(rom, species):
    from .native_next103_mega_routes import route_state
    from .native_next103_species import FIRST_ID, grown_layout

    layout = grown_layout(rom)
    if layout is None or species < FIRST_ID:
        return set()
    state = route_state(rom)
    if state is None or not any(record[0] == species for record in state['records']):
        return set()
    data = struct.pack('<I', species)
    sites = {at + len(after) - 4 for at, _, after in state['patches']
             if after[-4:] == data}
    for key in ('normal', 'shiny'):
        at = layout[key] + species * 8 + 4
        if rom.read(at, 4) == data:
            sites.add(at)
    return sites


def _check(project, group, owner=None):
    rom = project.rom
    row = group[0]
    group_id, map_id = row.map_id
    header = rom.read(row.header, 28)
    source = rom.source[row.header:row.header + 28]
    if (rom.pointer(rom.pointer(events.MAP_GROUPS + 4 * group_id) + 4 * map_id) != row.header
            or header[:4] != source[:4] or header[8:] != source[8:]):
        raise RomError('Special item pickup map header differs')
    for start, end in (*MAP_EVIDENCE[group], *ENGINE_EVIDENCE):
        if rom.read(start, end - start) != rom.source[start:end]:
            raise RomError(f'Special item pickup dependency differs at {start:#x}')
    if group == SCROLLS and (not kubfu_scrolls.active(rom) or kubfu_scrolls.validate(project)):
        raise RomError('The Kubfu scrolls must have their original evolution routes')
    if group == GRISEOUS_CORE and native_griseous_core.approved_icon_pair(rom) is None:
        raise RomError('Griseous Core must have its complete held effect')
    if group == MASTERPIECE_TEACUP:
        live_events = row.events if owner is None else owner
        flag_pattern = re.escape(struct.pack('<I', row.flag))
        species_literals = _mega_species_literals(rom, row.flag)
        if (not native_artisan_tea.owns_dispatch(rom) or native_artisan_tea.validate(project)
                or rom.data.count(struct.pack('<I', GBA_BASE + live_events)) != 1
                or any(match.start() % 4 == 0 and match.start() not in species_literals
                       for match in re.finditer(flag_pattern, rom.data))):
            raise RomError('Masterpiece Teacup requires the original Mt. Pyre room and its native evolution route')
    flags = tuple(pickup.flag for pickup in group)
    claims = events._map_flag_claims(rom.data, flags)
    for index, flag in enumerate(flags):
        expected = set() if owner is None else {
            (*row.map_id, owner + row.record_offset + index * events.BACKGROUND.size)
        }
        if claims[flag] != expected or any(struct.pack('<BH', command, flag) in rom.data
                                           for command in (0x29, 0x2A, 0x2B)):
            raise RomError(f'Special item pickup flag {flag:#x} has another owner')


def owner(project, group):
    rom = project.rom
    row, *others = group
    start = rom.pointer(row.header + 4)
    payload = events._payload(rom, row, start, others)
    if ((start, start + len(payload)) not in rom.allocations
            or rom.read(start, len(payload)) != payload):
        raise RomError('Special item pickup events differ')
    _check(project, group, start)
    return start


def validate(project):
    try:
        for group in GROUPS:
            row = group[0]
            if project.rom.pointer(row.header + 4) != row.events:
                owner(project, group)
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': str(error)}]
    return []


def install(project, group=SCROLLS):
    rom = project.rom
    authorize(rom)
    row, *others = group
    if rom.pointer(row.header + 4) != row.events:
        raise RomError('Special item pickups require the original event pointer')
    _check(project, group)
    with rom.transaction('Add native one-time special item pickups'):
        start = rom.allocate(row.size + events.BACKGROUND.size * len(others), 4)
        rom.write(start, events._payload(rom, row, start, others))
        rom.write_pointer(row.header + 4, start)
        owner(project, group)
    return {'items': [pickup.item for pickup in group], 'map': row.map_id,
            'positions': [pickup.position for pickup in group], 'flags': [pickup.flag for pickup in group]}


def install_masterpiece_teacup(project):
    return install(project, MASTERPIECE_TEACUP)
