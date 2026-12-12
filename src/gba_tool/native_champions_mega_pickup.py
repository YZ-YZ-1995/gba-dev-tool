"""Add new Mega stones through native hidden-item events."""

from dataclasses import dataclass
from functools import lru_cache
import struct

from . import native_booster_pickup as booster, native_champions_mega as mega
from .item_numbering import current_id
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256


MAP_GROUPS = 0xA54698
GROUP_LENGTHS = (57, 5, 5, 6, 7, 8, 9, 7, 7, 14, 8, 17, 10, 23, 13, 15, 15, 2, 2,
                 2, 3, 1, 1, 1, 108, 61, 89, 2, 1, 13, 1, 1, 3, 1, 96, 89, 97, 122)
HIDDEN_FLAGS_START = 0x1F4
EVENTS_SIZE = 20
BACKGROUND = struct.Struct('<HHBBHHH')

# The verified map catalog includes three malformed, unused event arrays.
UNUSED_ARRAYS = {
    (15, 13, 0): (0x9CF2BC, 255, 0xFFFFFFFF),
    (15, 13, 3): (0x9CF2BC, 255, 0xFFFFFFFF),
    (34, 70, 0): (0x3E1804, 40, 0x0000003C),
}


@dataclass(frozen=True)
class Pickup:
    item: int
    map_id: tuple[int, int]
    header: int
    events: int
    position: tuple[int, int]
    elevation: int
    index: int
    original_backgrounds: int = 0

    @property
    def flag(self):
        return HIDDEN_FLAGS_START + self.index

    @property
    def record_offset(self):
        return EVENTS_SIZE + BACKGROUND.size * self.original_backgrounds

    @property
    def size(self):
        return self.record_offset + BACKGROUND.size


