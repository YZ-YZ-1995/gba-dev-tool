"""Extend native damage, type matchup and move resolution for next90 Tera."""

import struct

from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call


STELLAR, TERA_BLAST = 24, 938
STAB, POWER_MOVE, POWER_FINAL = 0x1D60060, 0x1D5F0BC, 0x1D5F83C
EFFECTIVENESS, HIT, ACTION = 0x1D4B61C, 0x1D60504, 0x1D5D4C8
BEFORE = {
    STAB: bytes.fromhex('2800ebf797f80028'),
    POWER_MOVE: bytes.fromhex('0021074003980597'),
    POWER_FINAL: bytes.fromhex('2000fef743fd0004'),
    EFFECTIVENESS: bytes.fromhex('5822070030206a43'),
    HIT: bytes.fromhex('0c4a136801331360'),
    ACTION: bytes.fromhex('684e694933700701'),
}
MOVE_TABLE = 0x0804E9F0
ATTACKER, CURRENT_MOVE, DAMAGE, FLAGS = 0x0202420B, 0x020241EA, 0x020241F0, 0x0202427C
MULTIPLY, ADAPTABILITY, HAS_TYPE = 0x09D5E2C8, 0x09D497B8, 0x09D4B194
MULTI_HIT_EFFECTS = (0x42, 0x43, 0x62, 0x74, 0xC3, 0xC9)
# Eruption, Water Spout, Dragon Energy, Population Bomb and Hard Press.
FLOOR_EXCLUDED_MOVES = (284, 323, 897, 947, 999)
DIRECTORY = struct.Struct('<4I')
MAGIC = b'TERADMG1'


def _h(*words):
    return 'h', *words


def _literal(register, value):
    return 'ldr', register, value


def _branch(condition, name):
    return 'b', condition, name


def _label(name):
    return 'label', name


def _tail(address, register=3):
    return _literal(register, address | 1), _h(0x4700 | register << 3)


CALL_VENEER = (_label('call'), _h(0x4718))


def _stellar_stab(available):
    # The shared selector keeps battler, attack type, original-type match,
    # and live calculation in r4-r7 respectively.
    return _assemble([
        _h(0x0020, 0x0029, 0x003A), *_call(available),
        _h(0x2E00), _branch(0, 'other_type'), _h(0x2118, 0x2800),
        _branch(0, 'scale'), _h(0x2120), _branch(14, 'scale'),
        _label('other_type'), _h(0x2110, 0x2800), _branch(0, 'scale'),
        _literal(0, 4915), _h(0xBDF0),
        _label('scale'), _h(0x0208, 0xBDF0), *CALL_VENEER,
    ])


def _stab_multiplier(active, original, stellar):
    # Return zero to defer to stock STAB. A 4096 multiplier means neutral.
    return _assemble([
        _h(0xB5F0, 0x0004, 0x000D, 0x0017), *_call(active),
        _h(0x2800), _branch(0, 'return'), _h(0x0006, 0x0020), *_call(original),
        _h(0x0601, 0x0E09, 0x2201, 0x42A9), _branch(0, 'matched'),
        _h(0x0401, 0x0E09, 0x42A9), _branch(0, 'matched'), _h(0x2200),
        _label('matched'), _h(0x2E00 | (STELLAR + 1)), _branch(1, 'regular'),
        _h(0x0016), *_tail(stellar),
        _label('regular'), _h(0x1C68, 0x42B0), _branch(0, 'selected'),
        _h(0x2A00), _branch(0, 'neutral'),
        _h(0x2018), _branch(14, 'scale'),
        _label('selected'), _h(0x0015, 0x0020, 0x215B), *_call(ADAPTABILITY),
        _h(0x2800), _branch(0, 'ordinary'),
        _h(0x2020, 0x2D00), _branch(0, 'scale'), _h(0x2024), _branch(14, 'scale'),
        _label('ordinary'), _h(0x2018, 0x2D00), _branch(0, 'scale'), _h(0x2020),
        _branch(14, 'scale'), _label('neutral'), _h(0x2010),
        _label('scale'), _h(0x0200), _label('return'), _h(0xBDF0), *CALL_VENEER,
    ])


