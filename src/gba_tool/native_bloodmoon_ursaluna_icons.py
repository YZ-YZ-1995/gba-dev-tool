"""Show saved Bloodmoon Ursaluna in native party and PC icon renderers."""

from . import native_bloodmoon_ursaluna_art as art
from . import native_maushold_menu_icons as overlay, native_ogerpon_mask_icons as masks
from . import native_oinkologne_visuals as visuals, native_saved_form_party_icons as party
from .rom import RomError


ORDINAL = 14
MAGIC = b'BLMOICON'
ASSETS = (('ue56-extra-icons', 'ursaluna/bloodmoon', 2,
           '8b44e988c31c3534b86584f2d0666334e7c0253ace0d204d471ffb49071a4959'),)


def _tag(rom):
    tag = art.tag(rom)
    if not tag:
        raise RomError('Bloodmoon Ursaluna icons need the verified saved form')
    return tag


def _installed(rom):
    from .native_paldean_wooper_icons import native_fallbacks as wooper_fallbacks

    return overlay._read_overlay(rom, art.SPECIES, ORDINAL, MAGIC, ASSETS, _tag, wooper_fallbacks(rom))


def native_fallbacks(rom):
    installed = _installed(rom)
    return installed[:2] if installed else None


def icon_source(rom):
    installed = _installed(rom)
    if not installed:
        raise RomError('Bloodmoon Ursaluna PC icons need the installed party icon row')
    return installed[2:]


def install(project):
    from . import native_saved_form_box_icons as box

    rom = project.rom
    party.authorize(rom)
    visuals.authorize(rom)
    if native_fallbacks(rom) or not masks.native_fallbacks(rom):
        raise RomError('Bloodmoon Ursaluna icons need the existing party icon overlays')
    tag = _tag(rom)
    with rom.transaction('Show Bloodmoon Ursaluna in native party and PC menus'):
        menu = overlay._write_overlay(rom, art.SPECIES, ORDINAL, MAGIC, ASSETS, tag)
        pc = box.install_bloodmoon(project)
    return {'forms': 1, **menu, 'pc_net_runtime_bytes': pc['net_runtime_bytes']}
