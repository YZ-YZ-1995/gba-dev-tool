"""Show Ogerpon's held mask in the existing party and PC icon renderers."""

import struct

from . import native_gimmighoul_menu_icons as roaming
from . import native_maushold_menu_icons as overlay
from . import native_ogerpon_masks as masks, native_oinkologne_visuals as visuals
from . import native_saved_form_party_icons as party, native_tatsugiri_party_icons as pose
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .wind_abilities import _assemble


ORDINAL = 11
MAGIC = b'OGERICON'
ASSETS = (
    ('ue56-upstream', 'ogerpon/cornerstone', 0, '8bf0136ef643bfa2f117f0385a54ac8934174cff5a93acde0ea9d54a6e2fc932'),
    ('ue56-upstream', 'ogerpon/wellspring', 0, 'b881b82404873dd2f4f7cd3286a8bcf312b007b0e5927eb3b6c951e3cb43c103'),
    ('ue56-upstream', 'ogerpon/hearthflame', 0, '8d0137d982b2993d40e7c502fbee9b86b3a48a41949efd58c614da8441dd22bb'),
)
TAG_LITERAL = pose._caller(GBA_BASE, 0, species=masks.SPECIES, bias=ORDINAL - 1).index(
    struct.pack('<I', GBA_BASE | 1))


def _tag_code():
    # Party and box records keep the held item in the same native field.
    return _assemble([
        ('h', 0x8C40), ('ldr', 1, min(masks.MASKS)), ('h', 0x1A40, 0x2802), ('b', 8, 'unmasked'),
        ('h', 0x3001, 0x4770), ('label', 'unmasked'), ('h', 0x2000, 0x4770),
    ])


def _tag(rom, previous):
    caller = previous[0] if previous else rom.pointer(party.CALLER + 4) - 1
    at = rom.pointer(caller + TAG_LITERAL) - 1
    if not party._own(rom, at, _tag_code()):
        raise RomError('The Ogerpon held-mask icon reader differs')
    return GBA_BASE + at


def _installed(rom):
    from .native_bloodmoon_ursaluna_icons import native_fallbacks as bloodmoon_fallbacks

    previous = bloodmoon_fallbacks(rom)
    return overlay._read_overlay(rom, masks.SPECIES, ORDINAL, MAGIC, ASSETS,
                                 lambda image: _tag(image, previous), previous)


def native_fallbacks(rom):
    installed = _installed(rom)
    return installed[:2] if installed else None


def icon_source(rom):
    installed = _installed(rom)
    if not installed:
        raise RomError('The Ogerpon mask PC icons need the installed party icon rows')
    return installed[2:]


def install(project):
    from . import native_saved_form_box_icons as box

    rom = project.rom
    party.authorize(rom)
    visuals.authorize(rom)
    if native_fallbacks(rom) or not roaming.native_fallbacks(rom) or not masks._owner(rom):
        raise RomError('The Ogerpon mask icons need the existing party icon overlays and battle masks')
    code = _tag_code()
    with rom.transaction('Show Ogerpon held-mask icons in the native party and PC menus'):
        at = _allocate_best(rom, len(code), 0, len(rom.data))
        rom.write(at, code)
        menu = overlay._write_overlay(rom, masks.SPECIES, ORDINAL, MAGIC, ASSETS, GBA_BASE + at)
        pc = box.install_ogerpon(project)
    return {'forms': len(ASSETS), 'held_item_runtime_bytes': len(code), **menu,
            'pc_net_runtime_bytes': pc['net_runtime_bytes']}
