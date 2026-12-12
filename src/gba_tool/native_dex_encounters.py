"""Move event species to postgame Hoenn encounters using the native Pokédex."""

from dataclasses import dataclass
import re
import struct

from . import dex_alias_guard, native_dex_legacy_flags
from .adapters import encode_text
from .dragonize import _allocate_best
from .native_champions_mega_pickup import MAP_GROUPS
from .native_gimmighoul_chest import _branch, _compare, _message, _word
from .native_kubfu_encounter import GAME_CLEAR
from .native_paradox_encounters import BACKGROUND, _owned
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256


@dataclass(frozen=True)
class Site:
    species: int
    dex: int
    name: str
    level: int
    map_id: tuple[int, int]
    header: int
    events: int
    position: tuple[int, int]
    approach: tuple[int, int, int]
    wild_slot: int
    original_species: int
    prompt: str

    @property
    def field(self):
        return self.header + 4


SITES = (
    Site(1303, 1009, '波荡水', 75, (24, 1), 0x483EDC, 0x9DD51C, (20, 26), (20, 25, 5),
         0x9C8C3A, 490, '水边留下了波荡水的踪迹。{换行}要靠近看看吗？'),
    Site(1304, 1010, '铁斑叶', 75, (24, 52), 0x484470, 0x536494, (7, 3), (6, 3, 7),
         0x9F19AA, 651, '墙边传来铁斑叶的脚步声。{换行}要查看吗？'),
    Site(1319, 1025, '桃歹郎', 88, (9, 6), 0x483184, 0x52F65C, (8, 6), (9, 6, 6),
         0xA3F066, 1112, '台上摆着一件桃桃果摆饰。{换行}摆饰好像动了一下。{换行}要查看吗？'),
    Site(1295, 1001, '古简蜗', 60, (24, 11), 0x483FF4, 0xB11ED4, (13, 16), (12, 16, 7),
         0x9CE68A, 498, '苔藓间露出一片古旧木简。{换行}要查看吗？'),
    Site(1296, 1002, '古剑豹', 60, (24, 83), 0x4847D4, 0xA3970C, (7, 6), (7, 7, 4),
         0x9CF176, 895, '冰中有一道像剑的影子。{换行}要靠近吗？'),
    Site(1297, 1003, '古鼎鹿', 60, (24, 6), 0x483F68, 0x5343A8, (10, 10), (11, 10, 6),
         0x9CF1EA, 515, '石台上传来低沉的响声。{换行}要查看吗？'),
    Site(1298, 1004, '古玉鱼', 60, (24, 14), 0x484048, 0xA063F8, (5, 8), (6, 8, 6),
         0x6D17BE, 561, '岩缝里有两点玉色的微光。{换行}要靠近看看吗？'),
    Site(1308, 1014, '够赞狗', 70, (24, 98), 0x484978, 0x9CEC5C, (15, 8), (16, 8, 6),
         0x9C1976, 232, '岩壁上留下了够赞狗的爪印。{换行}要靠近看看吗？'),
    Site(1309, 1015, '愿增猿', 70, (24, 73), 0x4846BC, 0xA65778, (4, 4), (5, 4, 6),
         0x9F04DE, 218, '池边有愿增猿的踪迹。{换行}要查看吗？'),
    Site(1310, 1016, '吉雉鸡', 70, (24, 21), 0x48410C, 0x9D6DD8, (17, 26), (17, 27, 4),
         0x9C223E, 201, '山道上落着一根长羽毛。{换行}要查看吗？'),
)
DEX_SCRIPT = 0x08FF0611
DEX_SCRIPT_CODE = bytes.fromhex('10b5054c21786088024b00f002f8208210bd184765060c08e0750302')
PROMPT_OPERAND = 38


def _check_dex(number):
    # Native callnative reads mode var8004 and National Dex var8005, then
    # publishes the actual caught bit in the regular script RESULT variable.
    return struct.pack('<BHHBHHBI', 0x16, 0x8004, 1, 0x16, 0x8005, number, 0x23, DEX_SCRIPT)