def _stab_hook(multiplier):
    # r4 is the pre-STAB damage, r5 the attacker. Preserve both stock joins.
    return _assemble([
        _h(0x9B03, 0x2BA5), _branch(0, 'finished'),
        _h(0x0028, 0x9A0F), *_call(multiplier), _h(0x2800), _branch(0, 'stock'),
        _h(0x0021), *_call(MULTIPLY), _h(0x0004),
        _label('finished'), *_tail(0x09D6008E),
        _label('stock'), _h(0x0028, 0x9904), *_call(HAS_TYPE),
        _h(0x2800), *_tail(0x09D60068),
        *CALL_VENEER,
    ])


def _power_move():
    # The stock routine repurposes r6 after reading move-specific power
    # modifiers. Its unused stack word keeps the resolved move ID alive.
    return _assemble([
        _h(0x2100, 0x4007, 0x9803, 0x9705, 0x9608, 0x2D00 | STELLAR), _branch(1, 'done'),
        _literal(3, TERA_BLAST), _h(0x429E), _branch(1, 'done'),
        _h(0x2364, 0x9306),
        _label('done'), *_tail(0x09D5F0C4),
    ])


def _floor_eligible(active, available):
    # Input r0 attacker, r1 resolved type, r2 live calculation.
    return _assemble([
        _h(0xB5F0, 0x0004, 0x000D, 0x0016), *_call(active),
        _h(0x2800), _branch(0, 'done'), _h(0x2800 | (STELLAR + 1)), _branch(1, 'regular'),
        _h(0x0020, 0x0029, 0x0032), *_call(available), _branch(14, 'done'),
        _label('regular'), _h(0x3501, 0x42A8), _branch(0, 'matches'), _h(0x2000),
        _branch(14, 'done'), _label('matches'), _h(0x2001),
        _label('done'), _h(0xBDF0), *CALL_VENEER,
    ])


def _power_final(eligible):
    # The floor is on the final modified power. Native temporary r7 is
    # dead here, with the caller's value still saved in the native frame.
    return _assemble([
        _h(0x0020), *_call(MULTIPLY), _h(0x0400, 0x0C07, 0x2F3C), _branch(2, 'done'),
        _h(0x9803, 0x0029, 0x9A0F), *_call(eligible), _h(0x2800), _branch(0, 'done'),
        _h(0x9808, 0x210C, 0x4341), _literal(3, MOVE_TABLE),
        _h(0x681B, 0x185B, 0x7859, 0x2901), _branch(9, 'done'),
        _h(0x2207, 0x5699, 0x2900), _branch(12, 'done'),
        _h(0x7819),
        *sum(([_h(0x2900 | effect), _branch(0, 'done')] for effect in MULTI_HIT_EFFECTS), []),
        *sum(([_literal(3, move), _h(0x4298), _branch(0, 'done')]
              for move in FLOOR_EXCLUDED_MOVES), []),
        _h(0x273C), _label('done'), _h(0x0038), *_tail(0x09D5F846),
        *CALL_VENEER,
    ])


def _effectiveness(active):
    # The inner native type routine receives move type in r2 and the
    # incoming q6 modifier in r1. The outer shell/Wonder Guard paths remain.
    return _assemble([
        _h(0x2A00 | STELLAR), _branch(1, 'native'),
        _h(0x000F, 0x0028), *_call(active), _h(0x2800), _branch(0, 'unchanged'),
        _h(0x007F), _label('unchanged'), _h(0x0038, 0xB009, 0xBDF0),
        _label('native'), _h(0x2258, 0x0007, 0x2030, 0x436A),
        *_tail(0x09D4B624), *CALL_VENEER,
    ])


def _hit(consume, blast_hit=None):
    # This live damage command has already resolved accuracy and damage.
    # Spend only once per type, preserving the boost for this action's other hits.
    return _assemble([
        _literal(3, FLAGS), _h(0x7818, 0x2129, 0x4208), _branch(1, 'count'),
        _literal(3, DAMAGE), _h(0x6818, 0x2800), _branch(13, 'count'),
        _h(0x8820, 0x210C, 0x4348), _literal(3, MOVE_TABLE),
        _h(0x681B, 0x181B, 0x7A98, 0x2802), _branch(0, 'count'),
        _literal(3, ATTACKER), _h(0x7818, 0x0031), *_call(consume),
        *([] if blast_hit is None else [
            _h(0x2E00 | STELLAR), _branch(1, 'count'),
            _h(0x8821), _literal(3, TERA_BLAST), _h(0x4299), _branch(1, 'count'),
            _literal(3, ATTACKER), _h(0x7818, 0x0032), *_call(blast_hit),
        ]),
        _label('count'), _literal(2, 0x02024214), _h(0x6813, 0x3301, 0x6013),
        _h(0xB005, 0xBDF0), *CALL_VENEER,
    ])


