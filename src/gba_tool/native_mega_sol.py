"""Give Mega Sol's user local sunlight in the existing move calculations."""

import hashlib
from pathlib import Path
import struct

from . import guard_dog, native_reuse_abilities
from .adapters import decode_text, encode_text
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call


ABILITY = 383
ABILITY_NAME = '超级日光'
DESCRIPTION = '蓄力、气象球、火水招式、光合回复和生长按局部晴天结算。'
ATTACKER = 0x0202420B
SOLAR_SCRIPT = 0x1D0517E
SOLAR_SUN, SOLAR_CHARGE = 0x09D0519A, 0x09D05190
IS_ABILITY, WEATHER_EFFECT, HOLD_EFFECT = 0x09D497B9, 0x09D45B55, 0x09D686A5
SOURCE = Path(__file__).resolve().parents[2] / 'references/ue56-upstream/src'
RULES = {
    'battle_util.c': '7aa77ee929a02edebd76f388213d4d70d9d3aa7a1e65eebe1a2409d7300a4273',
    'battle_move_resolution.c': 'cc0a6af0c37621759fa633ab131e82c608ed032b52b1b5be25daa63dda1eb9de',
    'battle_script_commands.c': '9579fa769ca54d9851f819d7c45d665179ac2cb6fc6a93ad58fa69a7cf583bc7',
    'battle_main.c': '2d00729bf89dbcd215b611e5793818677c42b4f935fd8737b93e74e88f0c34c6',
    'battle_stat_change.c': '804e10f2c004a3cc51c8580282369cb5198261f260544bb6dffd323a21121efb',
}
HOOKS = {
    'damage': (0x1D5FFB8, bytes.fromhex('e5f7ccfd002825d0')),
    'solar_power': (0x1D5F6B2, bytes.fromhex('e6f74ffa00282dd08622')),
    'healing': (0x1D67A1C, bytes.fromhex('587afff771ff0028')),
    'weather_ball': (0x1D5B636, bytes.fromhex('eaf78dfa002800d1b6e0')),
    'growth': (0x1D67894, bytes.fromhex('def75ef90028f9d0')),
    'solar_script': (SOLAR_SCRIPT, bytes.fromhex('430d9051d0092a04cc43020260089a51d009')),
}
DEPENDENCIES = (
    (0x1D45B54, 0x1D45B78),  # Native field-weather suppression
    (0x1D551B0, 0x1D551D0), (0x1D551DE, 0x1D551E4),
    (0x1D551EC, 0x1D5521C), # Native 16-bit jumpifability command, query mode 0
    (0x1D77198, 0x1D7719C), # Jumpifability opcode
    (0x1D05168, SOLAR_SCRIPT), (0x1D05190, 0x1D051A4),
    (0x1D5FF0C, 0x1D5FF28), (0x1D5FFC0, 0x1D5FFE4),
    (0x1D5FFEC, 0x1D6000C), # Existing damage sun-multiplier continuations
    (0x1D5F6BC, 0x1D5F6DA), # Existing Solar bad-weather penalty
    (0x1D67904, 0x1D6798C), (0x1D67A24, 0x1D67A68),
    (0x1D5B640, 0x1D5B67C), (0x1D5B79C, 0x1D5B7B0),
    (0x1D5EA7E, 0x1D5EA90), # Weather Ball's native power multiplier
    (0x1D67884, 0x1D67894), (0x1D6789C, 0x1D678C8), # Growth's native +2
)
PARTS = (*HOOKS, 'description')
MAGIC = b'MEGASOL1'
DIRECTORY = struct.Struct(f'<{len(PARTS)}I')


def h(*words):
    return 'h', *words


def b(condition, name):
    return 'b', condition, name


def literal(register, value):
    return 'ldr', register, value


def label(name):
    return 'label', name


def tail(address):
    return literal(3, address), h(0x4718)


def call_return():
    return label('call'), h(0x4718)


def has_mega_sol():
    return [literal(1, ABILITY), *_call(IS_ABILITY), h(0x2800)]


def damage_code():
    # The damage calculator's r5 and r6 are its actual attacker and defender.
    # For Mega Sol, only Hydro Steam outranks the defender's Utility Umbrella.
    return _assemble([
        h(0x0028), *has_mega_sol(), b(0, 'ordinary'),
        h(0x9B03), literal(0, 963), h(0x4283), b(0, 'hydro'),
        h(0x0030, 0x2101), *_call(HOLD_EFFECT), h(0x28A4), b(0, 'neutral'),
        *tail(0x09D5FFED), label('hydro'), *tail(0x09D5FFF3),
        label('ordinary'), *_call(WEATHER_EFFECT), h(0x2800), b(0, 'neutral'),
        *tail(0x09D5FFC1), label('neutral'), *tail(0x09D6000D), *call_return(),
    ])


