"""Recover two byte-identical back images after a complete source reference audit."""

import hashlib
import struct

from .learnset_recovery import _words_into
from .resources import _decode_lz77
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .static_icons import MIRROR_BASE, SOURCE_COUNT, icon_offset


DONOR, SIZE = 0xBE10BC, 811
ENCODED_SHA = "c398850722c3885c3a49098a948a81aa9a8ac51c535ad49020c3e066857664e1"
DECODED_SHA = "cbcddc6b6496d6976337a47fbadd6ca2dc3b7a8a55ed6e727dd394f592bc20b8"
VICTIMS = ((1054, 0xBE22AC, 0xF25090), (1043, 0xBE6A6C, 0xF25038))
# These complete four-byte words are encoded pixels, not pointer fields. Both
# complete independently referenced LZ streams are checked before accepting them.
COINCIDENCES = (
    (0x11AC49F, 0xBE240E, 18, 0x11ABDB8, 0x11AC607,
     "983a1c2d9d0320a937aefd77d3d97711ce3f83c192562d275afdfc4efdef8ffa",
     "5cd59317ae84c111e6241fed809c756e63382b36f0470f6f132f08daa6c79a7c"),
    (0x11C5CFD, 0xBE6B21, 62, 0x11C583C, 0x11C5F23,
     "7fd3e01a2dc973995a8adc04ae56dac0d03063e8bb3b600e9f138e4b7a467919",
     "41f52793a21eb6c77b948c68dfd8a96b2d7b6f15b33f435672e3f19d2991ea95"),
)
_SOURCE_PLAN = None


def _sha(data):
    return hashlib.sha256(data).hexdigest()


class ExtraDuplicateRecovery:
    def __init__(self, rom, adapter, resources, authorize):
        if rom.sha256 != VERIFIED_SHA256 or resources.rom is not rom:
            raise RomError("Extra duplicate recovery requires the exact verified source")
        self.rom, self.adapter, self.resources = rom, adapter, resources
        self._authorize = authorize

    def prepare(self):
        """Return reviewed owners and references without granting permissions."""
        global _SOURCE_PLAN
        if _SOURCE_PLAN is not None:
            return _SOURCE_PLAN
        source, resources = self.rom.source, self.resources
        donor = resources._asset(1045, "back_sprite", source=True)
        if (donor["offset"] != DONOR or donor["size"] != SIZE
                or _sha(donor["data"]) != ENCODED_SHA
                or _sha(donor["decoded"]) != DECODED_SHA):
            raise RomError("Reviewed extra duplicate donor differs")
        spans = resources._source_intervals()
        owners, references = [], {}
        for species, start, cell in VICTIMS:
            asset = resources._asset(species, "back_sprite", source=True)
            end = start + SIZE
            if (asset["offset"] != start or asset["pointer_offset"] != cell
                    or asset["size"] != SIZE or asset["data"] != donor["data"]
                    or asset["decoded"] != donor["decoded"]):
                raise RomError("Reviewed extra duplicate victim differs")
            if ((start, end) not in spans or any(a < end and start < b and (a, b) != (start, end)
                                                for a, b in spans)):
                raise RomError("Extra duplicate image has overlapping source ownership")
            owners.append((start, end))
            references[cell] = start
        for site, target, species, start, end, encoded_sha, decoded_sha in COINCIDENCES:
            asset = resources._asset(species, "front_sprite", source=True)
            decoded, consumed = _decode_lz77(source[start:end], 0x10000, allow_overrun=True)
            if (asset["offset"] != start or asset["size"] != end - start
                    or not start <= site < site + 4 <= end or consumed != end - start
                    or len(decoded) != 4096 or _sha(source[start:end]) != encoded_sha
                    or _sha(decoded) != decoded_sha
                    or struct.unpack_from("<I", source, site)[0] != GBA_BASE + target):
                raise RomError("Extra duplicate compressed-byte evidence differs")
            references[site] = target
        if dict(_words_into(source, owners)) != references:
            raise RomError("Extra duplicate source has unreviewed base or interior references")
        _SOURCE_PLAN = {"owners": owners, "source_references": references,
                        "donor": DONOR, "bytes": len(owners) * SIZE}
        return _SOURCE_PLAN

    def _retired(self):
        return [any(a <= start and start + SIZE <= b for a, b in self.rom.recycled_ranges)
                for _, start, _ in VICTIMS]

    @property
    def active(self):
        return all(self._retired())

    def apply(self):
        """Repoint complete unchanged images, then retire their exact bytes."""
        if any(self._retired()):
            if self.active and not self.validate():
                return self.prepare()
            raise RomError("Extra duplicate recovery has a partial or invalid retired state")
        plan, rom = self.prepare(), self.rom
        references = {}
        for species, start, _ in VICTIMS:
            cell = self.resources._pointer_at(species, "back_sprite")
            if rom.pointer(cell) != start:
                raise RomError("Extra duplicate image pointer was edited")
            if rom.read(start, SIZE) != rom.source[start:start + SIZE]:
                raise RomError("Extra duplicate image was edited")
            references[cell] = start
        if rom.read(DONOR, SIZE) != rom.source[DONOR:DONOR + SIZE]:
            raise RomError("Extra duplicate donor was edited")
        for site, target, _, start, end, _, _ in COINCIDENCES:
            if rom.read(start, end - start) != rom.source[start:end]:
                raise RomError("Extra duplicate byte-origin image was edited")
            references[site] = target
        for site, target in _words_into(rom.data, plan["owners"]):
            if references.get(site) == target:
                continue
            dead = any(a <= site and site + 4 <= b for a, b in rom.recycled_ranges) and not any(
                a < site + 4 and site < b for a, b in rom.allocations)
            if not dead:
                raise RomError(f"Extra duplicate recovery has an unreviewed live reference at {site:X}")
        with rom.transaction("Recover two reviewed duplicate back images"):
            for start, end in plan["owners"]:
                self._authorize(start, end)
            for species, start, _ in VICTIMS:
                rom.write_pointer(self.resources._pointer_at(species, "back_sprite"), DONOR)
                rom.recycle(start, start + SIZE)
            errors = self.validate()
            if errors:
                raise RomError(errors[0]["message"])
        return plan

    def validate(self):
        retired = self._retired()
        if not any(retired):
            return []
        if not all(retired):
            return [{"severity": "error", "message": "Only part of extra duplicate recovery is active"}]
        victims = self.prepare()["owners"]
        for kind in ("front_sprite", "back_sprite", "normal_palette", "shiny_palette", "icon"):
            for species in range(self.adapter.species_count):
                cell = self.resources._pointer_at(species, kind)
                if kind == "icon" and species >= SOURCE_COUNT:
                    pointer = struct.unpack("<I", self.rom.read(cell, 4))[0]
                    if MIRROR_BASE <= pointer < MIRROR_BASE + 0x02000000:
                        target = icon_offset(self.rom, species, pointer)
                    else:
                        target = self.rom.pointer(cell)
                else:
                    target = self.rom.pointer(cell)
                if any(start <= target < end for start, end in victims):
                    return [{"severity": "error", "message": "Live image references a retired extra duplicate"}]
        return []