def _new_action(clear):
    # r0/r3 are still needed at the native action's move and target setup.
    return _assemble([
        _h(0xB409), *_call(clear), _h(0xBC09),
        _literal(6, 0x020241E8), _literal(1, 0x0202433C), _h(0x7033, 0x0107),
        *_tail(0x09D5D4D0, 2), *CALL_VENEER,
    ])


def _hook(site, address):
    # The action setup still needs r3 on entry.
    prefix = bytes.fromhex('00490847' if site == ACTION else '004b1847')
    return prefix + struct.pack('<I', address | 1)


def _programs(active, available, consume, clear, stellar, stab, floor, blast_hit):
    return {
        STAB: _stab_hook(stab),
        POWER_MOVE: _power_move(),
        POWER_FINAL: _power_final(floor),
        EFFECTIVENESS: _effectiveness(active),
        HIT: _hit(consume, blast_hit),
        ACTION: _new_action(clear) + MAGIC + DIRECTORY.pack(stellar, stab, floor, blast_hit or 0),
    }


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256
            or any(rom.source[site:site + 8] != before for site, before in BEFORE.items())):
        raise RomError('Tera damage requires verified native damage and action sites')
    for site in BEFORE:
        if not rom._writable(site, site + 8):
            rom.authorize(site, site + 8, 'Verified native Tera damage path')


def routes(rom):
    from .native_terastal import routes as state_routes

    signatures = {site: rom.read(site, 8) for site in BEFORE}
    if signatures == BEFORE:
        return {}
    state = state_routes(rom)
    if not state:
        raise RomError('Tera damage state helpers are absent')
    active, original, available, consume, clear = (
        state[name] for name in ('active_type', 'original_types', 'stellar_available',
                                 'stellar_consume', 'stellar_clear_latch')
    )
    offsets = {site: rom.pointer(site + 4) - 1 for site in BEFORE}
    directory = offsets[ACTION] + len(_new_action(clear))
    if rom.read(directory, len(MAGIC)) != MAGIC:
        raise RomError('Tera damage runtime directory differs')
    stellar, stab, floor, blast_hit = DIRECTORY.unpack(rom.read(directory + len(MAGIC), DIRECTORY.size))
    programs = _programs(active, available, consume, clear, stellar, stab, floor, blast_hit or None)
    if any(signatures[site] != _hook(site, GBA_BASE + offsets[site]) for site in BEFORE):
        raise RomError('Tera damage hook differs')
    payloads = [(offsets[site], program) for site, program in programs.items()]
    payloads += [(stellar - GBA_BASE, _stellar_stab(available)),
                 (stab - GBA_BASE, _stab_multiplier(active, original, stellar)),
                 (floor - GBA_BASE, _floor_eligible(active, available))]
    for offset, program in payloads:
        if (offset & 3 or (offset, offset + len(program)) not in rom.allocations
                or rom.read(offset, len(program)) != program):
            raise RomError('Tera damage runtime differs')
    return {'hooks': offsets, 'helpers': [stellar - GBA_BASE, stab - GBA_BASE, floor - GBA_BASE]}


def validate(project):
    try:
        routes(project.rom)
    except (RomError, ValueError, KeyError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Tera damage: {error}'}]
    return []


def install(project, *, active_type, original_types, stellar_available, stellar_consume, stellar_clear_latch,
            blast_hit=None):
    rom = project.rom
    authorize(rom)
    if routes(rom):
        raise RomError('Tera damage is already installed')
    if blast_hit is not None and not any(a <= (blast_hit & ~1) - GBA_BASE < b for a, b in rom.allocations):
        raise RomError('Stellar Tera Blast hit callback requires an installed allocation')

    def put(program):
        at = _allocate_best(rom, len(program), 0, len(rom.data))
        rom.write(at, program)
        return GBA_BASE + at

    with rom.transaction('Apply ordinary Tera and Stellar modifiers to native battle damage'):
        stellar = put(_stellar_stab(stellar_available))
        stab = put(_stab_multiplier(active_type, original_types, stellar))
        floor = put(_floor_eligible(active_type, stellar_available))
        programs = _programs(active_type, stellar_available, stellar_consume, stellar_clear_latch,
                             stellar, stab, floor, blast_hit)
        for site, program in programs.items():
            rom.write(site, _hook(site, put(program)))
        return routes(rom)
