"""Fingerprint-locked static icons for added UE55 species."""

import struct

from .rom import GBA_BASE, RomError
from .species_addition import SOURCE_SHA256, SOURCE_COUNT
from .table_compaction import _holes


ANIM_SITE, SLICE_SITE, SHEET_LITERAL = 0xD3140, 0xF69E8, 0x15109DC
ORIGINAL = {ANIM_SITE: bytes.fromhex("5943e0684018a188"),
            SLICE_SITE: bytes.fromhex("680280301b18002e"),
            SHEET_LITERAL: bytes.fromhex("f9840008")}
ANIM = (struct.pack("<10H", 0x4359, 0x68E0, 0x0E43, 0x2B05, 0xD000,
                    0x1840, 0x88A1, 0x4B01, 0x4718, 0x46C0)
        + struct.pack("<I", GBA_BASE + ANIM_SITE + 9))
SLICE = (struct.pack("<12H", 0x0E58, 0x2805, 0xD101, 0x2080, 0xE001, 0x0268,
                     0x3080, 0x181B, 0x2E00, 0x4801, 0x4700, 0x46C0)
         + struct.pack("<I", GBA_BASE + SLICE_SITE + 9))
SHEET = bytes.fromhex(
    "f0b581b006000468600e05281fd12020154900f033f8000405141dd4f0882022124b"
    "290000f02bf86f011148391801200602200032000f4b00f021f80e48391820003200"
    "0b4b00f01af8280005e00549300000f013f800e0002001b0f0bc02bc0847c046f984"
    "00089d720008c58600080000010685702e080002010608471847"
)
CODE = ANIM + SLICE + SHEET
MIRROR_BASE = 0x0A000000


def _jump(target):
    return struct.pack("<HHI", 0x4800, 0x4700, GBA_BASE + target + 1)


def _target(encoded):
    first, second, target = struct.unpack("<HHI", encoded)
    if (first, second) != (0x4800, 0x4700) or not target & 1:
        raise RomError("Static icon hook is not a Thumb absolute jump")
    return target - GBA_BASE - 1


def authorize(rom):
    if rom.sha256 != SOURCE_SHA256:
        raise RomError("Static icon hooks require the exact reviewed source ROM")
    for start, expected in ORIGINAL.items():
        end = start + len(expected)
        if rom.source[start:end] != expected:
            raise RomError("Static icon source hook differs from reviewed bytes")
        cursor = start
        for a, b, _ in sorted(rom.regions):
            if b <= cursor or a >= end:
                continue
            if cursor < a:
                rom.authorize(cursor, a, "UE55 static icon hook")
            cursor = max(cursor, b)
        if cursor < end:
            rom.authorize(cursor, end, "UE55 static icon hook")


def helper(rom):
    """Return the complete installed code offset, or None for untouched hooks."""
    if all(rom.read(at, len(value)) == value for at, value in ORIGINAL.items()):
        return None
    at = _target(rom.read(ANIM_SITE, 8))
    slice_matches = _target(rom.read(SLICE_SITE, 8)) == at + len(ANIM)
    if not slice_matches:
        from .compressed_static_icons import static_slice_override
        slice_matches = static_slice_override(rom, at)
    if ((at, at + len(CODE)) not in rom.allocations
            or rom.read(at, len(CODE)) != CODE
            or not slice_matches
            or struct.unpack("<I", rom.read(SHEET_LITERAL, 4))[0] != GBA_BASE + at + len(ANIM) + len(SLICE) + 1):
        raise RomError("Static icon hooks or owned helper differ")
    return at


def icon_offset(rom, species_id, pointer):
    """Resolve only an added species' reviewed static icon mirror pointer."""
    if (species_id < SOURCE_COUNT or not MIRROR_BASE <= pointer < MIRROR_BASE + len(rom.data)
            or helper(rom) is None):
        raise RomError("Unverified static icon pointer")
    at = pointer - MIRROR_BASE
    if at % 4 or (at, at + 512) not in rom.allocations:
        raise RomError("Static icon is not one complete owned 512-byte allocation")
    return at