def solar_power_code():
    # This branch is already exclusive to Solar Beam and Solar Blade. The
    # attacker index is the native damage modifier frame's local at +0x0C.
    return _assemble([
        h(0x9803), *has_mega_sol(), b(1, 'normal_power'),
        *_call(WEATHER_EFFECT), h(0x2800), b(0, 'normal_power'),
        h(0x2286), *tail(0x09D5F6BD),
        label('normal_power'), *tail(0x09D5F717), *call_return(),
    ])


def healing_code():
    # r4 owns the resolved heal recipient; r5 points to the current move.
    # The four moves here heal their users. Shore Up retains its initial half.
    return _assemble([
        h(0xB408, 0x8828, 0x38EA, 0x2802), b(9, 'solar'),
        h(0x8828), literal(1, 622), h(0x4288), b(1, 'ordinary'),
        h(0x0020), *has_mega_sol(), b(0, 'ordinary'), h(0xBC08), *tail(0x09D67A67),
        label('solar'), h(0x0020), *has_mega_sol(), b(0, 'ordinary'),
        h(0xBC08), *tail(0x09D67A27),
        label('ordinary'), h(0xBC08, 0x7A58), *_call(0x09D67905), h(0x2800),
        *tail(0x09D67A25), *call_return(),
    ])


def weather_ball_code():
    # r5 is the attacker even during AI calculations. The native Fire branch
    # also sets the 2x power byte when called for actual move execution.
    return _assemble([
        h(0x0028), *has_mega_sol(), b(0, 'ordinary'), h(0x240A), *tail(0x09D5B79F),
        label('ordinary'), *_call(WEATHER_EFFECT), h(0x2800), b(0, 'plain'),
        *tail(0x09D5B641), label('plain'), *tail(0x09D5B7AF), *call_return(),
    ])


def growth_code():
    # The caller has already selected Growth. Let the original stat command
    # handle animation, stage limits, Contrary and Simple.
    return _assemble([
        literal(0, ATTACKER), h(0x7800), *has_mega_sol(), b(1, 'boost'),
        *_call(WEATHER_EFFECT), h(0x2800), b(0, 'ordinary'), *tail(0x09D6789D),
        label('boost'), *tail(0x09D678B7), label('ordinary'), *tail(0x09D67891), *call_return(),
    ])


def solar_script():
    # 0x1E queries the effective 16-bit ability of script battler 1 (user).
    # Fall through to the exact native sun condition and original charge path.
    jump_if_ability = struct.pack('<BBHBI', 0x1E, 1, ABILITY, 0, SOLAR_SUN)
    return jump_if_ability + HOOKS['solar_script'][1] + struct.pack('<BI', 0x28, SOLAR_CHARGE)


def programs(addresses):
    blobs = {'damage': damage_code(), 'solar_power': solar_power_code(), 'healing': healing_code(),
             'weather_ball': weather_ball_code(), 'growth': growth_code(), 'solar_script': solar_script(),
             'description': encode_text(DESCRIPTION)}
    blobs['damage'] += MAGIC + DIRECTORY.pack(*(addresses[key] for key in PARTS))
    return blobs


def hook(key, address):
    site, before = HOOKS[key]
    if key == 'solar_script':
        return struct.pack('<BI', 0x28, address) + before[5:]
    if key == 'healing':
        # The first overwritten instruction still needs the native row in r3.
        prefix = bytes.fromhex('004a1047')
    else:
        prefix = bytes.fromhex('014b1847c046' if site & 2 else '004b1847')
    return prefix + struct.pack('<I', address + 1)


def description_cell(rom):
    return rom.pointer(0x1C4) + ABILITY * 4


def _uninstalled(rom):
    return all(rom.read(site, len(before)) == before for site, before in HOOKS.values())


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256:
        raise RomError('Mega Sol requires the verified base ROM')
    for site, before in HOOKS.values():
        if rom.source[site:site + len(before)] != before:
            raise RomError('Mega Sol source hook differs')
        if not rom._writable(site, site + len(before)):
            rom.authorize(site, site + len(before), 'Mega Sol local sunlight for move rules')


