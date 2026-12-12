"""Add three DLC evolution item locations and a Dragon Cheer teaching entrance."""

from dataclasses import dataclass
from hashlib import sha256
import re
import struct

from . import evolution_items, native_dex_encounters as encounters, teaching_extra
from .adapters import encode_text
from .dragonize import _allocate_best
from .gimmighoul_evolution import _assemble
from .legacy_evolution_items import _bl
from .native_champions_mega_pickup import BACKGROUND, EVENTS_SIZE, HIDDEN_FLAGS_START, MAP_GROUPS, _map_flag_claims
from .native_gimmighoul_chest import _branch, _compare, _message, _word
from .rocky_payload import _bl_target
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256


@dataclass(frozen=True)
class Site:
    map_id: tuple[int, int]
    header: int
    events: int
    position: tuple[int, int]
    approach: tuple[int, int]
    item: int = 0
    flag: int = 0
    prompt: str = ''

    @property
    def field(self):
        return self.header + 4


APPLE = Site((31, 0), 0x485CD4, 0x9C0B78, (8, 5), (8, 6), 841,
             prompt='树果大师家的代售摊。{换行}要买蜜汁苹果吗？')
TEACUP = Site((34, 25), 0xB6E324, 0x9CBC40, (5, 9), (5, 10), 842, 0x2B9)
ALLOY = Site((24, 4), 0x483F30, 0x9F678C, (20, 18), (20, 19), 859, 0x4E3)
TUTOR = Site((24, 3), 0x483F14, 0xA3ECDC, (7, 13), (7, 14),
             prompt='洞里的回声有助于练习龙声鼓舞。{换行}要回忆招式吗？')
SITES = (APPLE, TEACUP, ALLOY, TUTOR)
ITEMS = {841: (1141, 1305, '蜜汁苹果'), 842: (1306, 1307, '凡作茶碗'),
         859: (1186, 1312, '复合金属')}
TUTOR_ENTRY, DRAGON_CHEER = 0x2013A8, 1000
TUTOR_PREFIX = bytes.fromhex('476f000100210d8000000601521420080f004115200809051900800d80210080000006015214200805d613200802')
TUTOR_ORIGINAL_EVENTS = 0x0852E634
DISPATCH_COMPARE = 256 + 14
ORIGINAL_COMPARE = bytes.fromhex('0e4b9a42')

# The lone script-like sequence for each flag belongs to a checked compressed
# graphic. Aligned integer matches are known sprite-table tags, not flag uses.
FLAG_EVIDENCE = (
    (TEACUP, 0x159318C, 0x1593174, 0x159319C, 'd3076fa31d252931b0392246774072f87d40e8529db7dd9ab896b96c571d137f',
     (0xF280CC,), (0xF28FE0,)),
    (ALLOY, 0x1499FB7, 0x1499D20, 0x149A160, 'e8c77866a9117aba69d627e8c4348a90fd69b0836dcf5c20e7483aed531c7e27',
     (), (0xF2B0D0, 0xF47AE0)),
)

# The larger species tables retain these exact palette tag rows. Their old
# bytes also remain in the image, so both locations occur in a flag scan.
RELOCATED_PALETTE_TAGS = {
    TEACUP: (('shiny', 0x134, 197, 0xF28FE0),),
    ALLOY: (('normal', 0x130, 1251, 0xF47AE0), ('shiny', 0x134, 1251, 0xF2B0D0)),
}


def _copied_palette_tags(rom, layout, site):
    if layout is None:
        return set()
    count, = struct.unpack('<I', rom.read(0x1D00210, 4))
    expected = set()
    for table, reference, species, old_tag in RELOCATED_PALETTE_TAGS[site]:
        start = layout[table]
        row = start + species * 8
        if (rom.pointer(reference) != start or (start, start + count * 8) not in rom.allocations
                or rom.read(row, 8) != rom.read(old_tag - 4, 8)
                or rom.read(row + 4, 4) != struct.pack('<I', site.flag)):
            raise RomError(f'DLC item flag {site.flag:#x} has different relocated palette evidence')
        expected.add(row + 4)
    return expected


