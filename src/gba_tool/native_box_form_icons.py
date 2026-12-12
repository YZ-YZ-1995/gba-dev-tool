"""Select the female Oinkologne icon in the existing PC icon cache."""

from . import native_ogerpon_mask_art as battle, native_oinkologne_form as form
from . import native_oinkologne_visuals as visuals
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call, _jump, hook
from .validation import rom_proof


KEY, TILES, MULTI = 0xCC268, 0xCC1B8, 0xD07E4
BEFORE = {
    KEY: bytes.fromhex('06f0cefd824656466a461c4971181c4b181c097840185080'),
    TILES: bytes.fromhex('06f032ff6101064a'),
    MULTI: bytes.fromhex('012202f079fb041c281c02f047fc'),
}
BOX_ONLY, PALETTE_0, PALETTE_INDEX = 0xF800, 0xDAC0, 0xCC2E4


def _female():
    return [('ldr', 3, form.SPECIES), ('h', 0x4298), ('b', 1, 'native'),
            ('h', 0x060B, 0x0E1B, 0x2B00 | form.GENDER_RATIO), ('b', 2, 'native')]


def _entry(site, body):
    return _assemble([*body, *_jump(GBA_BASE + site + len(BEFORE[site])),
                      ('label', 'call'), ('h', 0x4718)])


def _key():
    # r6 and sl carry the cache key, including at the original destroy call.
    return _entry(KEY, [
        *_female(), ('ldr', 6, BOX_ONLY), ('ldr', 0, PALETTE_0), ('b', 14, 'store'),
        ('label', 'native'), *_call(0x080D2E08), ('h', 0x0006),
        ('ldr', 1, GBA_BASE + PALETTE_INDEX), ('h', 0x6809, 0x5D89),
        ('ldr', 0, PALETTE_0), ('h', 0x1840),
        ('label', 'store'), ('h', 0x46B2, 0x466A, 0x8050),
    ])


def _tiles(icon):
    return _entry(TILES, [
        ('ldr', 3, BOX_ONLY), ('h', 0x4298), ('b', 1, 'native'),
        ('ldr', 0, icon), ('b', 14, 'copy'),
        ('label', 'native'), *_call(0x080D3020),
        ('label', 'copy'), ('h', 0x0161), ('ldr', 2, 0x06010000),
    ])


def _multi(icon):
    # The native 4bpp blitter also accepts the owned compressed static pointer.
    return _entry(MULTI, [
        *_female(), ('ldr', 4, icon), ('h', 0x2000), ('b', 14, 'draw'),
        ('label', 'native'), ('h', 0x2201), *_call(0x080D2EDC), ('h', 0x0004, 0x0028),
        *_call(0x080D3080), ('label', 'draw'),
    ])


def _programs(rom):
    lookup = battle._owner(rom)['lookup']
    if not visuals._owner(rom, lookup):
        raise RomError('PC form icons require the installed female menu icons')
    directory = rom.pointer(visuals.IMAGE + 4) - 1 + len(visuals._image(0))
    icon, _ = visuals.DIRECTORY.unpack(rom.read(directory + len(visuals.MAGIC), visuals.DIRECTORY.size))
    return {KEY: _key(), TILES: _tiles(icon), MULTI: _multi(icon)}


def _entry_hook(site, at):
    return hook(at) + b'\xc0\x46' * ((len(BEFORE[site]) - 8) // 2)


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256:
        raise RomError('PC form icons require the verified source ROM')
    for site, raw in BEFORE.items():
        if rom.source[site:site + len(raw)] != raw:
            raise RomError('The native PC icon routine differs')
        if not rom._writable(site, site + len(raw)):
            rom.authorize(site, site + len(raw), 'Native PC form icons')


@rom_proof
def _owner(rom):
    if all(rom.read(site, len(raw)) == raw for site, raw in BEFORE.items()):
        return False
    from .native_saved_form_box_icons import native_fallbacks

    extended = native_fallbacks(rom)
    for site, code in _programs(rom).items():
        at = extended.get(site) if extended else rom.pointer(site + 4) - 1
        if (at & 3 or (at, at + len(code)) not in rom.allocations
                or rom.read(at, len(code)) != code
                or not extended and rom.read(site, len(BEFORE[site])) != _entry_hook(site, at)):
            raise RomError('The native PC form icon owner differs')
    return True


def install(project):
    rom = project.rom
    authorize(rom)
    if _owner(rom):
        raise RomError('Native PC form icons are already installed')
    programs = _programs(rom)
    with rom.transaction('Draw female Oinkologne in the native PC icon cache'):
        for site, code in sorted(programs.items(), key=lambda row: len(row[1]), reverse=True):
            at = _allocate_best(rom, len(code), 0, len(rom.data))
            rom.write(at, code)
            rom.write(site, _entry_hook(site, at))
        _owner(rom)
    return {'bytes': sum(map(len, programs.values())), 'icon_bytes_added': 0}


def validate(project):
    try:
        _owner(project.rom)
        return []
    except (RomError, ValueError, IndexError) as error:
        return [{'severity': 'error', 'message': str(error)}]
