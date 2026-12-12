"""Draw female Oinkologne in the native party and summary menus."""

import struct

from . import compressed_static_icons as static, gen9_assets, native_oinkologne_form as form
from .dragonize import _allocate_best
from .resources import decode_indexed_png, encode_bgr555_palette
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call, _jump, hook
from .validation import rom_proof


IMAGE, PALETTE = 0xD2CF4, 0xD2D04
BEFORE = {
    IMAGE: bytes.fromhex('00f0f2f807901a48'),
    PALETTE: bytes.fromhex('1948201819490d1c007829180ba80180'),
}
PALETTES, PALETTE_INDEX, ANIMATIONS = 0x57C540, 0xD2D6C, 0xD2D64
MAGIC = b'OINKUI1\0'
DIRECTORY = struct.Struct('<2I')


def _frame(rom):
    root, _, hashes = gen9_assets._sources(gen9_assets.SOURCE_ROOT, gen9_assets.MANIFEST_PATH)
    relative = 'graphics/pokemon/oinkologne/f/icon.png'
    raw = gen9_assets._read_source(root, relative, form.FILES[-1][2], hashes)
    _, colors = decode_indexed_png(raw)
    base_palette = rom.pointer(PALETTES)
    index = rom.pointer(PALETTE_INDEX)
    if (rom.read(PALETTES + 4, 2) != b'\xc0\xda' or rom.read(index, 1) != b'\0'
            or rom.read(index + form.SPECIES, 1) != b'\1'
            or rom.read(base_palette, 32) != encode_bgr555_palette(colors)):
        raise RomError('Female Oinkologne requires the unchanged native icon palettes')
    return static.compress_frame(form.assets()['icon'][:512])


def _image(icon):
    # Native r4 holds species and r1 holds the mon's personality.
    return _assemble([
        ('ldr', 3, form.SPECIES), ('h', 0x429C), ('b', 1, 'native'),
        ('h', 0x060B, 0x0E1B, 0x2B00 | form.GENDER_RATIO), ('b', 2, 'native'),
        ('ldr', 0, icon), ('b', 14, 'image'),
        ('label', 'native'), *_call(0x080D2EDC),
        ('label', 'image'), ('h', 0x9007), ('ldr', 0, GBA_BASE + ANIMATIONS), ('h', 0x6800),
        *_jump(GBA_BASE + IMAGE + len(BEFORE[IMAGE])), ('label', 'call'), ('h', 0x4718),
    ])


def _palette(icon):
    # Reuse the native tag while requesting the already installed first palette.
    return _assemble([
        ('h', 0x9807), ('ldr', 1, icon), ('h', 0x4288), ('b', 1, 'native'),
        ('h', 0x2000), *_call(0x080D2F68), ('ldr', 5, 0xDAC0), ('h', 0x0029), ('b', 14, 'store'),
        ('label', 'native'), ('ldr', 0, GBA_BASE + PALETTE_INDEX), ('h', 0x6800, 0x5D00),
        ('ldr', 5, 0xDAC0), ('h', 0x1829),
        ('label', 'store'), ('h', 0xA80B, 0x8001), *_jump(GBA_BASE + PALETTE + len(BEFORE[PALETTE])),
        ('label', 'call'), ('h', 0x4718),
    ])


def _entries(icon, summary):
    return {IMAGE: _image(icon) + MAGIC + DIRECTORY.pack(icon, summary), PALETTE: _palette(icon)}


def _entry_hook(site, at):
    return hook(at) + b'\xC0\x46' * ((len(BEFORE[site]) - 8) // 2)


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256:
        raise RomError('Female Oinkologne menus require the verified source ROM')
    for site, raw in BEFORE.items():
        if rom.source[site:site + len(raw)] != raw:
            raise RomError('Female Oinkologne native icon creator differs')
        if not rom._writable(site, site + len(raw)):
            rom.authorize(site, site + len(raw), 'Female Oinkologne party icon')


@rom_proof
def _owner(rom, fallback):
    if all(rom.read(site, len(raw)) == raw for site, raw in BEFORE.items()):
        return None
    from . import native_oinkologne_art as art

    if not form._owner(rom) or static.runtime(rom) is None:
        raise RomError('Female Oinkologne menus require verified form and static icon runtime')
    start = rom.pointer(IMAGE + 4) - 1
    directory = start + len(_image(0))
    if rom.read(directory, len(MAGIC)) != MAGIC:
        raise RomError('Female Oinkologne icon directory differs')
    icon, summary = DIRECTORY.unpack(rom.read(directory + len(MAGIC), DIRECTORY.size))
    rows = art.active_rows(rom)
    if rows is None:
        raise RomError('Female Oinkologne summary art is absent')
    palette_icon = _frame(rom)
    assets = {icon - static.MIRROR_BASE: palette_icon, summary - GBA_BASE: form._selector(fallback, rows)}
    for at, code in assets.items():
        if at & 3 or (at, at + len(code)) not in rom.allocations or rom.read(at, len(code)) != code:
            raise RomError('Female Oinkologne menu asset or selector differs')
    for site, code in _entries(icon, summary).items():
        at = rom.pointer(site + 4) - 1
        expected_hook = rom.read(site, len(BEFORE[site])) == _entry_hook(site, at)
        if site == PALETTE:
            from .native_saved_form_party_icons import active_palette_fallback

            previous = active_palette_fallback(rom)
            if previous is not None:
                at = previous
        if (at & 3 or (at, at + len(code)) not in rom.allocations or rom.read(at, len(code)) != code
                or not expected_hook):
            raise RomError('Female Oinkologne icon creator owner differs')
    return summary


def summary_lookup(rom, fallback):
    return _owner(rom, fallback) or fallback


def install(project):
    from . import native_ogerpon_mask_art as old_art, native_ogerpon_mask_summary as summary
    from . import native_oinkologne_art as art

    rom = project.rom
    authorize(rom)
    addresses = old_art._owner(rom)
    fallback, rows = addresses['lookup'], art.active_rows(rom)
    if not rows or _owner(rom, fallback) or not form._owner(rom) or not static.runtime(rom):
        raise RomError('Female Oinkologne menu install needs existing form art and untouched icon hooks')
    summary._owner(rom)
    frame = _frame(rom)
    selector = form._selector(fallback, rows)
    with rom.transaction('Show female Oinkologne in the native party and summary menus'):
        icon_at = _allocate_best(rom, len(frame), 0, len(rom.data))
        lookup_at = _allocate_best(rom, len(selector), 0, len(rom.data))
        rom.write(icon_at, frame)
        rom.write(lookup_at, selector)
        programs = _entries(static.MIRROR_BASE + icon_at, GBA_BASE + lookup_at)
        for site, code in programs.items():
            at = _allocate_best(rom, len(code), 0, len(rom.data))
            rom.write(at, code)
            rom.write(site, _entry_hook(site, at))
        for site, code in summary._programs(rom).items():
            rom.write(rom.pointer(site + 4) - 1, code)
        summary._owner(rom)
    return {'bytes': len(frame) + len(selector) + sum(map(len, programs.values())), 'new_portrait_bytes': 0}


def validate(project):
    from . import native_ogerpon_mask_art as art, native_ogerpon_mask_summary as summary

    rom = project.rom
    try:
        if any(rom.read(site, len(raw)) != raw for site, raw in BEFORE.items()):
            if not _owner(rom, art._owner(rom)['lookup']):
                raise RomError('Female Oinkologne visual owner is absent')
            summary._owner(rom)
        return []
    except (RomError, ValueError, IndexError) as error:
        return [{'severity': 'error', 'message': str(error)}]
