"""Offer both Charcadet armors for their original materials in Route 124."""

import hashlib
import struct

from . import evolution_items as evolution
from .adapters import encode_text
from .dragonize import _allocate_best
from .item_numbering import current_id
from .native_champions_mega_pickup import MAP_GROUPS
from .native_gimmighoul_chest import _branch, _compare, _message, _word
from .rom import RomError
from .rom_profiles import VERIFIED_SHA256


MAP, POSITION = (33, 0), (8, 6)
HEADER, ORIGINAL_EVENTS, ORIGINAL_OBJECT = 0x485D44, 0x9C0FE4, 0x9C0F98
FIELD, EVENTS_SIZE = HEADER + 4, 68
COST, FIND = 10, 5
CLOSE = b'\x6b\x02'
BATTLE_OUTCOME = bytes.fromhex('260d80b700')
MESSAGE_TEXTS = ('换到了铠甲。可以给炭小侍使用。', '背包放不下了。', '收集到了5块碎片。')
TRADES = (
    (1000, 812, 489, 35, '铜镜怪的碎片', '铜镜怪', '庆祝之铠'),
    (1069, 814, 1156, 30, '来悲茶的碎片', '来悲茶', '咒术之铠'),
)
DEPENDENCIES = (
    (HEADER, 28, '7243e4689e6f3ca0ec2f63ef3017aad0c8cff836515ccf924ce4d0338689dd0e'),
    (ORIGINAL_EVENTS, 20, '7e6a82db03bc06ab142f744fe6cc8132173da7a65eb329b1f036a16dc3df161f'),
    (0x457368, 24, 'c07aa5956757f0cae65ed05023e6b50b71bf2f986dcaadbbb3bb1729665e76af'),
    (0x4572B4, 180, '650cd5d646f2908270faa59dbce390170422bd9118d08076f518c47a26a683ad'),
    (ORIGINAL_OBJECT, 24, '0e7d9c40dfc67384f0dd61908b9771704e1f3db85d3af393c4d5561b0eb24483'),
    (0x9C0FC8, 16, '35619c8f0ec1a02801cf817fdf9a0cfbaadd1abfb992c0628034cb41d56693a6'),
    (0x9C0FD8, 12, '47d68780d2f9bf0e3df4492fb20ba4db8a04a4c91c5f53e394ec12f091474f2d'),
    (0x270A32, 0x531, '2c5cabe1ab400abf56b374a373dafcbb7bbe877c2a987f83d33cefb0d07567e5'),
    (0x1DB67C, 908, 'bb220bfeaa03ddd76aca61f8357a96a3353aec3d7fde3f93135241207f62c300'),
    (0x3FBEE4, 28, '0be4f51bf75910d6d211df2eae2beaf4162c5927d0e0aba22090c3e05cec0a59'),
    (0x1865CAC, 68, 'c178f53eb7ec33139ade5ef8d2be838eb529d35136faca140028e31c2d72b0bf'),
    (0x1874A00, 563, 'fbca15437f297c31712509eff861a1e04aac9d97e417973081d997870456565d'),
)


def _item(command, item, quantity):
    return struct.pack('<BHH', command, item, quantity)


def _goto(at):
    return b'\x05' + _word(at)


def _text(at):
    return _message(at, 4) + CLOSE


def _offer(prompts, exchanges):
    return b'\x69\x5a' + b''.join(
        _message(prompt, 5) + _compare(1) + _branch(1, target)
        for prompt, target in zip(prompts, exchanges)
    ) + CLOSE


def _exchange(material, reward, survey, success, full):
    # Check both requirements, then undo the debit if the final native add fails.
    return (
        _item(0x47, material, COST) + _compare(1) + _branch(5, survey)
        + _item(0x46, reward, 1) + _compare(1) + _branch(5, full)
        + _item(0x45, material, COST) + _compare(1) + _branch(5, survey)
        + _item(0x44, reward, 1) + _compare(1) + _branch(1, success)
        + _item(0x44, material, COST) + _goto(full)
    )


def _survey(at, prompt, material, species, level, collected, full):
    ask = _message(prompt, 5) + _compare(1)
    battle = struct.pack('<BHBH', 0xB6, species, level, 0) + b'\xb7' + BATTLE_OUTCOME
    collect = _item(0x44, material, FIND) + _compare(1) + _branch(5, full) + _goto(collected)
    award = at + len(ask) + 6 + len(battle) + 22
    done = award + len(collect)
    return (
        ask + _branch(5, done) + battle
        + _compare(1) + _branch(1, award)
        + _compare(7) + _branch(5, done)
        + collect + CLOSE
    )


def _events(rom, at, offer):
    original = bytearray(rom.source[ORIGINAL_EVENTS:ORIGINAL_EVENTS + 20])
    original[0] = 2
    original[4:8] = _word(at + 20)
    npc = bytearray(24)
    npc[:4] = bytes((2, 0x2E, 0, 0))
    struct.pack_into('<HH', npc, 4, *POSITION)
    npc[9] = 8
    npc[16:20] = _word(offer)
    return bytes(original) + rom.source[ORIGINAL_OBJECT:ORIGINAL_OBJECT + 24] + bytes(npc)


def _labels(trade):
    *_, item, species, armor = trade
    return (f'用10块{item}换{armor}吗？', f'碎片不够。{{换行}}要和{species}对战收集碎片吗？')


def _trades(rom):
    return tuple((current_id(rom, material), *rest) for material, *rest in TRADES)


