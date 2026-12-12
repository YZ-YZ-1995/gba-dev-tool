"""Add two independent coin chests through the original map script engine."""

from dataclasses import dataclass
import hashlib
import struct

from . import native_encounter_flags, native_gimmighoul_chest as chest, native_kubfu_encounter as kubfu
from .adapters import encode_text
from .dragonize import _allocate_best
from .item_numbering import current_id
from .native_champions_mega_pickup import MAP_GROUPS
from .rom import RomError
from .rom_profiles import VERIFIED_SHA256


@dataclass(frozen=True)
class Site:
    map_id: tuple[int, int]
    position: tuple[int, int]
    header: int
    events: int
    level: int
    flag: int
    prompt: str
    checks: tuple[tuple[int, int, str], ...]

    @property
    def field(self):
        return self.header + 4


SHIP = Site(
    (24, 56), (12, 15), 0x4844E0, 0x5367F4, 20, native_encounter_flags.SHIP,
    '木箱旁有一只旧宝箱。{换行}要打开看看吗？',
    (
        (0x4844E0, 28, '7e26f717f40fbc6c92f703eaed6fe593149805a1dd32f796676fd12521257574'),
        (0x5367F4, 20, 'cdfcacf7f2fe08a300f752c8bb52f4d1442a8e67573f40104c949c579cc29466'),
        (0x43FED8, 24, '01c4031cd963d855f673bec97c3620de07323938aba9ad596d4f0081b0e98ace'),
        (0x43FC74, 612, 'a4e0e66623217ae42c3a01c8c94928a38b7232e22d9438bdcce5293bbb801060'),
        (0x536764, 96, 'f7365a3ef51ba37c113f765d6467fe6a451c4775b663d7062c8dc99aa04b11cb'),
        (0x5367C4, 48, 'b6f0e0c49eba07ae013b5e56db176a3e94c7ea287faff1a671f9d59e081be099'),
    ),
)
PYRE = Site(
    (24, 15), (16, 7), 0x484064, 0x534DDC, 30, native_encounter_flags.PYRE,
    '石台旁有一只旧宝箱。{换行}要打开看看吗？',
    (
        (0x484064, 28, '3cd369c5bec4781786048ad26e8ce92f1b88f9150ddeda9999ea28fc03471bfc'),
        (0x534DDC, 20, 'f7e7ce9d0d4c8341384a5a50370be3aca8ed8cccee0fc3190e0f892855cf54ea'),
        (0x4346B4, 24, 'ad08f93e1fe7ee968ea65ca254011aa8541a215b22e964ffa5f4fe32bbe6a354'),
        (0x434370, 836, '8dcbdef69556eec041b61322c7b01215effb9c718dc60a16d8014fbe3434fa2e'),
        (0x534D64, 72, '8b2f4e1a922f445a82666e8f4e4dda43805e05edcad629c877b4b19c8d470dbd'),
        (0x534DAC, 48, 'a5f5b45f4b1284f702b90e9e14bbeb01895514d67bf39369598af29528c97796'),
    ),
)
SITES = (SHIP, PYRE)
SITE_FLAGS = tuple(site.flag for site in SITES)


def _validate_location(rom, site, events):
    group, number = site.map_id
    path = rom.pointer(rom.pointer(MAP_GROUPS + 4 * group) + 4 * number)
    if (path != site.header or rom.source[site.field:site.field + 4] != chest._word(site.events)
            or rom.source.count(chest._word(site.events)) != 1 or rom.data.count(chest._word(events)) != 1):
        raise RomError(f'Gimmighoul chest map event table ownership differs for {site.map_id}')
    for start, size, digest in site.checks:
        source = rom.source[start:start + size]
        current = rom.read(start, size)
        if start == site.header:
            current = current[:4] + chest._word(site.events) + current[8:]
        if hashlib.sha256(source).hexdigest() != digest or current != source:
            raise RomError(f'Gimmighoul chest additional map dependency differs at {start:#x}')


def _payloads(rom, site, received, events, script, reward, text):
    original = rom.source[site.events:site.events + 20]
    coin = current_id(rom, chest.evolution.COIN)
    return (
        (events, chest._events(original, events, script, position=site.position)),
        (script, chest._encounter(script, text, reward, flag=site.flag, level=site.level)),
        (reward, chest._award(reward, received, flag=site.flag, coin=coin)),
        (text, encode_text(site.prompt)),
    )


def _owner(project):
    rom = project.rom
    _, office, _, _, received = chest._owner(project)
    falls, _ = kubfu._owner(rom)
    if (rom.read(office + 1, 2) != struct.pack('<H', chest.CLAIMED)
            or rom.read(falls + kubfu.CLAIM_CHECK_OPERAND, 2) != struct.pack('<H', kubfu.CLAIMED)):
        raise RomError('Earlier unique encounters still use the legacy trainer flags')
    scripts = []
    for site in SITES:
        events = rom.pointer(site.field)
        _validate_location(rom, site, events)
        script = rom.pointer(events + 28)
        reward, text = rom.pointer(script + 48), rom.pointer(script + 12)
        payloads = _payloads(rom, site, received, events, script, reward, text)
        for at, expected in payloads:
            if (at, at + len(expected)) not in rom.allocations or rom.read(at, len(expected)) != expected:
                raise RomError(f'Gimmighoul chest event or script differs for {site.map_id}')
        scripts.extend(payloads[1:3])
    native_encounter_flags.assert_available(rom, SITE_FLAGS, scripts)


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256:
        raise RomError('Gimmighoul chest sites require the verified original maps')
    for site in SITES:
        if rom.source[site.field:site.field + 4] != chest._word(site.events):
            raise RomError(f'Gimmighoul chest original event root differs for {site.map_id}')
        rom.authorize(site.field, site.field + 4, f'Verified Gimmighoul chest events pointer {site.map_id}')


def validate(project):
    try:
        if any(project.rom.pointer(site.field) != site.events for site in SITES):
            _owner(project)
        return []
    except (RomError, ValueError, IndexError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Gimmighoul chest sites: {error}'}]


def install(project):
    rom = project.rom
    received = chest._owner(project)[-1]
    for site in SITES:
        if rom.pointer(site.field) != site.events:
            raise RomError(f'Gimmighoul chest sites require the original event pointer for {site.map_id}')
        _validate_location(rom, site, site.events)
    native_encounter_flags.assert_available(rom, SITE_FLAGS)
    authorize(rom)
    installed = []
    with rom.transaction('Add two Gimmighoul coin chests and give unique encounters dedicated save flags'):
        revised_claims = {'gimmighoul': chest.upgrade_claim_flag(project),
                          'kubfu': kubfu.upgrade_claim_flag(rom)}
        for site in SITES:
            sizes = (chest.EVENTS_SIZE, len(chest._encounter(0, 0, 0)), len(chest._award(0, 0)), len(encode_text(site.prompt)))
            events, script, reward, text = [_allocate_best(rom, size, 0, len(rom.data)) for size in sizes]
            for at, data in _payloads(rom, site, received, events, script, reward, text):
                rom.write(at, data)
            rom.write_pointer(site.field, events)
            installed.append({
                'map': site.map_id, 'position': site.position, 'species': chest.evolution.SPECIES,
                'level': site.level, 'coins': chest.REWARD, 'flag': site.flag, 'events': events,
                'encounter': script, 'reward': reward, 'text': text,
            })
        _owner(project)
    return {'sites': installed, 'revised_claims': revised_claims}
