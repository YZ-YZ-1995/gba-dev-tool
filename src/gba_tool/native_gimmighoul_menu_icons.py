"""Use the pinned Roaming Gimmighoul icon in native party and PC menus."""

from . import compressed_static_icons as static, native_gimmighoul_roaming as forms
from . import native_maushold_menu_icons as maushold, native_oinkologne_visuals as visuals
from . import native_saved_form_party_icons as party
from .rom import RomError


ORDINAL = 10
MAGIC = b'GIMMICON'
ASSETS = (('ue56-upstream', 'gimmighoul/roaming', 0,
           '8d89781c99b66c147dcf3f73ed9e13bb38c2712a608c40794947ec9e5850ec22'),)


def _tag(rom):
    tag = forms.routes(rom).get('tag')
    if not tag or not static.runtime(rom):
        raise RomError('Roaming Gimmighoul icons need the verified native form and static icon readers')
    return tag


def _installed(rom):
    from .native_ogerpon_mask_icons import native_fallbacks as mask_fallbacks

    return maushold._read_overlay(rom, forms.SPECIES, ORDINAL, MAGIC, ASSETS, _tag, mask_fallbacks(rom))


def native_fallbacks(rom):
    installed = _installed(rom)
    return installed[:2] if installed else None


def icon_source(rom):
    installed = _installed(rom)
    if not installed:
        raise RomError('Roaming Gimmighoul PC icons need the installed party icon row')
    return installed[2:]


def install(project):
    from . import native_saved_form_box_icons as box_icons

    rom = project.rom
    party.authorize(rom)
    visuals.authorize(rom)
    if native_fallbacks(rom) or not maushold.native_fallbacks(rom):
        raise RomError('Roaming Gimmighoul icons need the existing Maushold Four party reader')
    tag = _tag(rom)
    with rom.transaction('Show Roaming Gimmighoul in native party and PC menus'):
        overlay = maushold._write_overlay(rom, forms.SPECIES, ORDINAL, MAGIC, ASSETS, tag)
        pc = box_icons.install_gimmighoul(project)
    return {'forms': 1, **overlay, 'pc_net_runtime_bytes': pc['net_runtime_bytes']}
