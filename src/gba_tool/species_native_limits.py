"""Two reviewed UE55 species limits; this does not expand dex/save storage."""

import struct

from .rom import RomError
from .rom_profiles import VERIFIED_SHA256


SOURCE_COUNT = 1200
MAX_NEW_SPECIES = 120
LIMITS = (0xDE860, 0x1257F18)
EVIDENCE = (
    (0xDE84C, "00b50004010c0348814200d90021081c02bc0847"),
    (0x1257EE8, "10b5002300280dd0084b094c1a68002302e00232a34207d0013311881b041b0c8142f6d1180010bd0023fbe7"),
    (0x1257F14, "48d40608"),
)


class SpeciesNativeLimits:
    def __init__(self, rom):
        if rom.sha256 != VERIFIED_SHA256:
            raise RomError("Species native limits require the verified UE55 source ROM")
        self.rom = rom
        for at, expected in EVIDENCE:
            raw = bytes.fromhex(expected)
            if rom.source[at:at + len(raw)] != raw:
                raise RomError(f"Species native instructions differ at 0x{at:X}")
        for at in LIMITS:
            if rom.source[at:at + 4] != struct.pack("<I", SOURCE_COUNT):
                raise RomError("Species native source limit differs")
            if not rom._writable(at, at + 4):
                rom.authorize(at, at + 4, "UE55 reviewed species native limit")

    def validate(self):
        issues = []
        for at, expected in EVIDENCE:
            if self.rom.read(at, len(bytes.fromhex(expected))) != bytes.fromhex(expected):
                issues.append({"severity": "error", "message": f"Species native instructions changed at 0x{at:X}"})
        values = [struct.unpack("<I", self.rom.read(at, 4))[0] for at in LIMITS]
        supported = SOURCE_COUNT <= values[0] < SOURCE_COUNT + MAX_NEW_SPECIES
        if not supported and values[0] >= SOURCE_COUNT + MAX_NEW_SPECIES:
            from .native_next103_species import grown_layout
            try:
                supported = grown_layout(self.rom) is not None
            except RomError:
                supported = False
        if values[0] != values[1] or not supported:
            issues.append({"severity": "error", "message": "Species sanitizer and national reverse-lookup limits are inconsistent"})
        return issues

    def apply(self, new_count):
        if type(new_count) is not int or not 1 <= new_count <= MAX_NEW_SPECIES:
            raise RomError(f"Species native limits require 1..{MAX_NEW_SPECIES} added IDs")
        issues = self.validate()
        if issues:
            raise RomError(issues[0]["message"])
        maximum = max(SOURCE_COUNT, SOURCE_COUNT + new_count - 1)
        current = struct.unpack("<I", self.rom.read(LIMITS[0], 4))[0]
        if maximum < current:
            raise RomError("Species native limits cannot shrink; undo the expansion instead")
        with self.rom.transaction("Expand reviewed species native limits"):
            for at in LIMITS:
                self.rom.write(at, struct.pack("<I", maximum))
        return {"new_count": new_count, "maximum_species": maximum, "changed": maximum != current}