PICKUPS = (
    Pickup(1181, (26, 0), 0x48513C, 0x9D0080, (5, 8), 5, 119),
    Pickup(1182, (12, 8), 0x483600, 0x9D017C, (1, 3), 3, 118),
)
LUCARIO_PICKUP = Pickup(1183, (13, 3), 0x48368C, 0xA07A28, (1, 10), 3, 121, 12)
FERALIGATR_PICKUP = Pickup(697, (13, 2), 0x483670, 0xA3EC5C, (8, 12), 3, 146, 16)
MEGANIUM_PICKUP = Pickup(799, (2, 2), 0x482BB8, 0x52D8BC, (7, 6), 3, 153)
TATSUGIRI_PICKUP = Pickup(772, (13, 15), 0x4837DC, 0x532078, (6, 6), 3, 0x526-HIDDEN_FLAGS_START)
OPTIONAL_PICKUPS = (LUCARIO_PICKUP, FERALIGATR_PICKUP, MEGANIUM_PICKUP, TATSUGIRI_PICKUP)
MART_PICKUPS = (
    Pickup(798, (2, 4), 0x482BF0, 0x6CDFC8, (3, 5), 3, 154),
    Pickup(797, (2, 4), 0x482BF0, 0x6CDFC8, (3, 4), 3, 166),
    Pickup(796, (2, 4), 0x482BF0, 0x6CDFC8, (3, 3), 3, 167),
)
EAST_HOUSE_PICKUPS = (
    Pickup(795, (2, 1), 0x482B9C, 0x52D830, (3, 5), 3, 176),
    Pickup(794, (2, 1), 0x482B9C, 0x52D830, (3, 4), 3, 178),
    Pickup(1177, (2, 1), 0x482B9C, 0x52D830, (3, 3), 3, 181),
)
WEST_HOUSE_PICKUPS = (
    Pickup(1176, (2, 0), 0x482B80, 0x52D7DC, (1, 6), 3, 186),
    Pickup(1180, (2, 0), 0x482B80, 0x52D7DC, (1, 5), 3, 196),
    Pickup(1184, (2, 0), 0x482B80, 0x52D7DC, (1, 4), 3, 0x456 - HIDDEN_FLAGS_START),
)
LITTLEROOT_PICKUPS = (
    Pickup(1185, (1, 2), 0x482B2C, 0x52D46C, (2, 6), 3, 0x467 - HIDDEN_FLAGS_START),
    Pickup(1179, (1, 2), 0x482B2C, 0x52D46C, (2, 5), 3, 0x46D - HIDDEN_FLAGS_START),
    Pickup(793, (1, 2), 0x482B2C, 0x52D46C, (2, 4), 3, 0x479 - HIDDEN_FLAGS_START),
    Pickup(792, (1, 2), 0x482B2C, 0x52D46C, (2, 3), 3, 0x495 - HIDDEN_FLAGS_START),
)
GRENINJA_PICKUPS = (
    Pickup(1178, (1, 0), 0x482AF4, 0x52D18C, (8, 6), 3, 0x496 - HIDDEN_FLAGS_START),
)
PETALBURG_PICKUPS = (
    Pickup(791, (8, 0), 0x483018, 0x52EDB4, (4, 5), 3, 0x49A - HIDDEN_FLAGS_START),
    Pickup(790, (8, 0), 0x483018, 0x52EDB4, (4, 4), 3, 0x49D - HIDDEN_FLAGS_START),
    Pickup(789, (8, 0), 0x483018, 0x52EDB4, (4, 3), 3, 0x49E - HIDDEN_FLAGS_START),
    Pickup(788, (8, 0), 0x483018, 0x52EDB4, (4, 2), 3, 0x49F - HIDDEN_FLAGS_START),
)
RUSTBORO_NORTH_PICKUPS = (
    Pickup(787, (11, 8), 0x483424, 0x5308D8, (6, 5), 3, 0x4A0 - HIDDEN_FLAGS_START),
    Pickup(786, (11, 8), 0x483424, 0x5308D8, (6, 4), 3, 0x4A2 - HIDDEN_FLAGS_START),
    Pickup(785, (11, 8), 0x483424, 0x5308D8, (6, 3), 3, 0x4AD - HIDDEN_FLAGS_START),
    Pickup(784, (11, 8), 0x483424, 0x5308D8, (6, 2), 3, 0x4B0 - HIDDEN_FLAGS_START),
)
RUSTBORO_SOUTH_PICKUPS = (
    Pickup(783, (11, 11), 0x483478, 0x530A5C, (5, 6), 3, 0x4B6 - HIDDEN_FLAGS_START),
    Pickup(782, (11, 11), 0x483478, 0x530A5C, (5, 5), 3, 0x4C3 - HIDDEN_FLAGS_START),
    Pickup(781, (11, 11), 0x483478, 0x530A5C, (5, 4), 3, 0x4C5 - HIDDEN_FLAGS_START),
    Pickup(780, (11, 11), 0x483478, 0x530A5C, (5, 3), 3, 0x4C6 - HIDDEN_FLAGS_START),
)
LILYCOVE_EAST_PICKUPS = (
    Pickup(778, (13, 0), 0x483638, 0x531174, (5, 6), 3, 0x4DE - HIDDEN_FLAGS_START),
    Pickup(777, (13, 0), 0x483638, 0x531174, (5, 5), 3, 0x4E2 - HIDDEN_FLAGS_START),
    Pickup(776, (13, 0), 0x483638, 0x531174, (5, 4), 3, 0x4E4 - HIDDEN_FLAGS_START),
    Pickup(775, (13, 0), 0x483638, 0x531174, (5, 3), 3, 0x4E7 - HIDDEN_FLAGS_START),
)
LILYCOVE_WEST_PICKUPS = (
    Pickup(774, (13, 14), 0x4837C0, 0x532024, (4, 5), 3, 0x4E8 - HIDDEN_FLAGS_START),
    Pickup(773, (13, 14), 0x4837C0, 0x532024, (4, 4), 3, 0x4ED - HIDDEN_FLAGS_START),
    Pickup(1174, (13, 14), 0x4837C0, 0x532024, (4, 3), 3, 0x4EE - HIDDEN_FLAGS_START),
    Pickup(1175, (13, 14), 0x4837C0, 0x532024, (4, 2), 3, 0x51D - HIDDEN_FLAGS_START),
)
HOUSE_GROUPS = (EAST_HOUSE_PICKUPS, WEST_HOUSE_PICKUPS)
RUSTBORO_GROUPS = (RUSTBORO_NORTH_PICKUPS, RUSTBORO_SOUTH_PICKUPS)
LILYCOVE_GROUPS = (LILYCOVE_EAST_PICKUPS, LILYCOVE_WEST_PICKUPS)
PICKUP_GROUPS = (MART_PICKUPS, *HOUSE_GROUPS, LITTLEROOT_PICKUPS, GRENINJA_PICKUPS, PETALBURG_PICKUPS,
                 *RUSTBORO_GROUPS, *LILYCOVE_GROUPS)
