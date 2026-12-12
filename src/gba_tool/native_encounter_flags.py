"""Validate persistent system flags reserved for the added encounters."""

from hashlib import sha256
import re
import struct

from .native_champions_mega_pickup import _map_flag_claims
from .rom import RomError


SHIP, PYRE, CAPTAIN, KUBFU = 0x8EA, 0x8EB, 0x8ED, 0x8F4
BLOODMOON = 0x8F7
PARADOX = (0x8E3, 0x8E5, 0x8E8, 0x8EC, 0x8F2, 0x8F3)
FLAGS = (SHIP, PYRE, CAPTAIN, KUBFU, *PARADOX, BLOODMOON)
# This apparent SETFLAG is a Thumb BL to 0x080010B4 in both images.
BLOODMOON_CODE_WORD = 0xD76A0

# The compressed map (24, 93) stores 60 × 19 × 2 as its raw byte count.
MAP_START, MAP_DATA_END, MAP_OLD_END = 0xA4C488, 0xA4C7D4, 0xA4CD70
PACKED_MAP_SHA256 = '00ad9c818b4d62cf6f8b5bead1aa5e37808da17f1f83b57fb131e40c851b59ea'


def _literal_sites(data, word):
    return {match.start() for match in re.finditer(re.escape(word), data)}


def assert_available(rom, flags, scripts=()):
    """Check the exact unused persistent system slots, outside trainer flags."""
    if any(flag not in FLAGS for flag in flags):
        raise RomError('Encounter flag lies outside the reviewed system slots')
    art_slots = None
    for live, data in ((False, rom.source), (True, rom.data)):
        claims = _map_flag_claims(data, flags)
        for flag in flags:
            if claims[flag]:
                raise RomError(f'Encounter flag {flag:#x} has an existing map event')
            aligned = {at for at in _literal_sites(data, struct.pack('<I', flag)) if at % 4 == 0}
            if (live and flag == 0x8E8 and aligned == {MAP_START + 4}
                    and any(start <= MAP_DATA_END < MAP_OLD_END <= end for start, end in rom.recycled_ranges)
                    and sha256(data[MAP_START:MAP_DATA_END]).hexdigest() == PACKED_MAP_SHA256):
                aligned.clear()
            if aligned:
                raise RomError(f'Encounter flag {flag:#x} has an unreviewed aligned native literal')
            for command in (0x29, 0x2A, 0x2B):
                word = struct.pack('<BH', command, flag)
                expected = {start + at for start, payload in scripts for at in _literal_sites(payload, word)} if live else set()
                if flag == BLOODMOON and command == 0x29:
                    at = BLOODMOON_CODE_WORD
                    if data[at:at + 4] != bytes.fromhex('29f708fd'):
                        raise RomError('Bloodmoon flag lookalike Thumb instruction differs')
                    expected.add(at)
                found = _literal_sites(data, word)
                unexpected = found - expected
                if live and unexpected and all(at % 4 == 1 for at in unexpected):
                    from . import native_mega_profile_art

                    if art_slots is None:
                        art_slots = native_mega_profile_art.pointer_slots(rom)
                    # An unaligned match wholly within a typed pointer word is data.
                    found -= {at for at in unexpected if at - 1 in art_slots}
                if found != expected:
                    raise RomError(f'Encounter flag {flag:#x} has an existing script or unreviewed data')
