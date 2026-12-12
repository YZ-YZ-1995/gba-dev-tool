"""Verified coordinates for imported, pinned species sprites."""

import hashlib

from .resources import _decode_lz77
from .rom import RomError
from .rom_profiles import VERIFIED_SHA256


# shortcut: only listed sprites have verified coordinates; extend as more artwork is installed.
ROWS = {
    1200: {
        "front_coords": (bytes.fromhex("88080000"), "6fa8dda2911144fba4d195dbf314adb60d87b939150759979c69955f3b96d4fc"),
        "back_coords": (bytes.fromhex("88070000"), "c835d1cefb7ace6309acb3496553671718ab38afda95bbb3bba171c1da55434c"),
    },
    1203: {
        "front_coords": (bytes.fromhex("88080000"), "e4bf9ffd53625ff315caf60f063749c8e36ceca901274e8888ef3cda428696ac"),
        "back_coords": (bytes.fromhex("88040000"), "1f0c00dfecaf31da52339f69e2dd68717fa456f78e6398c875156e089f9ef6a4"),
    },
    1209: {
        "front_coords": (bytes.fromhex("880c0000"), "3f8f0fa1f857b642e6779e0b56c526bf9c3bbecd147d45a3c1fd7e743caa19ab"),
        "back_coords": (bytes.fromhex("880b0000"), "f53e7a2964a5eb500d30db28b30b4ddafd2a13787926a56bcec3636ffbb27612"),
    },
    1254: {
        "front_coords": (bytes.fromhex("880a0000"), "46da60df2eb808178a2a901a6f5af72163fa242ae5e6aea9a005f30f695b3704"),
        "back_coords": (bytes.fromhex("880e0000"), "c7dbae0ffa13269dba2492eedb43e909fbfbc13d74c386dd1b7ea18b336c15e5"),
    },
    1222: {
        "front_coords": (bytes.fromhex("880d0000"), "2facf624c80c9aa61cdf9fb7c44b1cc3b4db07f855dbee0da158f953d9d369d7"),
        "back_coords": (bytes.fromhex("880d0000"), "5ec36d2b1c6c508551bd0ff8275d4e5012bb1ac84b0144aba3a9d7f5d0c1d402"),
    },
    1258: {
        "front_coords": (bytes.fromhex("88070000"), "0e7b2a48400f8c73e3c0e1e5bba0596fbd4efb63f2dc1021cf9ba64be4294e3e"),
        "back_coords": (bytes.fromhex("880f0000"), "d7abbaf04e1c92be35ab3ddcb6aaf6c0e51aa69fdb6b80194e4c1e64e9a5077b"),
    },
}


def matches(rom, layout, kind, species, value):
    """Accept a source coordinate only while its matching sprite is present."""
    row = ROWS.get(species, {}).get(kind)
    if not row or value != row[0] or rom.sha256 != VERIFIED_SHA256:
        return False
    table = "front" if kind == "front_coords" else "back"
    at = rom.pointer(layout[table] + species * 8)
    try:
        decoded, _ = _decode_lz77(rom.read(at, min(0x4000, len(rom.data) - at)), 0x10000)
    except ValueError:
        return False
    return hashlib.sha256(decoded).hexdigest() == row[1]


def install(project, species_ids=(1200, 1203)):
    """Atomically replace selected template coordinate pairs without allocating space."""
    addition, rom = project.species_addition, project.rom
    if rom.sha256 != VERIFIED_SHA256 or addition.new_id_count < 4 or addition.validate():
        raise RomError("Starter coordinate changes require a valid expanded source project")
    if not species_ids or any(s not in ROWS or s >= 1200 + addition.new_id_count for s in species_ids):
        raise RomError("Selected coordinate rows are not present in this project")
    from .species_addition import TABLES
    layout = addition.layout
    writes = []
    for species, rows in ROWS.items():
        if species not in species_ids:
            continue
        for kind, (value, _) in rows.items():
            at = layout[kind] + species * 4
            # Source species 1 is the exact extension template.
            original = rom.source[TABLES[kind][0] + 4:TABLES[kind][0] + 8]
            if rom.read(at, 4) not in (original, value) or not matches(rom, layout, kind, species, value):
                raise RomError("Starter sprite or coordinate evidence differs")
            writes.append((at, value))
    with rom.transaction("Install pinned starter sprite coordinates"):
        for at, value in writes:
            rom.write(at, value)
        if addition.validate():
            raise RomError("Starter coordinates did not pass species validation")
