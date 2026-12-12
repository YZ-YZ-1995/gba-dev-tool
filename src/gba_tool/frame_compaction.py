"""Fold UE55's constant frame-pointer table without changing native results."""

import struct

from .rom import GBA_BASE, RomError


SOURCE_SHA256 = "54fcca2edaeb359867d7bd3fc5bd88687e84ea069488be1b0a011bb3eefae6cc"
SOURCE_TABLE = 0xF52440
FRAME_POINTER = 0x08308CBC
FREED_SPAN = (SOURCE_TABLE + 4, SOURCE_TABLE + 1200 * 4)
REFERENCES = (0x5E7BC, 0x6A110, 0x6A128, 0xA9AD4, 0x18D4F0)
PATCHES = {
    0x5E6DC: (bytes.fromhex("8918"), bytes.fromhex("091c")),
    0x6A10A: (bytes.fromhex("0868"), bytes.fromhex("0068")),
    0x6A11E: (bytes.fromhex("0868"), bytes.fromhex("0068")),
    0xA9A6A: (bytes.fromhex("8018"), bytes.fromhex("001c")),
    0x18D4D4: (bytes.fromhex("6044"), bytes.fromhex("0046")),
}
# Complete indexed reads, including the literal-load and destination-store sites.
EVIDENCE = {
    0x5E6D6: "394943469a00891809680160",
    0x6A0F8: "fa20400085420bd90348044be918890009180868906008e0",
    0x6A118: "0348a900091808689860",
    0xA9A66: "1b481b4a801800680860",
    0x18D4D2: "074860440068a060",
    0xA9AD8: "04060000",
    0x6A114: "0cfeffff",
}


class FrameCompaction:
    """Apply only reviewed native reads; the caller owns reclaimed-space bookkeeping."""

    def __init__(self, rom):
        if rom.sha256 != SOURCE_SHA256 or len(rom.source) != 0x2000000:
            raise RomError("Frame compaction requires the exact verified UE55 source")
        expected = struct.pack("<I", FRAME_POINTER) * 1200
        if rom.source[SOURCE_TABLE:FREED_SPAN[1]] != expected:
            raise RomError("Frame table is not the verified constant source table")
        for at, raw in EVIDENCE.items():
            value = bytes.fromhex(raw)
            if rom.source[at:at + len(value)] != value:
                raise RomError(f"Frame native evidence differs at 0x{at:X}")
        for at in REFERENCES:
            if struct.unpack_from("<I", rom.source, at)[0] != GBA_BASE + SOURCE_TABLE:
                raise RomError("Frame table source references differ")
        self.rom = rom
        for at in PATCHES:
            rom.authorize(at, at + 2, "UE55 constant frame lookup")

    @property
    def active(self):
        return any(self.rom.read(at, 2) != before for at, (before, _) in PATCHES.items())

    def validate(self):
        try:
            active = self.active
            for at, (before, after) in PATCHES.items():
                if self.rom.read(at, 2) != (after if active else before):
                    raise RomError(f"Frame lookup patches are inconsistent at 0x{at:X}")
            bases = [self.rom.pointer(at) for at in REFERENCES]
            if len(set(bases)) != 1:
                raise RomError("Frame lookup table references disagree")
            if self.rom.read(bases[0], 4) != struct.pack("<I", FRAME_POINTER):
                raise RomError("Frame lookup lost its verified constant entry")
            return []
        except (RomError, struct.error) as exc:
            return [{"severity": "error", "message": f"Frame compaction: {exc}"}]

    def apply(self):
        errors = self.validate()
        if errors:
            raise RomError(errors[0]["message"])
        if not self.active:
            with self.rom.transaction("Fold constant sprite frame pointers"):
                for at, (_, after) in PATCHES.items():
                    self.rom.write(at, after)
                errors = self.validate()
                if errors:
                    raise RomError(errors[0]["message"])
        return FREED_SPAN