EVENT_TABLES = (*PICKUPS, *OPTIONAL_PICKUPS, *(group[0] for group in PICKUP_GROUPS))
PROFILE_TARGETS = {697: 160, 799: 154, 798: 583, 797: 553, 796: 657, 795: 662, 794: 598,
                   1177: 708, 1176: 705, 1180: 149, 1184: 821,
                   1185: 1292, 1179: 1001, 793: 740, 792: 451, 1178: 711,
                   791: 227, 790: 121, 789: 742, 788: 676, 787: 411, 786: 754, 785: 793, 784: 833,
                   783: 1171, 782: 744, 781: 1264, 780: 721, 778: 1246, 777: 36, 776: 71, 775: 531,
                   774: 613, 773: 731, 1174: 26, 1175: 26, 772: 1272}

# Original stone objects and scripts, access from adjoining maps, floor, and
# the native kind-7 script, flag reader, and item retrieval routine.
DEPENDENCIES = (
    (0x9D0020, 0x9D0094), (0xFE3D57, 0xFE3D64),
    (0x486DF8, 0x486E18), (0x486E44, 0x486E64), (0x4431E0, 0x443E78),
    (0x9D010C, 0x9D0190), (0xFE3DCC, 0xFE3DD9),
    (0xA06E14, 0xA06E1C), (0x42A9DC, 0x42AA54),
    (0x271CD0, 0x271D52), (0x9D6EC, 0x9D7B4), (0x1F00CEC, 0x1F00D88),
)
LUCARIO_DEPENDENCIES = (
    (0xA07910, 0xA07A3C), (0xFE3DD9, 0xFE3DE6), (0x42B248, 0x42B49C),
    (0xA5E110, 0xA5E118), (0xA3EA7C, 0xA3EA94), (0xA3EB94, 0xA3EB9C),
    (0x218CC2, 0x218D25), (0x9CCE54, 0x9CCE64),
)
FERALIGATR_DEPENDENCIES = ((0xA3EB9C, 0xA3EC70), (0xA5E110, 0xA5E118),
                         (0xA5E160, 0xA5E168))
MEGANIUM_DEPENDENCIES = ((0x426E4C, 0x426F64), (0x5278C4, 0x5278CC),
                        (0x52D844, 0x52D8D0))
MART_DEPENDENCIES = ((0x427150, 0x42715C), (0x427160, 0x42716C),
                     (0x5278CC, 0x5278D4), (0x6CDF58, 0x6CDFDC))
EAST_HOUSE_DEPENDENCIES = ((0x426D7C, 0x426E48), (0x5278BC, 0x5278C4), (0x52D7F0, 0x52D844))
WEST_HOUSE_DEPENDENCIES = ((0x426CA8, 0x426D78), (0x5278B4, 0x5278BC), (0x52D7B4, 0x52D7F0))
LITTLEROOT_DEPENDENCIES = ((0x42699C, 0x426A80), (0x9E9E34, 0x9E9E3C), (0x52D2F0, 0x52D480))
GRENINJA_DEPENDENCIES = ((0x426804, 0x4268E8), (0x9E9E3C, 0x9E9E44), (0x52D08C, 0x52D1A0))
PETALBURG_DEPENDENCIES = ((0x426D7C, 0x426E48), (0xAE77BC, 0xAE77C4), (0x52ED74, 0x52EDC8))
RUSTBORO_NORTH_DEPENDENCIES = ((0x45A3B4, 0x45A4B0), (0xB11468, 0xB11470), (0x530890, 0x5308EC))
RUSTBORO_SOUTH_DEPENDENCIES = ((0x42A8F4, 0x42A9D8), (0xB114A0, 0xB114A8), (0x530A1C, 0x530A70))
LILYCOVE_EAST_DEPENDENCIES = ((0x4570C4, 0x4571B8), (0xA5E100, 0xA5E108), (0x531134, 0x531188))
LILYCOVE_WEST_DEPENDENCIES = ((0x426D7C, 0x426E48), (0xA5E148, 0xA5E150), (0x531F84, 0x532038))


