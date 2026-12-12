"""Trade two new starter icon animations for two more pinned Gen 9 icons."""

import struct

from . import gen9_assets, static_icons
from .rom import RomError
from .rom_profiles import VERIFIED_SHA256

STARTERS = ((1200, 'SPECIES_SPRIGATITO', 0x1D2B754),
            (1203, 'SPECIES_FUECOCO', 0xF2E684))
ADDITIONS = ((1210, 'SPECIES_OINKOLOGNE_M'), (1215, 'SPECIES_PAWMI'))
# These address-like words are inside independently referenced PCM samples.
PCM = ((0x8D720D, 0x8D6978, 0x8D8416, 0x6A01C0),
       (0x6DD61B, 0x6DD11C, 0x6DE6BC, 0x6A1C30),
       (0x70E4E5, 0x70DE64, 0x710AB4, 0x696758),
       (0x742AB9, 0x7424B0, 0x7430BF, 0x69DCAC),
       (0x6E7598, 0x6E5440, 0x6E89E3, 0x676AC0),
       (0x70CDE1, 0x70AE74, 0x70DE63, 0x6965D8),
       (0x6C4533, 0x6C4344, 0x6C5669, 0x676190))


def _references(data, ranges):
    view = memoryview(data)
    for shift in range(4):
        end = len(data) - (len(data) - shift) % 4
        for index, (value,) in enumerate(struct.iter_unpack('<I', view[shift:end])):
            if 0x08000000 <= value < 0x0E000000:
                target = (value - 0x08000000) & 0x01FFFFFF
                if any(a <= target < b for a, b in ranges):
                    yield shift + index * 4, value


def install(project):
    rom, resources = project.rom, project.resources
    if rom.sha256 != VERIFIED_SHA256 or static_icons.helper(rom) is None:
        raise RomError('Starter repack requires the reviewed ROM and static icon helper')
    originals = []
    placeholder = resources._asset(1, 'icon')
    for species, _ in ADDITIONS:
        target = resources._asset(species, 'icon')
        if target['offset'] != placeholder['offset'] or target['data'] != placeholder['data']:
            raise RomError('New icon target is not the reviewed placeholder')
    for species, symbol, offset in STARTERS:
        art = gen9_assets.load_assets(symbol)
        icon = resources._asset(species, 'icon')
        if (icon['offset'] != offset or icon['static_icon'] or icon['data'] != art['assets']['icon']
                or (offset, offset + 1024) not in rom.allocations
                or resources._icon_palette_reference(species)['index'] != art['icon_palette_index']
                or resources._icon_palette(species) != art['icon_palette']):
            raise RomError('Starter icon is not the reviewed animated allocation')
        originals.append((species, icon, art))
    ranges = [(offset, offset + 1024) for _, _, offset in STARTERS]
    expected = {site for site, _, _, _ in PCM} | {0x11BF574}
    expected.update(icon['pointer_offset'] for _, icon, _ in originals)
    found = {site for site, value in _references(rom.data, ranges)}
    if found != expected:
        raise RomError('Starter icon has unreviewed address-like words')
    for site, start, end, tone in PCM:
        if (not start + 16 <= site < site + 4 <= end
                or rom.read(start, end - start) != rom.source[start:end]
                or rom.read(tone, 12) != rom.source[tone:tone + 12]
                or rom.read(tone + 4, 4) != struct.pack('<I', 0x08000000 + start)):
            raise RomError('Starter icon PCM evidence changed')
    # One address-like word is inside this bounded, unchanged LZ image stream.
    if rom.read(0x11BF214, 0x4DF) != rom.source[0x11BF214:0x11BF6F3]:
        raise RomError('Starter icon compressed-image evidence changed')
    with rom.transaction('Repack starter icon frames and add Gen 9 icons'):
        for species, icon, art in originals:
            offset = icon['offset']
            rom.release(offset, offset + 1024)
            rom.allocate(512, at=offset)
            rom.write(offset, art['assets']['icon'][:512])
            rom.write(icon['pointer_offset'], struct.pack('<I', static_icons.MIRROR_BASE + offset))
        result = []
        for species, symbol in ADDITIONS:
            art = gen9_assets.load_assets(symbol)
            result.append(static_icons.install(project, species, art['assets']['icon'][:512],
                                               art['icon_palette_index'], art['icon_palette']))
        for species, _, art in originals:
            icon = resources._asset(species, 'icon')
            if not icon['static_icon'] or icon['decoded'] != art['assets']['icon'][:512]:
                raise RomError('Repacked starter frame changed')
    # shortcut: retain only first-frame starter icons until storage supports animation.
    return result