def _placement(rom):
    pools = [(a, b) for a, b, _ in rom.free_ranges] + rom.recycled_ranges
    holes = _holes(pools, rom.allocations)
    for start, end in holes:
        code_at = (start + 3) & ~3
        if code_at + len(CODE) > end:
            continue
        for a, b in holes:
            icon_at = (a + 3) & ~3
            if icon_at < code_at + len(CODE) and code_at < icon_at + 512:
                icon_at = (code_at + len(CODE) + 3) & ~3
            if icon_at + 512 <= b:
                return code_at, icon_at
    raise RomError("No approved space fits the static icon hooks and frame")


def install(project, species_id, pixels, palette_index, palette=None):
    """Install one 512-byte frame; existing icon resources remain untouched."""
    rom, resources = project.rom, project.resources
    if (rom.sha256 != SOURCE_SHA256 or type(species_id) is not int
            or not SOURCE_COUNT <= species_id < resources._species_count()
            or not isinstance(pixels, bytes) or len(pixels) != 512):
        raise RomError("Static icon requires one 512-byte frame of an added species")
    for old_species in range(SOURCE_COUNT):
        at = resources._pointer_at(old_species, "icon")
        value = struct.unpack("<I", rom.read(at, 4))[0]
        if MIRROR_BASE <= value < MIRROR_BASE + len(rom.data):
            raise RomError("Original species already uses the reserved static icon mirror")
    existing = helper(rom)
    if type(palette_index) is not int or not 0 <= palette_index <= 5:
        raise RomError("Static icon palette index is outside the verified native palette table")
    if palette is None:
        if resources._icon_palette_reference(species_id)["index"] != palette_index:
            raise RomError("Static icon palette must match the species' existing native palette")
    else:
        from .resource_manager import ICON_PALETTE_TABLE
        if (not isinstance(palette, bytes) or len(palette) != 32
                or rom.read(rom.pointer(ICON_PALETTE_TABLE + palette_index * 8), 32) != palette):
            raise RomError("Static icon palette differs from the registered native palette")
    pointer_at = resources._pointer_at(species_id, "icon")
    current = resources._asset(species_id, "icon")
    if current["decoded"] == pixels * 2:
        raise RomError("Static icon would not change the existing artwork")
    if existing is None:
        code_at, icon_at = _placement(rom)
    else:
        pools = [(a, b) for a, b, _ in rom.free_ranges] + rom.recycled_ranges
        icon_at = next((((a + 3) & ~3) for a, b in _holes(pools, rom.allocations)
                        if ((a + 3) & ~3) + 512 <= b), None)
        if icon_at is None:
            raise RomError("No approved space fits the static icon frame")
        code_at = existing
    with rom.transaction("Install added species static icon"):
        if existing is None:
            rom.allocate(len(CODE), at=code_at)
            rom.write(code_at, CODE)
        rom.allocate(512, at=icon_at)
        rom.write(icon_at, pixels)
        if existing is None:
            rom.write(ANIM_SITE, _jump(code_at))
            rom.write(SLICE_SITE, _jump(code_at + len(ANIM)))
            rom.write(SHEET_LITERAL, struct.pack("<I", GBA_BASE + code_at + len(ANIM) + len(SLICE) + 1))
        rom.write(pointer_at, struct.pack("<I", MIRROR_BASE + icon_at))
        if palette is not None:
            from .resource_manager import ICON_PALETTE_IDS
            rom.write(resources._layout_offset("icon_palette", ICON_PALETTE_IDS) + species_id,
                      bytes([palette_index]))
        if helper(rom) != code_at or icon_offset(rom, species_id, MIRROR_BASE + icon_at) != icon_at:
            raise RomError("Static icon post-write verification failed")
    return {"species_id": species_id, "code_offset": code_at, "code_bytes": len(CODE),
            "icon_offset": icon_at, "icon_bytes": 512, "pointer_offset": pointer_at}


def validate(project):
    try:
        helper(project.rom)
    except RomError as error:
        return [{"severity": "error", "message": f"Static icon: {error}"}]
    return []