def _payload(rom, row, owner, additional=()):
    original = rom.source[row.events:row.events + EVENTS_SIZE]
    start = struct.unpack_from('<I', original, 16)[0] - GBA_BASE
    backgrounds = rom.source[start:start + BACKGROUND.size * row.original_backgrounds]
    header = original[:3] + bytes((row.original_backgrounds + 1 + len(additional),)) + original[4:16]
    records = b''.join(BACKGROUND.pack(*entry.position, entry.elevation, 7, 0, current_id(rom, entry.item), entry.index)
                       for entry in (row, *additional))
    return header + struct.pack('<I', GBA_BASE + owner + EVENTS_SIZE) + backgrounds + records


def _dependencies(rom, rows=PICKUPS):
    from . import native_mega_feraligatr as profiles

    if rom.sha256 != VERIFIED_SHA256:
        raise RomError('Mega Z pickups require the verified native maps')
    for row in rows:
        group, index = row.map_id
        at = rom.pointer(MAP_GROUPS + 4 * group)
        actual = rom.read(row.header, 28)
        original = rom.source[row.header:row.header + 28]
        if (rom.pointer(at + 4 * index) != row.header
                or actual[:4] != original[:4] or actual[8:] != original[8:]):
            raise RomError(f'Mega Z pickup map differs for item {row.item}')
    ranges = DEPENDENCIES
    for optional, evidence in ((LUCARIO_PICKUP, LUCARIO_DEPENDENCIES),
                               (FERALIGATR_PICKUP, FERALIGATR_DEPENDENCIES),
                               (MEGANIUM_PICKUP, MEGANIUM_DEPENDENCIES),
                               (MART_PICKUPS[0], MART_DEPENDENCIES),
                               (EAST_HOUSE_PICKUPS[0], EAST_HOUSE_DEPENDENCIES),
                               (WEST_HOUSE_PICKUPS[0], WEST_HOUSE_DEPENDENCIES),
                               (LITTLEROOT_PICKUPS[0], LITTLEROOT_DEPENDENCIES),
                               (GRENINJA_PICKUPS[0], GRENINJA_DEPENDENCIES),
                               (PETALBURG_PICKUPS[0], PETALBURG_DEPENDENCIES),
                               (RUSTBORO_NORTH_PICKUPS[0], RUSTBORO_NORTH_DEPENDENCIES),
                               (RUSTBORO_SOUTH_PICKUPS[0], RUSTBORO_SOUTH_DEPENDENCIES),
                               (LILYCOVE_EAST_PICKUPS[0], LILYCOVE_EAST_DEPENDENCIES),
                               (LILYCOVE_WEST_PICKUPS[0], LILYCOVE_WEST_DEPENDENCIES)):
        if optional in rows:
            ranges += evidence
    for start, end in ranges:
        if rom.read(start, end - start) != rom.source[start:end]:
            raise RomError(f'Mega Z pickup native dependency differs at {start:#x}')
    if MART_PICKUPS[0] in rows:
        floor = rom.pointer(0x42715C)
        if floor not in (0x4270A0, 0xA08220) or rom.read(floor, 176) != rom.source[0x4270A0:0x427150]:
            raise RomError('Mega stone mart original floor differs')
    profile_owner = lru_cache(maxsize=1)(profiles._owner)
    mega_owner = lru_cache(maxsize=1)(mega._owner)
    for row in rows:
        item = current_id(rom, row.item)
        if row.item in PROFILE_TARGETS:
            target = PROFILE_TARGETS[row.item]
            actual = profiles.approved_item_target(rom, item, owner=profile_owner)
        else:
            target = mega.FORMS[row.item][1]
            actual = mega.approved_item_target(rom, item, owner=mega_owner)
        if actual != target:
            raise RomError(f'Mega stone pickup requires the installed stone effect for item {row.item}')


