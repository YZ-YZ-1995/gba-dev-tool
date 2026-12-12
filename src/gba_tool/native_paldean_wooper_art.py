"""Show Paldean Wooper in the native battle and summary screens."""

from . import native_saved_form_art as saved
from .rom import RomError


SPECIES = 194
KEY = 'paldean_wooper_rows'
PATH = 'graphics/pokemon/wooper/paldea'
FILES = ('front.png', 'back.png', 'normal.pal', 'shiny.pal')
SOURCE = (
    'ccd2e43d5798621983e8b4dd5bbfeac0f51d4349a184c89068d95db364448fb4',
    '212dd6e098763ace519fb7183345db689855f11b76270de6bfcde17c40fd72bc',
    '87c22093cbb2bedbfa1828c6f021f38a64b5108a928d9a1efb2f28834820458e',
    'e879f7dfa2342b459da97fc6c575c954607135ef10b85285a729beed6f548c88',
)
RAW = (
    'f3ae233a4fd969239cd5e5f35eeef0b96f9c8af2ed75e4751a92a5590c117650',
    'dfa26f018c8e5b069d6953cc0069fc2f45c479b763555c39ec86aa43849b8239',
    'fa40c08bdb762224e4d37cca99c536b81a894d650d89257a665aff061a55a58d',
    'be4ffc616b856b777f64a108cd33a03469418599bd035f824a4da6973dfb6e30',
)
RENDERED = (
    '9754163fa2a586305c79c3ce78803e08f1dd8d1ffc5b121c817ac9409167ca19',
    'da89518a5fee066da542af0f11519d1fc8f570cf31499646b47b96bd13757766',
    *RAW[2:],
)


def assets():
    front, back, normal, shiny = saved.assets(tuple(f'{PATH}/{name}' for name in FILES), SOURCE, RAW)
    # Preserve the upstream Y offsets 16/12 under the native Johto offsets 18/15.
    return saved.move_picture(front, -2), saved.move_picture(back, -3), normal, shiny


def tag(rom):
    from . import native_paldean_wooper

    return native_paldean_wooper.routes(rom).get('tag')


def owner(rom, selector):
    return saved.owner(rom, selector, species=SPECIES, tag_reader=tag, expected=RENDERED)


def install(project):
    geometry = tuple(project.rom.read(project.adapter.species_offset(key) + 4 * SPECIES, 4)
                     for key in ('front_coords', 'back_coords'))
    if geometry != (bytes.fromhex('54120000'), bytes.fromhex('850f0000')):
        raise RomError('Paldean Wooper requires the verified native Wooper art anchors')
    return saved.install(project, species=SPECIES, key=KEY, tag=tag(project.rom), profile=assets(),
                         description='Show Paldean Wooper in battle and summary')