def _flags(rom, owners):
    from .native_next103_species import grown_layout

    layout = grown_layout(rom)
    flags = tuple(site.flag for site in SITES if site.flag)
    for live, data in ((False, rom.source), (True, rom.data)):
        claims = _map_flag_claims(data, flags)
        for site, hit, start, end, digest, old_tags, tags in FLAG_EVIDENCE:
            expected = {(*site.map_id, owners[site] + EVENTS_SIZE)} if live and site in owners else set()
            if claims[site.flag] != expected or sha256(data[start:end]).hexdigest() != digest:
                raise RomError(f'DLC item flag {site.flag:#x} already has a map owner or its graphic evidence differs')
            script_hits = {match.start() for op in (0x29, 0x2A, 0x2B) for match in re.finditer(
                re.escape(struct.pack('<BH', op, site.flag)), data)}
            literal = struct.pack('<I', site.flag)
            aligned = {match.start() for match in re.finditer(re.escape(literal), data) if match.start() % 4 == 0}
            expected_tags = set(tags) | _copied_palette_tags(rom, layout, site) if live else set(old_tags)
            if script_hits != {hit} or aligned != expected_tags:
                raise RomError(f'DLC item flag {site.flag:#x} has an unreviewed consumer')


def _check_items_and_tutor(project):
    rom, adapter = project.rom, project.adapter
    for item, (species, target, name) in ITEMS.items():
        record = adapter.get_record('items', item)
        rows = adapter.get_record('evolutions', species)['evolutions']
        if (record['name'] != name or not 0 < record['price'] <= 9999
                or not evolution_items.is_evolution_item(rom, adapter, item)
                or not any(row['method'] == 7 and row['parameter'] == item and row['target'] == target for row in rows)):
            raise RomError(f'DLC evolution item identity or native evolution route differs for {item}')
    if (rom.read(TUTOR_ENTRY, len(TUTOR_PREFIX)) != TUTOR_PREFIX
            or adapter.get_record('moves', DRAGON_CHEER)['name'] != '龙声鼓舞'
            or teaching_extra.validate(project)):
        raise RomError('DLC teaching requires the intact Heart Scale and Dragon Cheer menu')


def _program(at, text, target, *, shop):
    offer = b'\x69' + _message(text, 5) + _compare(1)
    action = bytes((0x86 if shop else 0x05,)) + _word(target)
    return offer + _branch(5, at + len(offer) + 6 + len(action)) + action + b'\x6b\x02'


def _events(original, at, site, script):
    if not site.flag:
        return encounters._events(at, original, b'', site, script)
    header = original[:3] + b'\x01' + original[4:16] + _word(at + EVENTS_SIZE)
    record = BACKGROUND.pack(*site.position, 3, 7, 0, site.item, site.flag - HIDDEN_FLAGS_START)
    return header + record


def _allocation(rom, at, payload):
    if (at, at + len(payload)) not in rom.allocations or rom.read(at, len(payload)) != payload:
        raise RomError(f'DLC evolution site payload differs at {at:#x}')


def _tutor_event(rom):
    at = rom.pointer(TUTOR.field)
    group, index = TUTOR.map_id
    if (rom.sha256 != VERIFIED_SHA256
            or rom.pointer(rom.pointer(MAP_GROUPS + group * 4) + index * 4) != TUTOR.header
            or rom.source[TUTOR.field:TUTOR.field + 4] != _word(TUTOR.events)
            or at == TUTOR.events or rom.data.count(_word(at)) != 1):
        raise RomError('The Meteor Falls reminder requires its sole live map owner')
    script = rom.pointer(at + EVENTS_SIZE + 8)
    text = rom.pointer(script + 3)
    _allocation(rom, at, _events(rom.source[TUTOR.events:TUTOR.events + EVENTS_SIZE], at, TUTOR, script))
    _allocation(rom, script, _program(script, text, TUTOR_ENTRY, shop=False))
    _allocation(rom, text, encode_text(TUTOR.prompt))


def _tutor_comparison():
    # Preserve the original cmp flags for the caller's existing BNE.
    return _assemble([
        ('ldr', 3, TUTOR_ORIGINAL_EVENTS), ('h', 0x429A), ('b', 0, 'done'),
        ('ldr', 3, GBA_BASE + TUTOR.field), ('h', 0x681B, 0x429A),
        ('label', 'done'), ('h', 0x4770),
    ])


