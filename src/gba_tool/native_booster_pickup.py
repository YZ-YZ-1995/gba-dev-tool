"""A native hidden Booster Energy pickup beside the existing Paradox entrance."""
import hashlib
import re
import struct

from . import native_paradox_abilities as paradox
from . import native_startup_notice
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256


MAP = (34, 19)
POSITION = (10, 7)
HEADER = 0xBC0428
EVENTS_FIELD = HEADER + 4
ORIGINAL_EVENTS = 0x6D14D4
ORIGINAL = bytes.fromhex('00010000cc146d08cc146d08d4146d08d4146d08')
HIDDEN_INDEX, FLAG = 72, 0x23C
RECORD = struct.pack('<HHBBHHH', *POSITION, 3, 7, 0, paradox.ITEM, HIDDEN_INDEX)
SIZE = len(ORIGINAL) + len(RECORD)
NOTICE_GRAPHIC = 0xE24668
NOTICE_FLAG_MATCH = 0xE24DFF

# Original map lookup, entrance, event record, terrain and native item script.
DEPENDENCIES = (
    (HEADER, 0xBC0444, '304ec9c388fe5fbf5d30e7e754f38ad4bcdfa3721e9bfddc4565095cefa986b7'),
    (0x6D14CC, 0x6D14E8, '710c775f0dbd521d89ea5e5662146d439f92f839408c801776b0f501fe953aa9'),
    (0xAE81E8, 0xAE81F0, '8006ebb5b74e119dabb4ff819fb6eb1a7da9e0ab1428a3f2948b73391b71ad83'),
    (0xBC044C, 0xBC07BE, 'c628d86a80f156017bb6e07dce5a76a282b0642cc5329c79f232c3ef2ec7765e'),
    (0x271CD0, 0x271D52, '3e09d10f4ae3cf1928ae1be509e1d2f09ffc0be0c11d0497666a946b792d3ab4'),
    (0x9D6EC, 0x9D7B4, '3539000cfb943828c0adba0da1982eecb138fac71be65620a9f780ac9823097f'),
    (0x1F00CEC, 0x1F00D88, '360282ad63f4cadf6c2896959a0bcfa1b1452e2347ceca444e846411f5e32680'),
    # The three existing byte patterns resembling literal flag commands are
    # rooted in two compressed resources and the original species 192 learnset.
    (0xC085BC, 0xC089BA, '2167859dd2290396d6113ea9eeebd494e0b777fe6c3b32f683c6eaba0678e347'),
    (NOTICE_GRAPHIC, 0xE26522, '484d27bedf613f3da61e9c8ac3f491d6b33a535032c2a746a07681f423247d3d'),
    (0x1D83A52, 0x1D83A8E, '5991fea5515ae7e1ad895256b017a0266cdc81ff0e8562ff0bfb061faa2797ac'),
)
FLAG_BYTE_MATCHES = (0xC087C6, NOTICE_FLAG_MATCH, 0x1D83A87)


def _payload(at):
    background = GBA_BASE + at + len(ORIGINAL)
    return ORIGINAL[:3] + b'\x01' + ORIGINAL[4:16] + struct.pack('<I', background) + RECORD


def _dependencies(rom):
    if (rom.sha256 != VERIFIED_SHA256 or rom.pointer(0xA54720) != 0xB07CC8
            or rom.pointer(0xB07D14) != HEADER):
        raise RomError('Booster pickup requires the verified native map')
    notice_retired = native_startup_notice.is_retired(rom)
    for start, end, expected in DEPENDENCIES:
        if start == NOTICE_GRAPHIC and notice_retired:
            continue
        current = bytearray(rom.read(start, end - start))
        if start == HEADER:
            current[4:8] = struct.pack('<I', GBA_BASE + ORIGINAL_EVENTS)
        if hashlib.sha256(current).hexdigest() != expected:
            raise RomError('Booster pickup native dependency differs at ' + hex(start))


def _flag_owner(rom, owner):
    data = rom.data
    notice_retired = native_startup_notice.is_retired(rom)
    for command, original in zip((0x29, 0x2A, 0x2B), FLAG_BYTE_MATCHES):
        pattern = struct.pack('<BH', command, FLAG)
        expected = -1 if original == NOTICE_FLAG_MATCH and notice_retired else original
        if data.find(pattern) != expected or (expected != -1 and data.find(pattern, expected + 1) != -1):
            raise RomError('Booster pickup flag has another literal script user')
    pattern = b'\x07\x00\x00..' + struct.pack('<H', HIDDEN_INDEX)
    found = []
    for match in re.finditer(pattern, data, re.DOTALL):
        start = match.start() - 5
        if start < 0:
            continue
        x, y, elevation, _, _, item, _ = struct.unpack_from('<HHBBHHH', data, start)
        if x < 1024 and y < 1024 and elevation <= 15 and 0 < item < 1200:
            found.append(start)
    if found != ([] if owner is None else [owner + len(ORIGINAL)]):
        raise RomError('Booster pickup flag has another hidden item owner')


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256
            or rom.source[EVENTS_FIELD:EVENTS_FIELD + 4] != struct.pack('<I', GBA_BASE + ORIGINAL_EVENTS)):
        raise RomError('Booster pickup map event pointer differs')
    if not rom._writable(EVENTS_FIELD, EVENTS_FIELD + 4):
        rom.authorize(EVENTS_FIELD, EVENTS_FIELD + 4, 'Native hidden Booster Energy pickup')


def _owned(rom):
    _dependencies(rom)
    at = rom.pointer(EVENTS_FIELD)
    if ((at, at + SIZE) not in rom.allocations or rom.read(at, SIZE) != _payload(at)
            or not paradox.approved_native_dependency(rom)):
        raise RomError('Booster pickup complete map event or item owner differs')
    _flag_owner(rom, at)
    return at


def validate(project):
    rom = project.rom
    if rom.read(EVENTS_FIELD, 4) == struct.pack('<I', GBA_BASE + ORIGINAL_EVENTS):
        return []
    try:
        _owned(rom)
    except (RomError, ValueError, struct.error, OSError) as error:
        return [{'severity': 'error', 'message': 'Booster pickup: ' + str(error)}]
    return []


def install(project):
    rom = project.rom
    authorize(rom)
    _dependencies(rom)
    if rom.pointer(EVENTS_FIELD) != ORIGINAL_EVENTS or not paradox.approved_native_dependency(rom):
        raise RomError('Booster pickup requires the original map and active item')
    _flag_owner(rom, None)
    with rom.transaction('Add a native one-time Booster Energy pickup'):
        at = rom.allocate(SIZE)
        rom.write(at, _payload(at))
        rom.write_pointer(EVENTS_FIELD, at)
        _owned(rom)
    return {'item': paradox.ITEM, 'map': MAP, 'position': POSITION, 'flag': FLAG,
            'owner': at, 'bytes': SIZE}
