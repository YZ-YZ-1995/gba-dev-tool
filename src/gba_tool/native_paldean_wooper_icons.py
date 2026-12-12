"""Show the pinned Paldean Wooper icon in native party and PC menus."""

from . import native_paldean_wooper_art as art
from . import native_maushold_menu_icons as overlay, native_oinkologne_visuals as visuals
from . import native_saved_form_party_icons as party
from .rom import RomError


ORDINAL = 15
MAGIC = b'PDWOICON'
ASSETS = (('ue56-upstream', 'wooper/paldea', 2,
           '0b2a71afb98e5d90598fee8604e179e1f5690c4630e665abc1604746ce778cf3'),)


def _tag(rom):
    tag = art.tag(rom)
    if not tag:
        raise RomError('Paldean Wooper icons require the verified saved form')
    return tag


def _installed(rom):
    return overlay._read_overlay(rom, art.SPECIES, ORDINAL, MAGIC, ASSETS, _tag)


def native_fallbacks(rom):
    installed = _installed(rom)
    return installed[:2] if installed else None


def icon_source(rom):
    installed = _installed(rom)
    if not installed:
        raise RomError('Paldean Wooper PC icons need the installed party icon row')
    return installed[2:]


def install(project):
    from . import native_bloodmoon_ursaluna_icons as bloodmoon, native_saved_form_box_icons as box

    rom = project.rom
    party.authorize(rom)
    visuals.authorize(rom)
    if native_fallbacks(rom) or not bloodmoon.native_fallbacks(rom):
        raise RomError('Paldean Wooper icons require the existing saved form overlays')
    tag = _tag(rom)
    with rom.transaction('Show saved Paldean Wooper in native party and PC menus'):
        menu = overlay._write_overlay(rom, art.SPECIES, ORDINAL, MAGIC, ASSETS, tag)
        pc = box.install_paldean_wooper(project)
    return {'forms': 1, **menu, 'pc_net_runtime_bytes': pc['net_runtime_bytes']}