def normalize_tutor_dispatch(rom, bundle, actual):
    """Normalize only the exact second native entry for older ownership checks."""
    raw = actual[DISPATCH_COMPARE:DISPATCH_COMPARE + 4]
    if raw == ORIGINAL_COMPARE:
        return actual, []
    at = bundle + DISPATCH_COMPARE
    target = _bl_target(at, raw)
    code = _tutor_comparison()
    if raw != _bl(at, target):
        raise RomError('The Meteor Falls reminder comparison branch differs')
    _allocation(rom, target, code)
    _tutor_event(rom)
    restored = actual[:DISPATCH_COMPARE] + ORIGINAL_COMPARE + actual[DISPATCH_COMPARE + 4:]
    return restored, [(target, code)]


def _install_tutor_dispatch(rom):
    at = rom.pointer(0x6E0B8) - 257 + DISPATCH_COMPARE
    if rom.read(at, 4) != ORIGINAL_COMPARE:
        raise RomError('The original reminder map comparison differs')
    code = _tutor_comparison()
    target = _allocate_best(rom, len(code), max(0, at + 4 - (1 << 22)),
                            min(len(rom.data), at + 4 + (1 << 22)))
    rom.write(target, code)
    rom.write(at, _bl(at, target))


def _check(project, installed):
    rom = project.rom
    _check_items_and_tutor(project)
    owners = {site: rom.pointer(site.field) for site in SITES} if installed else {}
    for site in SITES:
        at = owners.get(site, site.events)
        if rom.pointer(site.field) != at:
            raise RomError(f'DLC evolution site {site.map_id} already has another owner')
        original, backgrounds = encounters._original_events(project, site, at)
        if backgrounds:
            raise RomError(f'DLC evolution site {site.map_id} already has background events')
        if not installed:
            continue
        script = None if site.flag else rom.pointer(at + EVENTS_SIZE + 8)
        _allocation(rom, at, _events(original, at, site, script))
        if script is not None:
            text, target = rom.pointer(script + 3), rom.pointer(script + 21)
            _allocation(rom, text, encode_text(site.prompt))
            _allocation(rom, script, _program(script, text, target, shop=site == APPLE))
            if site == APPLE:
                _allocation(rom, target, struct.pack('<HH', site.item, 0))
            elif target != TUTOR_ENTRY:
                raise RomError('DLC teaching site no longer reaches the original reminder')
    _flags(rom, owners)
    if installed and rom.read(rom.pointer(0x6E0B8) - 257 + DISPATCH_COMPARE, 4) == ORIGINAL_COMPARE:
        raise RomError('The Meteor Falls site is missing its exact reminder entry guard')


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or any(rom.source[s.field:s.field + 4] != _word(s.events) for s in SITES):
        raise RomError('DLC evolution sites require the verified original event roots')
    for site in SITES:
        if not rom._writable(site.field, site.field + 4):
            rom.authorize(site.field, site.field + 4, 'Native DLC evolution sites map roots')


def validate(project):
    try:
        if any(project.rom.pointer(site.field) != site.events for site in SITES):
            _check(project, True)
        return []
    except (RomError, ValueError, IndexError, KeyError, struct.error) as error:
        return [{'severity': 'error', 'message': 'DLC evolution sites: ' + str(error)}]


def _put(rom, data):
    at = _allocate_best(rom, len(data), 0, len(rom.data))
    rom.write(at, data)
    return at


def install(project):
    rom = project.rom
    authorize(rom)
    _check(project, False)
    with rom.transaction('Add four native DLC evolution acquisition locations'):
        for site in SITES:
            script = None
            if not site.flag:
                text = _put(rom, encode_text(site.prompt))
                target = _put(rom, struct.pack('<HH', site.item, 0)) if site == APPLE else TUTOR_ENTRY
                length = len(_program(0, text, target, shop=site == APPLE))
                script = _allocate_best(rom, length, 0, len(rom.data))
                rom.write(script, _program(script, text, target, shop=site == APPLE))
            at = _allocate_best(rom, EVENTS_SIZE + BACKGROUND.size, 0, len(rom.data))
            rom.write(at, _events(rom.source[site.events:site.events + EVENTS_SIZE], at, site, script))
            rom.write_pointer(site.field, at)
        _install_tutor_dispatch(rom)
        _check(project, True)
    return [{'map': site.map_id, 'position': site.position, 'field': site.field,
             'item': site.item or None, 'item_flag': site.flag or None} for site in SITES]
