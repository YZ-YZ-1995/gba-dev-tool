"""Fit four-digit HP values into the native party and battle display fields."""

from .rom import RomError
from .rom_profiles import VERIFIED_SHA256


# The party uses the same descriptors for drawing and repainting both columns.
PARTY = (
    (0x1B2D4E, '0323', '0423'),
    (0x1B2DEE, '0323', '0423'),
    (0x6156D4, '2625180835251808', '1f25200833251808'),
    (0x6156F4, '660c1808750c1808', '5f0c2008730c1808'),
)

# The single-battle HP row crosses two sprites. Use three left tiles and
# one right tile for current HP and the slash, then three right tiles for max HP.
SINGLES = (
    (0x72C8E, '0323', '0423'),
    (0x72CAC, '24e00000', '032224e0'),
    (0x72CB4, '400b0106', '200b0106'),
    (0x72CC2, '0323', '0423'),
    (0x72CCC, 'c870ff200871', '0871ff204871'),
    (0x72CD8, '0421', '0721'),
    (0x72CEA, '0122', '0322'),
    (0x72CF6, '20310222', '60310122'),
    (0x72D08, 'e0030106', 'a0030106'),
)

# Player doubles can show numbers in the eight-tile bar sprite. Tile zero is
# still blank, four tiles show current HP and the slash, and three show max HP.
DOUBLES = (
    (0x72E82, '0323', '0423'),
    (0x72EA0, '0222', '0322'),
    (0x72ED0, 'c0000106', 'a0000106'),
    (0x72EE4, '0323', '0423'),
    (0x72EEE, 'c870ff200871', '0871ff204871'),
    (0x72EFA, '0421', '0721'),
    (0x72F0A, '0322', '0122'),
    (0x72F16, '0322', '0422'),
    (0x72F24, '60000106', '20000106'),
)

PARTS = tuple((site, bytes.fromhex(old), bytes.fromhex(new))
              for site, old, new in (*PARTY, *SINGLES, *DOUBLES))


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or any(
            len(old) != len(new) or rom.source[site:site+len(old)] != old
            for site, old, new in PARTS):
        raise RomError('Four-digit HP requires the verified native party and healthbox renderers')
    for site, old, _ in PARTS:
        if not rom._writable(site, site+len(old)):
            rom.authorize(site, site+len(old), 'Native HP display and layout')


def validate(project):
    rom = project.rom
    if rom.sha256 != VERIFIED_SHA256:
        return []
    live = tuple(rom.read(site, len(old)) for site, old, _ in PARTS)
    if live not in (tuple(old for _, old, _ in PARTS), tuple(new for _, _, new in PARTS)):
        return [{'severity': 'error', 'message': 'Native HP display and layout differ'}]
    return []


def install(project):
    rom = project.rom
    authorize(rom)
    if any(rom.read(site, len(old)) != old for site, old, _ in PARTS):
        raise RomError('Four-digit HP requires untouched HP display fields')
    with rom.transaction('Render four-digit HP in the party and battle healthboxes'):
        for site, _, new in PARTS:
            rom.write(site, new)
        assert not validate(project)
    return {'digits': 4, 'sites': len(PARTS), 'bytes_written': sum(len(new) for _, _, new in PARTS)}
