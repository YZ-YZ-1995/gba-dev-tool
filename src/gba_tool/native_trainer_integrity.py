"""Keep the native trainer battle integrity value in sync with this ROM build."""

from struct import iter_unpack, pack, unpack_from

from .rom import GBA_BASE, MAX_ROM_SIZE, RomError
from .rom_profiles import VERIFIED_SHA256


EXPECTED = 0xFF2180
ORIGINAL = 0x9835E8FC
MODE = 0xFF217C
GUARD_START, GUARD_END = 0xFF1FD0, 0xFF220C
ABILITY_ROOT = 0xFF21CC
LEARNSET_ROOT, TRAINER_ROOT = 0x693A0, 0x619C8

# The fourth column is the verified next80 destination after stock relocation.
# A missing pointer cell identifies a direct ROM span in the native routine.
TABLES = (
    (None, 0x067BBC, 0x02CE, 0x067BBC),
    (0x017D7C, 0xF186E0, 0x8340, 0x1110C00),
    (0x01644C, 0xF2B790, 0x3390, 0xF250FC),
    (0x06E0B0, 0xFCD8F4, 0x4B00, 0xF1ABFC),
    (0x1B2390, 0x1750000, 0x4B00, 0xF1FE7C),
    (0x1B6D10, 0x1E0FE80, 0x0100, 0x1E0FE80),
    (0x13AF04, 0xFD80B8, 0x0100, 0xFD80B8),
    (0x06D140, 0xF387C0, 0xBB80, 0xFC2C80),
    (TRAINER_ROOT, 0x10019F8, 0xE380, 0x10019F8),
    (None, 0x5D97BC, 0x3710, 0x5D97BC),
    (0x0D7490, 0xFC2C7C, 0x8980, 0xF387C0),
    (0x000148, 0x1D3022C, 0x3400, 0x1750000),
    (0x0001CC, 0x1D863B9, 0x3000, 0x1D30230),
    (0x14F0D4, 0x1D03068, 0x1144, 0xFD0F60),
    (ABILITY_ROOT, 0x17A0000, 0x1C20, 0xF2B2F4),
)
LEARNSET_ROOTS = (0x1D89518, 0xFCFAC0)
LEARNSET_COUNT = 1200
# The two reviewed builds end their secondary span at these native sentinels.
LEARNSET_AUX_LAST = {0x1D89518: 0x1E03304, 0xFCFAC0: 0xFD193E}
EXTENDED_ROOT_KEYS = {
    0x017D7C: 'species', 0x01644C: 'species_names', 0x06E0B0: 'tm',
    0x1B2390: 'tutor', 0x06D140: 'evolutions', ABILITY_ROOT: 'species_abilities',
}


def _word(data, at):
    return unpack_from('<I', data, at)[0]


def _root(data, cell, approved):
    offset = _word(data, cell) - GBA_BASE
    if offset not in approved:
        raise RomError(f'Native trainer integrity table root differs at {cell:#x}')
    return offset


def _rom_offset(pointer):
    if not GBA_BASE <= pointer < 0x0A000000:
        raise RomError(f'Native trainer integrity input is outside the ROM at {pointer:#x}')
    return pointer - GBA_BASE


def _check_guard(rom):
    if (rom.sha256 != VERIFIED_SHA256 or len(rom.data) != MAX_ROM_SIZE
            or _word(rom.source, EXPECTED) != ORIGINAL or _word(rom.data, MODE) != 1
            or any(rom.data[start:end] != rom.source[start:end] for start, end in (
                (GUARD_START, EXPECTED), (EXPECTED + 4, ABILITY_ROOT),
                (ABILITY_ROOT + 4, GUARD_END), (0xFF1160, 0xFF1164), (0x08F4, 0x0918),
            ))):
        raise RomError('Native trainer integrity routine or reset guard differs')


def authorize(rom):
    _check_guard(rom)
    if not rom._writable(EXPECTED, EXPECTED + 4):
        rom.authorize(EXPECTED, EXPECTED + 4, 'Native trainer battle integrity value')