def _dependencies(project, events):
    rom = project.rom
    if (rom.sha256 != VERIFIED_SHA256
            or rom.pointer(rom.pointer(MAP_GROUPS + MAP[0] * 4) + MAP[1] * 4) != HEADER
            or rom.source.count(_word(ORIGINAL_EVENTS)) != 1 or rom.data.count(_word(events)) != 1):
        raise RomError('Charcadet barter requires the original Route 124 collector house')
    for at, size, digest in DEPENDENCIES:
        original = rom.source[at:at + size]
        current = rom.read(at, size)
        if at == HEADER:
            current = current[:4] + _word(ORIGINAL_EVENTS) + current[8:]
        if hashlib.sha256(original).hexdigest() != digest or current != original:
            raise RomError(f'Charcadet barter native dependency differs at {at:#x}')
    adapter = project.adapter
    if adapter.get_record('species', evolution.SPECIES['SPECIES_CHARCADET'])['name'] != '炭小侍':
        raise RomError('Charcadet barter species identity differs')
    for index, (material, reward, species, _, item, name, armor) in enumerate(_trades(rom)):
        resource = adapter.get_record('items', material)
        if resource['name'] != item or resource['pocket'] != 1 or resource['hold_effect'] != 0:
            raise RomError('Charcadet barter requires its original fragment items')
        if (adapter.get_record('species', species)['name'] != name
                or adapter.get_record('items', reward)['name'] != armor
                or not evolution.is_evolution_item(rom, adapter, reward)):
            raise RomError('Charcadet barter requires the native armor evolution and material species')
        target = (evolution.SPECIES['SPECIES_ARMAROUGE'], evolution.SPECIES['SPECIES_CERULEDGE'])[index]
        rows = adapter.get_record('evolutions', evolution.SPECIES['SPECIES_CHARCADET'])['evolutions']
        if not any(row['method'] == 7 and row['parameter'] == reward and row['target'] == target for row in rows):
            raise RomError('Charcadet barter requires the actual armor evolution targets')


def _allocation(rom, at, payload):
    if (at, at + len(payload)) not in rom.allocations or rom.read(at, len(payload)) != payload:
        raise RomError(f'Charcadet barter payload differs at {at:#x}')


def _owner(project):
    rom = project.rom
    events = rom.pointer(FIELD)
    _dependencies(project, events)
    offer = rom.pointer(events + 60)
    prompts = tuple(rom.pointer(offer + offset) for offset in (4, 23))
    exchanges = tuple(rom.pointer(offer + offset) for offset in (17, 36))
    _allocation(rom, events, _events(rom, events, offer))
    _allocation(rom, offer, _offer(prompts, exchanges))
    for trade, prompt, exchange in zip(_trades(rom), prompts, exchanges):
        material, reward, species, level, *_ = trade
        survey, full, success = (rom.pointer(exchange + offset) for offset in (12, 28, 60))
        field_text, collected = rom.pointer(survey + 2), rom.pointer(survey + 70)
        _allocation(rom, exchange, _exchange(material, reward, survey, success, full))
        _allocation(rom, survey, _survey(survey, field_text, material, species, level, collected, full))
        for origin, label in zip((prompt, field_text), _labels(trade)):
            _allocation(rom, origin, encode_text(label))
        for label, block in zip(MESSAGE_TEXTS, (success, full, collected)):
            text = rom.pointer(block + 2)
            _allocation(rom, block, _text(text))
            _allocation(rom, text, encode_text(label))
    return events, offer, exchanges


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256 or rom.source[FIELD:FIELD + 4] != _word(ORIGINAL_EVENTS)):
        raise RomError('Charcadet barter requires the verified collector map')
    rom.authorize(FIELD, FIELD + 4, 'Verified armor barter collector events pointer')


def validate(project):
    try:
        if project.rom.pointer(FIELD) != ORIGINAL_EVENTS:
            _owner(project)
        return []
    except (RomError, IndexError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Charcadet barter: {error}'}]


def install(project):
    rom = project.rom
    trades = _trades(rom)
    if rom.pointer(FIELD) != ORIGINAL_EVENTS:
        raise RomError('Charcadet barter requires the original map events pointer')
    _dependencies(project, ORIGINAL_EVENTS)
    authorize(rom)
    with rom.transaction('Add a Route 124 trade for both Charcadet armors'):
        def put(payload):
            at = _allocate_best(rom, len(payload), 0, len(rom.data))
            rom.write(at, payload)
            return at

        success, full, collected = [put(_text(put(encode_text(label)))) for label in MESSAGE_TEXTS]
        prompts, exchanges = [], []
        for trade in trades:
            material, reward, species, level, *_ = trade
            barter_text, survey_text = [put(encode_text(label)) for label in _labels(trade)]
            survey_size = len(_survey(0, survey_text, material, species, level, collected, full))
            survey = _allocate_best(rom, survey_size, 0, len(rom.data))
            rom.write(survey, _survey(survey, survey_text, material, species, level, collected, full))
            prompts.append(barter_text)
            exchanges.append(put(_exchange(material, reward, survey, success, full)))
        offer = put(_offer(prompts, exchanges))
        events = _allocate_best(rom, EVENTS_SIZE, 0, len(rom.data))
        rom.write(events, _events(rom, events, offer))
        rom.write_pointer(FIELD, events)
        _owner(project)
    return {'map': MAP, 'position': POSITION, 'events': events, 'offer': offer, 'exchanges': exchanges,
            'cost': COST, 'survey_reward': FIND, 'materials': [trade[0] for trade in trades],
            'armors': [trade[1] for trade in trades]}
