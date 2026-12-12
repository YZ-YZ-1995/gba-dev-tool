"""Use Mega Baxcalibur's pictures for the active native Mega party slot."""

from hashlib import sha256
import struct

from . import native_mega_feraligatr as mega, native_ogerpon_mask_art as art
from . import native_ogerpon_mask_summary as summary, native_saved_form_art as saved
from .native_mega_battle_art import selector_code
from .rom import GBA_BASE, RomError


SPECIES, STONE = 1292, 1185
PATH = 'graphics/pokemon/baxcalibur/mega'
FILES = ('front.png', 'back.png', 'normal.pal', 'shiny.pal')
SOURCE = (
    '3cd224bbb6f227a323f4a5ec334f59abdba408e6be5c9121dd2b3ff8eea7ec86',
    '9cc852c154eb659a414ffe7ba17ce506b831779a271f088aa83ce122e31e4734',
    '6c48f8aaabdaa41342072ecd5a77b42212af1916dc7f1357871a64bc4102417b',
    'f9adc0df8f8c660d178b9fe33f54eb5713397c1845a72a7a9672752741204291',
)
RAW = (
    '76cdd1dc5f8673d94f7bc3ea7332439735ceba023d789e1644726c4a3138555d',
    'b9cec7e5c6c92671a5aebad530fe31aa03fa46cb5e5334cdf51f9e6935ff9df3',
    '035c13a24f9a4e2c1c456c3914f0f4e6606f28d87e6574a9ddc8b8de854791c2',
    'c394c50bac4c61708907888d30a2c151860ba26109fb81c8bccf771784cad06d',
)
MAGIC = b'MEGAPIC1'
DIRECTORY = struct.Struct('<8s3I')


def assets():
    return saved.assets(tuple(f'{PATH}/{filename}' for filename in FILES), SOURCE, RAW)


def _party(rom):
    addresses = mega._owner(rom)
    if 'baxcalibur_text' not in addresses:
        raise RomError('Mega Baxcalibur art requires the installed native Mega profile')
    return addresses['party']


def _program(fallback, rows, party):
    return selector_code(SPECIES, fallback, rows, party) + DIRECTORY.pack(MAGIC, fallback, rows, party)


def owner(rom, selector):
    allocations = dict(rom.allocations)
    start = selector - GBA_BASE
    end = allocations.get(start)
    if start & 3 or end is None or end - start <= DIRECTORY.size:
        return None
    marker, fallback, rows, party = DIRECTORY.unpack(rom.read(end - DIRECTORY.size, DIRECTORY.size))
    if marker != MAGIC:
        return None
    if _party(rom) != party or rom.read(start, end - start) != _program(fallback, rows, party):
        raise RomError('Mega Baxcalibur battle art requires its exact party resolver')
    decoded = art._paired_art(rom, allocations, rows)
    if tuple(sha256(raw).hexdigest() for raw in decoded) != RAW:
        raise RomError('Mega Baxcalibur installed battle art differs')
    return fallback, rows


def install(project):
    rom = project.rom
    owned = art._owner(rom)
    key = 'mega_baxcalibur_rows'
    if key in owned:
        raise RomError('Mega Baxcalibur battle pictures are already installed')
    summary._owner(rom)
    previous = summary._programs(rom)
    fallback = art.selector(rom, owned)
    party = _party(rom)
    profile = assets()
    with rom.transaction('Show Mega Baxcalibur through the native battle renderer'):
        placed = art.place_paired_art(project, (profile,), len(_program(fallback, GBA_BASE, party)), use_fragments=True,
                                      reuse_streams=saved._resident(project, owned, SPECIES, profile))
        rows, selector = placed['rows'], placed['selector']
        rom.write(selector - GBA_BASE, _program(fallback, rows, party))
        rom.write(owned[art.SEED] - GBA_BASE, art._seed(selector))
        if art._owner(rom).get(key) != rows:
            raise RomError('Mega Baxcalibur pictures did not reach the native renderer')
        summary.upgrade_forms(project, previous=previous)
    return placed