def _map_flag_claims(data, extra_flags=()):
    claims = {row.flag: set() for row in (*PICKUPS, *OPTIONAL_PICKUPS)}
    claims.update((row.flag, set()) for group in PICKUP_GROUPS for row in group)
    claims[booster.FLAG] = set()
    claims.update((flag, set()) for flag in extra_flags)

    def pointer(site):
        return struct.unpack_from('<I', data, site)[0] - GBA_BASE

    for group, length in enumerate(GROUP_LENGTHS):
        group_table = pointer(MAP_GROUPS + 4 * group)
        if not 0 <= group_table <= len(data) - length * 4:
            raise RomError('Mega Z pickup map group table differs')
        for index in range(length):
            header = pointer(group_table + index * 4)
            if not 0 <= header <= len(data) - 28:
                raise RomError('Mega Z pickup map header differs')
            events = pointer(header + 4)
            if events == -GBA_BASE:
                continue
            if not 0 <= events <= len(data) - EVENTS_SIZE:
                raise RomError('Mega Z pickup event table differs')
            for kind, stride in ((0, 24), (3, BACKGROUND.size)):
                count, start = data[events + kind], pointer(events + 4 + kind * 4)
                if not count:
                    continue
                if not 0 <= start <= len(data) - count * stride:
                    if UNUSED_ARRAYS.get((group, index, kind)) != (events, count, GBA_BASE + start):
                        raise RomError('Mega Z pickup event array differs')
                    continue
                for site in range(start, start + count * stride, stride):
                    if kind == 0:
                        flag = struct.unpack_from('<H', data, site + 20)[0]
                    elif data[site + 5] in (7, 8):
                        flag = HIDDEN_FLAGS_START + struct.unpack_from('<H', data, site + 10)[0]
                    else:
                        continue
                    if flag in claims:
                        claims[flag].add((group, index, site))
    return claims


def _check_flags(rom, owners, rows=PICKUPS):
    claims = _map_flag_claims(rom.data)
    offsets = {}
    for row in rows:
        offset = offsets.get(row.header, row.record_offset)
        expected = {(*row.map_id, owners[row.item] + offset)} if row.item in owners else set()
        offsets[row.header] = offset + BACKGROUND.size
        if claims[row.flag] != expected:
            raise RomError(f'Mega Z pickup flag {row.flag:#x} has another map owner')
        for command in (0x29, 0x2A, 0x2B):
            if struct.pack('<BH', command, row.flag) in rom.data:
                raise RomError(f'Mega Z pickup flag {row.flag:#x} has a literal script user')
    if any(row in rows for row in OPTIONAL_PICKUPS):
        at = rom.pointer(booster.EVENTS_FIELD)
        expected = set() if at == booster.ORIGINAL_EVENTS else {(*booster.MAP, at + len(booster.ORIGINAL))}
        if claims[booster.FLAG] != expected:
            raise RomError('Mega Z pickups disagree with the Booster Energy flag owner')


def _owners(rom):
    rows = (*PICKUPS, *(row for row in OPTIONAL_PICKUPS if rom.pointer(row.header + 4) != row.events))
    groups = [(row,) for row in rows]
    for group in PICKUP_GROUPS:
        first = group[0]
        if rom.pointer(first.header + 4) != first.events:
            groups.append(group)
            rows += group
    _dependencies(rom, rows)
    owners = {}
    for row, *additional in groups:
        at = rom.pointer(row.header + 4)
        size = row.size + BACKGROUND.size * len(additional)
        if (at, at + size) not in rom.allocations or rom.read(at, size) != _payload(rom, row, at, additional):
            raise RomError(f'Mega Z pickup event differs for item {row.item}')
        owners.update((entry.item, at) for entry in (row, *additional))
    _check_flags(rom, owners, rows)
    return owners


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256:
        raise RomError('Mega Z pickup source fingerprint differs')
    for row in EVENT_TABLES:
        site = row.header + 4
        original = rom.source[row.events:row.events + EVENTS_SIZE]
        if (struct.unpack_from('<I', rom.source, site)[0] != GBA_BASE + row.events
                or original[3] != row.original_backgrounds):
            raise RomError('Mega Z pickup original event pointer differs')
        if not rom._writable(site, site + 4):
            rom.authorize(site, site + 4, 'Native one-time Mega stone pickup')


