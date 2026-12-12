"""Reuse the pinned four-member Maushold icon in the native party and PC menus."""

import struct

from . import compressed_static_icons as static, native_oinkologne_visuals as visuals
from . import native_rare_evolution_forms as forms, native_saved_form_party_icons as party
from . import native_tatsugiri_party_icons as pose_icons
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .wind_abilities import hook


ORDINAL = 9
MAGIC = b'MAUSICON'
DIRECTORY = struct.Struct('<3I')
ASSETS = (('ue56-upstream', 'maushold/four', 1,
           '4d0beb727476ffa8c3d05f2e68e92a76660b45212df29a7d1d5451f8980872e1'),)


def _tag(rom):
    tag = forms.routes(rom).get('tag')
    if not tag or not static.runtime(rom):
        raise RomError('Maushold Four icons need the verified rare evolution and static icon readers')
    return tag


def _palette(fallback, row, species, ordinal, count=1):
    return pose_icons._palette(fallback, row, species=species, first=ordinal, count=count)


def _entries(tag, caller, palette, row, species, ordinal, magic, count=1):
    code = pose_icons._caller(tag, caller, species=species, bias=ordinal - 1)
    return code, _palette(palette, row, species, ordinal, count) + magic + DIRECTORY.pack(caller, palette, row)


def _read_overlay(rom, species, ordinal, magic, assets, tag_reader, previous=None):
    if rom.read(party.CALLER, len(party.BEFORE)) == party.BEFORE:
        return None
    caller = previous[0] if previous else rom.pointer(party.CALLER + 4) - 1
    palette = previous[1] if previous else rom.pointer(visuals.PALETTE + 4) - 1
    count = len(assets)
    directory = palette + len(_palette(0, 0, species, ordinal, count))
    if rom.read(directory, len(magic)) != magic:
        return None
    prior_caller, prior_palette, row = DIRECTORY.unpack(rom.read(directory + len(magic), DIRECTORY.size))
    tag = tag_reader(rom)
    first, second = _entries(tag, prior_caller, prior_palette, row, species, ordinal, magic, count)
    offset = row - GBA_BASE
    if (not party._own(rom, caller, first) or not party._own(rom, palette, second)
            or not previous and rom.read(party.CALLER, len(party.BEFORE)) != hook(caller) + b'\xc0\x46'
            or not previous and rom.read(visuals.PALETTE, len(visuals.BEFORE[visuals.PALETTE])) != visuals._entry_hook(visuals.PALETTE, palette)
            or (offset, offset + count * party.ROW.size) not in rom.allocations):
        raise RomError(f'The party icon readers for {assets[0][1]} differ')
    for position, (_, index, packed) in enumerate(party.assets(rom, assets)):
        at = offset + position * party.ROW.size
        pointer, stored_index = party.ROW.unpack(rom.read(at, party.ROW.size))
        if index != stored_index or not party._own(rom, pointer - static.MIRROR_BASE, packed):
            raise RomError(f'The party icon frame for {assets[position][1]} differs')
    return prior_caller - GBA_BASE, prior_palette - GBA_BASE, tag, row


def _installed(rom):
    from .native_gimmighoul_menu_icons import native_fallbacks as roaming_fallbacks

    return _read_overlay(rom, forms.MAUSHOLD, ORDINAL, MAGIC, ASSETS, _tag, roaming_fallbacks(rom))


def native_fallbacks(rom):
    installed = _installed(rom)
    return installed[:2] if installed else None


def icon_source(rom):
    installed = _installed(rom)
    if not installed:
        raise RomError('Maushold Four PC icons need the installed party icon row')
    return installed[2:]


def _write_overlay(rom, species, ordinal, magic, assets, tag):
    prior_caller = GBA_BASE + rom.pointer(party.CALLER + 4) - 1
    prior_palette = GBA_BASE + rom.pointer(visuals.PALETTE + 4) - 1
    pinned = party.assets(rom, assets)
    records = []
    for _, index, packed in pinned:
        frame_at = _allocate_best(rom, len(packed), 0, len(rom.data))
        rom.write(frame_at, packed)
        records.append(party.ROW.pack(static.MIRROR_BASE + frame_at, index))
    rows = b''.join(records)
    row_at = _allocate_best(rom, len(rows), 0, len(rom.data))
    rom.write(row_at, rows)
    first, second = _entries(tag, prior_caller, prior_palette, GBA_BASE + row_at, species, ordinal, magic, len(assets))
    palette_at = _allocate_best(rom, len(second), 0, len(rom.data))
    caller_at = _allocate_best(rom, len(first), 0, len(rom.data))
    rom.write(palette_at, second)
    rom.write(caller_at, first)
    rom.write(visuals.PALETTE, visuals._entry_hook(visuals.PALETTE, palette_at))
    rom.write(party.CALLER, hook(caller_at) + b'\xc0\x46')
    party.icon_rows(rom)
    return {'icon_payload_bytes': sum(len(packed) for _, _, packed in pinned), 'row_bytes': len(rows),
            'party_runtime_bytes': len(first) + len(second)}


def install(project):
    from . import native_saved_form_box_icons as box_icons

    rom = project.rom
    party.authorize(rom)
    visuals.authorize(rom)
    if native_fallbacks(rom) or not pose_icons.native_fallbacks(rom):
        raise RomError('Maushold Four icons need the existing Tatsugiri party reader')
    tag = _tag(rom)
    with rom.transaction('Show four-member Maushold in native party and PC menus'):
        overlay = _write_overlay(rom, forms.MAUSHOLD, ORDINAL, MAGIC, ASSETS, tag)
        pc = box_icons.install_maushold(project)
    return {'forms': 1, **overlay, 'pc_net_runtime_bytes': pc['net_runtime_bytes']}