def _dependencies(rom):
    if rom.sha256 != VERIFIED_SHA256:
        raise RomError('Mega Sol requires the verified base ROM')
    for name, digest in RULES.items():
        if hashlib.sha256((SOURCE / name).read_bytes()).hexdigest() != digest:
            raise RomError(f'Mega Sol pinned rule differs in {name}')
    for start, end in DEPENDENCIES:
        if rom.read(start, end - start) != rom.source[start:end]:
            raise RomError(f'Mega Sol native dependency differs at {start:#x}')
    guard_site = guard_dog.HOOKS[1]
    if rom.read(guard_site, 8) != guard_dog.BEFORE[1]:
        for index, site in enumerate(guard_dog.HOOKS):
            at = rom.pointer(site + 4) - 1
            runtime = guard_dog.entry(index)
            if (rom.read(site, 8) != guard_dog.hook(at)
                    or (at, at + len(runtime)) not in rom.allocations or rom.read(at, len(runtime)) != runtime):
                raise RomError('Mega Sol requires the complete native jumpifability owner')
    reuse = native_reuse_abilities
    ability_hook = reuse.HOOKS[0]
    if rom.read(ability_hook, len(reuse.BEFORE[0])) != reuse.BEFORE[0]:
        runtime, offsets = reuse._parts()
        owner = rom.pointer(ability_hook + 4) - 1
        if ((owner, owner + len(runtime)) not in rom.allocations
                or rom.read(owner, len(runtime)) != runtime
                or any(rom.read(site, 8) != reuse.hook(owner + offset)
                       for site, offset in zip(reuse.HOOKS, offsets))
                or rom.read(reuse.RECORD, 2) != reuse.RECORD_AFTER):
            raise RomError('Mega Sol requires the complete native effective ability owner')
    if decode_text(rom.read(rom.pointer(0x1C0) + ABILITY * 13, 13)).strip() != ABILITY_NAME:
        raise RomError('Mega Sol ability slot differs')


def _owner(rom):
    from .ability_summary_text import matches_text
    _dependencies(rom)
    at = rom.pointer(HOOKS['damage'][0] + 4) - 1
    directory = at + len(damage_code())
    if rom.read(directory, len(MAGIC)) != MAGIC:
        raise RomError('Mega Sol runtime directory differs')
    addresses = dict(zip(PARTS, DIRECTORY.unpack(rom.read(directory + len(MAGIC), DIRECTORY.size))))
    if addresses['damage'] != GBA_BASE + at or len(set(addresses.values())) != len(PARTS):
        raise RomError('Mega Sol runtime addresses differ')
    for key, blob in programs(addresses).items():
        start = addresses[key] - GBA_BASE
        if (start % 4 or (start, start + len(blob)) not in rom.allocations
                or (not matches_text(rom, start, blob) if key == 'description'
                    else rom.read(start, len(blob)) != blob)):
            raise RomError(f'Mega Sol owned {key} differs')
    if (any(rom.read(site, len(before)) != hook(key, addresses[key])
            for key, (site, before) in HOOKS.items())
            or rom.pointer(description_cell(rom)) + GBA_BASE != addresses['description']):
        raise RomError('Mega Sol move rule or description entry differs')
    return addresses


def approved_references(rom):
    try:
        addresses = _owner(rom)
        refs = {site + (6 if site & 2 else 4): addresses[key] + 1
                for key, (site, _) in HOOKS.items() if key != 'solar_script'}
        refs[SOLAR_SCRIPT + 1] = addresses['solar_script']
        refs[description_cell(rom)] = addresses['description']
        directory = addresses['damage'] - GBA_BASE + len(damage_code()) + len(MAGIC)
        refs.update({directory + 4 * index: addresses[key] for index, key in enumerate(PARTS)})
        return refs
    except (RomError, ValueError, struct.error):
        return {}


def validate(project):
    try:
        if not _uninstalled(project.rom):
            _owner(project.rom)
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Mega Sol: {error}'}]


def install(project):
    rom = project.rom
    authorize(rom)
    _dependencies(rom)
    desc = description_cell(rom)
    original_text = encode_text('效果待实现')
    if not _uninstalled(rom) or rom.read(rom.pointer(desc), len(original_text)) != original_text:
        raise RomError('Mega Sol needs the original move rules and pending ability description')
    sizes = {key: len(blob) for key, blob in programs(dict.fromkeys(PARTS, 0)).items()}
    with rom.transaction('Calculate Mega Sol move effects with local sunlight'):
        addresses = {key: GBA_BASE + _allocate_best(rom, sizes[key], 0, len(rom.data))
                     for key in sorted(PARTS, key=sizes.get, reverse=True)}
        for key, blob in programs(addresses).items():
            rom.write(addresses[key] - GBA_BASE, blob)
        for key, (site, _) in HOOKS.items():
            rom.write(site, hook(key, addresses[key]))
        rom.write_pointer(desc, addresses['description'] - GBA_BASE)
        _owner(rom)
    return {'ability': ABILITY, 'addresses': addresses, 'runtime_bytes': sum(sizes.values())}