def validate(project):
    rom = project.rom
    try:
        if any(rom.pointer(row.header + 4) != row.events for row in EVENT_TABLES):
            _owners(rom)
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': str(error)}]
    return []


def install(project):
    rom = project.rom
    authorize(rom)
    _dependencies(rom)
    if any(rom.pointer(row.header + 4) != row.events for row in PICKUPS):
        raise RomError('Mega Z pickups require the original event tables')
    _check_flags(rom, {})
    with rom.transaction('Add both native one-time Mega Z stone pickups'):
        for row in PICKUPS:
            _install_row(rom, row)
        owners = _owners(rom)
    return [_receipt(row, owners[row.item]) for row in PICKUPS]


def add_lucario(project):
    """Add Lucarionite Z with the prior two map event allocations in place."""
    return _add_stone(project, LUCARIO_PICKUP)


def add_feraligatr(project):
    return _add_stone(project, FERALIGATR_PICKUP)


def add_meganium(project):
    return _add_stone(project, MEGANIUM_PICKUP)


def add_oldale_mart_stones(project):
    return _add_groups(project, (MART_PICKUPS,))[0]


def add_oldale_house_stones(project):
    return _add_groups(project, HOUSE_GROUPS)


def add_littleroot_stones(project):
    return _add_groups(project, (LITTLEROOT_PICKUPS,))[0]


def add_greninja_stone(project):
    return _add_groups(project, (GRENINJA_PICKUPS,))[0]


def add_petalburg_stones(project):
    return _add_groups(project, (PETALBURG_PICKUPS,))[0]


def add_rustboro_stones(project):
    return _add_groups(project, RUSTBORO_GROUPS)


def add_lilycove_stones(project):
    return _add_groups(project, LILYCOVE_GROUPS)


def _add_groups(project, groups):
    rom = project.rom
    authorize(rom)
    for row, *_ in groups:
        if rom.pointer(row.header + 4) != row.events:
            raise RomError('Mega stones require the original event tables')
    rows = tuple(row for group in groups for row in group)
    _dependencies(rom, rows)
    _check_flags(rom, {}, rows)
    with rom.transaction('Add one-time Mega stone pickups to native maps'):
        for row, *additional in groups:
            _install_row(rom, row, additional)
        owners = _owners(rom)
    return [{'items': [entry.item for entry in group], 'map': group[0].map_id,
             'positions': [entry.position for entry in group], 'owner': owners[group[0].item],
             'bytes': group[0].record_offset + BACKGROUND.size * len(group)}
            for group in groups]


def _add_stone(project, row):
    rom = project.rom
    authorize(rom)
    if rom.pointer(row.header + 4) != row.events:
        raise RomError('Stone pickup requires the original event table')
    owners = _owners(rom)
    _dependencies(rom, (row,))
    rows = tuple(candidate for candidate in (*PICKUPS, *OPTIONAL_PICKUPS)
                 if candidate == row or candidate.item in owners)
    _check_flags(rom, owners, rows)
    with rom.transaction(f'Add native one-time Mega stone pickup {row.item}'):
        _install_row(rom, row)
        owners = _owners(rom)
    return _receipt(row, owners[row.item])


def install_tatsugiri(project):
    return _add_stone(project, TATSUGIRI_PICKUP)


def _install_row(rom, row, additional=()):
    at = rom.allocate(row.size + BACKGROUND.size * len(additional), 4)
    rom.write(at, _payload(rom, row, at, additional))
    rom.write_pointer(row.header + 4, at)


def _receipt(row, owner):
    return {'item': row.item, 'map': row.map_id, 'position': row.position, 'flag': row.flag,
            'owner': owner, 'bytes': row.size}