def _program(at, text, site):
    caught = _check_dex(site.dex) + _compare(1)
    ask = b'\x69' + _message(text, 5) + _compare(1)
    battle = struct.pack('<BHBH', 0xB6, site.species, site.level, 0) + b'\xb7'
    done = at + 9 + len(caught) + 6 + len(ask) + 6 + len(battle)
    return (
        struct.pack('<BH', 0x2B, GAME_CLEAR) + _branch(0, done)
        + caught + _branch(1, done) + ask + _branch(5, done) + battle + b'\x6b\x02'
    )


def _original_events(project, site, owner):
    rom = project.rom
    group, index = site.map_id
    header = rom.pointer(rom.pointer(MAP_GROUPS + 4 * group) + 4 * index)
    original = rom.source[site.header:site.header + 28]
    current = rom.read(site.header, 28)
    events = rom.source[site.events:site.events + 20]
    # Fiery Path's two ignored, empty arrays point back at their own event
    # header. Count and identify those exact spare cells as well as the root.
    roots = {site.field}
    for kind, count in enumerate(events[:4]):
        operand = 4 + 4 * kind
        if count == 0 and events[operand:operand + 4] == _word(site.events):
            roots.add(site.events + operand)
    source_roots = {hit.start() for hit in re.finditer(re.escape(_word(site.events)), rom.source)}
    current_roots = {hit.start() for hit in re.finditer(re.escape(_word(owner)), rom.data)}
    if (header != site.header or original[4:8] != _word(site.events)
            or current != original[:4] + _word(owner) + original[8:]
            or source_roots != roots or current_roots != (roots if owner == site.events else {site.field})
            or rom.read(site.events, 20) != events):
        raise RomError(f'Dex encounter map ownership differs for {site.map_id}')
    layout = rom.pointer(header)
    width, height = struct.unpack('<II', rom.read(layout, 8))
    terrain = rom.pointer(layout + 12)
    if (rom.read(layout, 24) != rom.source[layout:layout + 24]
            or not 0 < width <= 200 or not 0 < height <= 200):
        raise RomError(f'Dex encounter original terrain differs for {site.map_id}')
    terrain_end = terrain + width * height * 2
    if rom.read(terrain, terrain_end - terrain) != rom.source[terrain:terrain_end]:
        from .compressed_map_rows_extra import CompressedMapRowsExtraRecovery

        layout_owner = [group, index, header, layout, width, height, terrain]
        if not any(isinstance(recovery, CompressedMapRowsExtraRecovery) and recovery.active
                   and any(layout_owner in row['owners'] for row in recovery.rows)
                   and not recovery.validate() for recovery in project.space_recovery.extra_recompressed_sprites):
            raise RomError(f'Dex encounter original terrain differs for {site.map_id}')
    backgrounds = b''
    for kind, stride, position in ((0, 24, 4), (1, 8, 0), (2, 16, 0), (3, 12, 0)):
        if not events[kind]:
            continue
        start = rom.pointer(site.events + 4 + kind * 4)
        count = events[kind] * stride
        payload = rom.read(start, count)
        if payload != rom.source[start:start + count]:
            raise RomError(f'Dex encounter original event records differ for {site.map_id}')
        if any(struct.unpack_from('<HH', payload, offset + position) == site.position
               for offset in range(0, count, stride)):
            raise RomError(f'Dex encounter tile conflicts with an original map event for {site.map_id}')
        if kind == 3:
            backgrounds = payload
    return events, backgrounds


def _events(at, original, backgrounds, site, script):
    header = original[:3] + bytes((original[3] + 1,)) + original[4:16] + _word(at + 20)
    return header + backgrounds + BACKGROUND.pack(*site.position, 0, 0, 0, GBA_BASE + script)