class _Accumulator:
    def __init__(self, data):
        self.data = data
        self.value = 0
        self.count = 0

    def word(self, value):
        self.value ^= value ^ self.count
        self.count += 1

    def span(self, start, length):
        # The native loop reads a word before testing the requested length.
        aligned = start & ~3
        shift = (start - aligned) * 8
        stop = aligned + ((max(length, 1) + 3) & ~3)
        if aligned < 0 or stop > len(self.data):
            raise RomError('Native trainer integrity reads beyond a reviewed ROM range')
        for (value,) in iter_unpack('<I', memoryview(self.data)[aligned:stop]):
            # ARM7TDMI rotates an aligned word for an unaligned LDR.
            if shift:
                value = ((value >> shift) | (value << (32 - shift))) & 0xFFFFFFFF
            self.word(value)


def _sentinel(data, start, stop, value, stride):
    for at in range(start, stop + 1, stride):
        # The terminators used here are all-zero or all-one halfwords.
        if unpack_from('<H', data, at & ~1)[0] == value:
            return at - start + stride
    raise RomError(f'Native trainer integrity terminator is missing at {start:#x}')


def checksum(rom):
    _check_guard(rom)
    data = rom.data
    from .native_next103_species import LEARNSET_AUX_BYTES, grown_layout
    grown = grown_layout(rom)
    total = _Accumulator(data)
    for cell, stock, length, active in TABLES:
        if grown is not None and cell in EXTENDED_ROOT_KEYS:
            start = _root(data, cell, (grown[EXTENDED_ROOT_KEYS[cell]],))
        else:
            start = stock if cell is None else _root(data, cell, (stock, active))
        total.span(start, length)

    if grown is None:
        learnsets = _root(data, LEARNSET_ROOT, LEARNSET_ROOTS)
        end = LEARNSET_AUX_LAST[learnsets]
    else:
        learnsets = _root(data, LEARNSET_ROOT, (grown['level_up'],))
        native_count = _word(data, 0x1D00210)
        end = learnsets + 4 * native_count + LEARNSET_AUX_BYTES - 2
    for at in range(learnsets, learnsets + 4 * LEARNSET_COUNT, 4):
        raw = _word(data, at)
        total.word(raw)
        start = _rom_offset(raw)
        length = _sentinel(data, start, min(start + 0x4000, len(data) - 2), 0, 3)
        total.span(start, length)
    length = _sentinel(data, learnsets, end, 0xFFFF, 2)
    if learnsets + length != end + 2:
        raise RomError('Native trainer integrity auxiliary learnset boundary differs')
    total.span(learnsets, length)

    trainers = _root(data, TRAINER_ROOT, (0x10019F8,))
    for row in range(trainers + 0xE358, trainers, -40):
        pointer = _word(data, row + 36)
        if data[row] & 1 and pointer >> 24 in (8, 9):
            count = data[row + 32]
            total.span(_rom_offset(pointer), 16 * count)
    return total.value


def validate(rom):
    """Verify projects with a refreshed literal while replaying old journals verbatim."""
    actual = _word(rom.data, EXPECTED)
    if actual == ORIGINAL:
        return []
    try:
        wanted = checksum(rom)
    except (RomError, ValueError) as error:
        return [{'severity': 'error', 'message': str(error)}]
    if actual != wanted:
        return [{'severity': 'warning', 'message': 'Native trainer battle integrity value is stale'}]
    return []


def refresh(project):
    rom = project.rom
    authorize(rom)
    previous, expected = _word(rom.data, EXPECTED), checksum(rom)
    if previous != expected:
        with rom.transaction('Refresh the native trainer battle integrity value'):
            rom.write(EXPECTED, pack('<I', expected))
    return {'offset': EXPECTED, 'before': previous, 'after': expected, 'bytes': 4,
            'changed': previous != expected}


def refresh_if_installed(project):
    if _word(project.rom.data, EXPECTED) != ORIGINAL:
        return refresh(project)
    return None
