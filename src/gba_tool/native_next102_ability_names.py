"""Clear the unused ability-name placeholders carried forward to next101."""

from struct import iter_unpack, unpack_from

from .ability_addition import DESCRIPTION_REFERENCES, NAME_REFERENCES
from .adapters import encode_text
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256


ABILITY_ROWS = 388
NAME_SIZE = 13
SPECIES_ROWS = 1320
SPECIES_ABILITY_REFERENCES = (0xFF21CC, 0x1D73A38, 0x1D73A50, 0x1F00DCC, 0x1F00ECC)
PLACEHOLDER_IDS = tuple(identifier for identifier in range(257, 332)
                        if identifier not in (260, 269, 274, 285, 293))
PLACEHOLDER_NAME = bytes.fromhex("144511001445110014451100ff")
PLACEHOLDER_DESCRIPTION = 0x00114514


def _table_offset(image, references, size):
    if len(image) < max(references) + 4:
        raise RomError("Incomplete ROM for the next101 ability-name layout")
    offset = unpack_from("<I", image, references[0])[0] - GBA_BASE
    if (not 0 <= offset <= len(image) - size
            or any(unpack_from("<I", image, at)[0] != offset + GBA_BASE for at in references)):
        raise RomError("Next101 ability table references differ")
    return offset


def _read_tables(image):
    names_at = _table_offset(image, NAME_REFERENCES, ABILITY_ROWS * NAME_SIZE)
    descriptions_at = _table_offset(image, DESCRIPTION_REFERENCES, ABILITY_ROWS * 4)
    species_at = _table_offset(image, SPECIES_ABILITY_REFERENCES, SPECIES_ROWS * 6)
    names = image[names_at:names_at + ABILITY_ROWS * NAME_SIZE]
    descriptions = image[descriptions_at:descriptions_at + ABILITY_ROWS * 4]
    species = image[species_at:species_at + SPECIES_ROWS * 6]
    return names_at, names, descriptions, species


def _check_placeholders(names, descriptions, species):
    found = tuple(identifier for identifier, (pointer,) in enumerate(iter_unpack("<I", descriptions))
                  if pointer == PLACEHOLDER_DESCRIPTION
                  and names[identifier * NAME_SIZE:(identifier + 1) * NAME_SIZE] == PLACEHOLDER_NAME)
    if found != PLACEHOLDER_IDS:
        raise RomError("Next101 ability names do not match all 70 reviewed placeholders")
    placeholder_ids = set(PLACEHOLDER_IDS)
    if any(identifier in placeholder_ids for (identifier,) in iter_unpack("<H", species)):
        raise RomError("A reviewed ability placeholder is now referenced by a species")


def _receipt(names_at):
    return {"status": "pass", "cleared_count": len(PLACEHOLDER_IDS),
            "ids": list(PLACEHOLDER_IDS), "names_offset": names_at}


def install(project):
    """Write valid empty names in one transaction using the existing name allocation."""
    rom = project.rom
    if (rom.sha256 != VERIFIED_SHA256 or project.adapter.ability_count != ABILITY_ROWS
            or project.adapter.species_count != SPECIES_ROWS):
        raise RomError("Ability name cleanup requires the verified next101 layout")
    names_at, names, descriptions, species = _read_tables(rom.data)
    _check_placeholders(names, descriptions, species)
    empty_name = encode_text("", NAME_SIZE)
    with rom.transaction("Clear 70 unused ability placeholder names"):
        for identifier in PLACEHOLDER_IDS:
            rom.write(names_at + identifier * NAME_SIZE, empty_name)
    return _receipt(names_at)


def verify(before_rom, after_rom):
    """Check all ability names, descriptions and species ability slots against next101."""
    names_at, before_names, descriptions, species = _read_tables(before_rom)
    after_at, after_names, after_descriptions, after_species = _read_tables(after_rom)
    _check_placeholders(before_names, descriptions, species)
    expected_names = bytearray(before_names)
    empty_name = encode_text("", NAME_SIZE)
    for identifier in PLACEHOLDER_IDS:
        start = identifier * NAME_SIZE
        expected_names[start:start + NAME_SIZE] = empty_name
    if names_at != after_at or after_names != expected_names:
        raise RomError("Ability names changed outside the 70 reviewed placeholders")
    if descriptions != after_descriptions or species != after_species:
        raise RomError("Ability description pointers or species ability slots changed")
    for pointer in {value for (value,) in iter_unpack("<I", descriptions)} - {PLACEHOLDER_DESCRIPTION}:
        start = pointer - GBA_BASE
        if not 0 <= start < len(before_rom):
            raise RomError("Invalid next101 ability description pointer")
        end = before_rom.find(b"\xff", start, start + 4096)
        if end < 0 or before_rom[start:end + 1] != after_rom[start:end + 1]:
            raise RomError("An existing ability description changed")
    return _receipt(names_at)