def _dependencies(project, installed, sites=SITES):
    rom = project.rom
    if not native_dex_legacy_flags.active(rom) or native_dex_legacy_flags.validate(project):
        raise RomError('Dex encounters require the active independent native caught bitmaps')
    if (rom.read(DEX_SCRIPT - GBA_BASE - 1, len(DEX_SCRIPT_CODE)) != DEX_SCRIPT_CODE
            or rom.read(0xC0664, 8) != bytes.fromhex('004b184751792509')):
        raise RomError('Dex encounter native caught reader differs')
    for start, end in ((0x1DB67C, 0x1DBA08), (0x9934C, 0x99360),
                       (0x1865CAC, 0x1865CF0), (0x1874A00, 0x1874C33)):
        if rom.read(start, end - start) != rom.source[start:end]:
            raise RomError(f'Dex encounter native dispatch differs at {start:#x}')
    table = dex_alias_guard._mapping(rom)
    names = rom.pointer(0x144)
    from .ogerpon_display import NAME as OGERPON_DISPLAY, SPECIES as OGERPON_SPECIES

    for site in sites:
        source = struct.pack('<H', site.original_species)
        expected = source if installed else struct.pack('<H', site.species)
        valid_names = (encode_text(site.name, 11),)
        if site.species == OGERPON_SPECIES and site.dex == 1017:
            valid_names += (encode_text(OGERPON_DISPLAY, 11),)
        if (rom.read(names + 11 * site.species, 11) not in valid_names
                or rom.read(table + 2 * (site.species - 1), 2) != struct.pack('<H', site.dex)
                or rom.source[site.wild_slot:site.wild_slot + 2] != source
                or rom.read(site.wild_slot, 2) != expected):
            raise RomError(f'Dex encounter species mapping or old random slot differs for {site.species}')


def _owner(project, sites=SITES):
    rom = project.rom
    _dependencies(project, True, sites)
    for site in sites:
        events = rom.pointer(site.field)
        original, backgrounds = _original_events(project, site, events)
        script = rom.pointer(events + 20 + len(backgrounds) + 8)
        prompt = rom.pointer(script + PROMPT_OPERAND)
        _owned(rom, events, _events(events, original, backgrounds, site, script))
        _owned(rom, script, _program(script, prompt, site))
        _owned(rom, prompt, encode_text(site.prompt))


def authorize(rom, sites=SITES):
    if rom.sha256 != VERIFIED_SHA256:
        raise RomError('Dex encounters require the verified original maps')
    for site in sites:
        if rom.source[site.field:site.field + 4] != _word(site.events):
            raise RomError(f'Dex encounter original map pointer differs for {site.map_id}')
        rom.authorize(site.field, site.field + 4, f'Verified dex encounter map pointer {site.map_id}')


def validate(project):
    try:
        if any(project.rom.pointer(site.field) != site.events for site in SITES):
            _owner(project)
        return []
    except (RomError, IndexError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Dex encounters: {error}'}]


def _apply_sites(project, sites):
    rom = project.rom
    report = []
    for site in sites:
        original, backgrounds = _original_events(project, site, site.events)
        row = next((r for r in project.wild_encounters._tables.values()
                    if r['payload'] <= site.wild_slot < r['payload'] + 48), None)
        if row is None or not row['candidate_eligible'] or (site.wild_slot - row['payload']) % 4 != 2:
            raise RomError(f'Dex encounter random slot lacks a typed land owner for {site.species}')
        prompt = encode_text(site.prompt)
        text = _allocate_best(rom, len(prompt), 0, len(rom.data))
        script = _allocate_best(rom, len(_program(0, text, site)), 0, len(rom.data))
        events = _allocate_best(rom, 20 + len(backgrounds) + 12, 0, len(rom.data))
        rom.write(text, prompt)
        rom.write(script, _program(script, text, site))
        rom.write(events, _events(events, original, backgrounds, site, script))
        rom.write_pointer(site.field, events)
        rom.write(site.wild_slot, struct.pack('<H', site.original_species))
        report.append({'species': site.species, 'dex': site.dex, 'level': site.level,
                       'map': site.map_id, 'position': site.position, 'text': text,
                       'script': script, 'former_slot': site.wild_slot})
    return report


def install(project):
    rom = project.rom
    authorize(rom)
    _dependencies(project, False)
    with rom.transaction('Add postgame Hoenn encounters closed by the native Pokédex'):
        report = _apply_sites(project, SITES)
        _owner(project)
        errors = [issue for issue in project.wild_encounters.validate() if issue['severity'] == 'error']
        if errors:
            raise RomError(errors[0]['message'])
    return report
