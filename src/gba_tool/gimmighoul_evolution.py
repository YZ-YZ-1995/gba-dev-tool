"""Reuse native level evolution and bag routines for Gimmighoul's coins."""
import struct

from .adapters import encode_text
from .item_numbering import current_id
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .shop_descriptions import matches_replacement

SPECIES, TARGET, COIN, COUNT = 1293, 1294, 1106, 999
DESCRIPTION = '收集999枚后索财灵升级时会进化。'
DISPATCH = 0x1F081C4 + 4 * 4
SUCCESS = 0x13E9CC
ORIGINAL_DISPATCH = 0x09F055E0
ORIGINAL_SUCCESS = bytes.fromhex('0b212cf76df94846')


def _assemble(instructions):
    words, labels, branches, calls, literals = [], {}, [], [], []
    for kind, *args in instructions:
        if kind == 'h':
            words.extend(args)
        elif kind == 'label':
            labels[args[0]] = len(words) * 2
        elif kind == 'b':
            branches.append((len(words), *args)); words.append(0)
        elif kind == 'ldr':
            literals.append((len(words), *args)); words.append(0)
        elif kind == 'bl':
            calls.append((len(words), args[0])); words.extend((0, 0))
    for pos, cond, label in branches:
        delta = labels[label] - (pos * 2 + 4)
        if delta % 2 or not -256 <= delta <= 254:
            raise RomError('Coin evolution branch out of range')
        words[pos] = 0xD000 | (cond << 8) | ((delta // 2) & 0xFF)
    for pos, label in calls:
        delta = labels[label] - (pos * 2 + 4)
        words[pos] = 0xF000 | ((delta >> 12) & 0x7FF)
        words[pos + 1] = 0xF800 | ((delta >> 1) & 0x7FF)
    if len(words) % 2:
        words.append(0x46C0)
    data = bytearray(struct.pack('<' + 'H' * len(words), *words))
    for pos, reg, value in literals:
        delta = len(data) - ((pos * 2 + 4) & ~3)
        if delta % 4 or not 0 <= delta <= 1020:
            raise RomError('Coin evolution literal out of range')
        struct.pack_into('<H', data, pos * 2, 0x4800 | reg << 8 | (delta // 4))
        data.extend(struct.pack('<I', value))
    return bytes(data)


def condition_code(*, coin=None):
    coin = COIN if coin is None else coin
    return _assemble([
        ('h', 0x9B07), ('ldr', 2, SPECIES), ('h', 0x4293),
        ('b', 1, 'normal'), ('h', 0xB50F), ('ldr', 0, coin),
        ('ldr', 1, COUNT), ('ldr', 3, 0x080D6725),
        ('bl', 'call'), ('h', 0x2800), ('b', 0, 'failed'),
        ('h', 0xBC0F, 0xBC08, 0x469E),
        ('label', 'normal'), ('ldr', 3, 0x09F055E1), ('h', 0x4718),
        ('label', 'failed'), ('h', 0xBC0F, 0xBC08, 0x469E),
        ('ldr', 3, 0x09F05629), ('h', 0x4718), ('label', 'call'), ('h', 0x4718),
    ])


def success_code(clear_roaming=False, *, coin=None):
    coin = COIN if coin is None else coin
    clear = []
    if clear_roaming:
        from .native_gimmighoul_roaming import TAG

        # The first saved argument is the actual mon. Remove only the known
        # roaming marker and adjust the checksum before native SetMonData.
        clear = [('h', 0x9800, 0x8D41), ('ldr', 2, TAG), ('h', 0x4291), ('b', 1, 'resume'),
                 ('h', 0x2300, 0x8543, 0x8B81, 0x1A89, 0x8381)]
    return _assemble([
        ('h', 0x210B, 0xB50F, 0x8962), ('ldr', 3, SPECIES), ('h', 0x429A),
        ('b', 1, 'resume'), ('h', 0x89A2), ('ldr', 3, TARGET),
        ('h', 0x429A), ('b', 1, 'resume'), ('ldr', 0, coin),
        ('ldr', 1, COUNT), ('ldr', 3, 0x080D6AA5), ('bl', 'call'),
        *clear,
        ('label', 'resume'), ('h', 0xBC0F, 0xBC08, 0x469E),
        ('ldr', 3, 0x0806ACAD), ('bl', 'call'), ('h', 0x4648),
        ('ldr', 3, 0x0813E9D3), ('h', 0x469E),
        ('ldr', 3, 0x0813E9D5), ('h', 0x4718), ('label', 'call'), ('h', 0x4718),
    ])


def success_owner(rom):
    jump = rom.read(SUCCESS, 8)
    if jump[:4] != bytes.fromhex('004b1847'):
        raise RomError('Coin evolution success jump differs')
    at = struct.unpack_from('<I', jump, 4)[0]-GBA_BASE-1
    for mode in (False, True):
        code = success_code(mode, coin=current_id(rom, COIN))
        if at % 4 == 0 and (at, at+len(code)) in rom.allocations and rom.read(at, len(code)) == code:
            return at, mode
    raise RomError('Coin evolution success code differs from its registered allocation')


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256
            or rom.source[DISPATCH:DISPATCH + 4] != struct.pack('<I', ORIGINAL_DISPATCH)
            or rom.source[SUCCESS:SUCCESS + 8] != ORIGINAL_SUCCESS):
        raise RomError('Coin evolution requires verified native code')
    rom.authorize(DISPATCH, DISPATCH + 4, 'Native level evolution dispatch')
    rom.authorize(SUCCESS, SUCCESS + 8, 'Native evolution success call')


def validate(project):
    rom = project.rom
    try:
        dispatch = struct.unpack('<I', rom.read(DISPATCH, 4))[0]
        call = rom.read(SUCCESS, 8)
        if dispatch == ORIGINAL_DISPATCH and call == ORIGINAL_SUCCESS:
            if project.adapter.species_count > SPECIES:
                rows = project.adapter.get_record('evolutions', SPECIES)['evolutions']
                if any(row['method'] == 4 and row['target'] == TARGET for row in rows):
                    raise RomError('Coin evolution row exists without its hooks')
            return []
        first = dispatch - GBA_BASE
        coin = current_id(rom, COIN)
        condition = condition_code(coin=coin)
        if (first, first+len(condition)) not in rom.allocations or rom.read(first, len(condition)) != condition:
            raise RomError('Coin evolution code differs from its registered allocation')
        success_owner(rom)
        for ident, name in ((SPECIES, '索财灵'), (TARGET, '赛富豪')):
            if project.adapter.get_record('species', ident)['name'].strip() != name:
                raise RomError('Coin evolution species identity differs')
        item = project.adapter.get_record('items', coin)
        text = rom.pointer(project.item_addition.offset + coin * 44 + 20)
        if (item['name'].strip() != '索财灵的硬币' or item['description'] != DESCRIPTION
                and not matches_replacement(rom, coin, text, encode_text(DESCRIPTION))):
            raise RomError('Coin item identity differs')
        rows = project.adapter.get_record('evolutions', SPECIES)['evolutions']
        if rows[0] != {'method': 4, 'qualifier': 0, 'parameter': 1, 'target': TARGET, 'auxiliary': 0} or any(any(r.values()) for r in rows[1:]):
            raise RomError('Coin evolution row differs')
        return []
    except (RomError, IndexError, KeyError, ValueError, struct.error) as exc:
        return [{'severity': 'error', 'message': 'Coin evolution: ' + str(exc)}]


def install(project):
    rom, adapter = project.rom, project.adapter
    coin = current_id(rom, COIN)
    authorize(rom)
    if rom.read(DISPATCH, 4) != struct.pack('<I', ORIGINAL_DISPATCH) or rom.read(SUCCESS, 8) != ORIGINAL_SUCCESS:
        raise RomError('Coin evolution requires untouched native hooks')
    for ident, name in ((SPECIES, '索财灵'), (TARGET, '赛富豪')):
        if adapter.get_record('species', ident)['name'].strip() != name:
            raise RomError('Coin evolution species identity differs')
    if adapter.get_record('items', coin)['name'].strip() != '索财灵的硬币':
        raise RomError('Coin item identity differs')
    if any(any(row.values()) for row in adapter.get_record('evolutions', SPECIES)['evolutions']):
        raise RomError('Gimmighoul evolution is already occupied')
    condition, success = condition_code(coin=coin), success_code(coin=coin)
    with rom.transaction('Reuse level-up and bag for Gimmighoul evolution'):
        a = rom.allocate(len(condition), 4)
        b = rom.allocate(len(success), 4)
        rom.write(a, condition)
        rom.write(b, success)
        rom.write(DISPATCH, struct.pack('<I', GBA_BASE + a))
        rom.write(SUCCESS, bytes.fromhex('004b1847') + struct.pack('<I', GBA_BASE + b + 1))
        adapter.update_record('evolutions', SPECIES, {'evolutions': [
            {'method': 4, 'qualifier': 0, 'parameter': 1, 'target': TARGET, 'auxiliary': 0}]})
        adapter.update_record('items', coin, {'description': DESCRIPTION})
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'coin': coin, 'count': COUNT, 'condition': a, 'success': b}


def enable_wild_acquisition(project):
    if (project.rom.read(DISPATCH, 4) == struct.pack('<I', ORIGINAL_DISPATCH)
            or validate(project)):
        raise RomError('Coin evolution must be installed first')
    if (project.adapter.get_record('species', SPECIES)['items'] != [0, 0]
            or not any(SPECIES in project.wild_encounters._species(table)
                       for table in project.wild_encounters._tables.values())):
        raise RomError('Wild Gimmighoul carrier or encounter differs')
    coin = current_id(project.rom, COIN)
    # shortcut: one coin per wild encounter; replace when chest-coin events exist.
    with project.rom.transaction('Put coins on wild Gimmighoul'):
        project.adapter.update_record('species', SPECIES, {'items': [coin, coin]})
        if project.adapter.get_record('species', SPECIES)['items'] != [coin, coin]:
            raise RomError('Coin carrier readback differs')
    return {'species': SPECIES, 'item': coin, 'chance': '100%'}
