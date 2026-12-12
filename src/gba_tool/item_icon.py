"""Read-only previews of item icons from the live native table."""

from .adapters import UltimateEmerald55Adapter
from .item_addition import ICON_REFERENCES, ICON_TABLE, NEW_ITEM_ID, item_layout
from .native_item_icon_bounds import owner
from .resources import ResourceError, _decode_lz77, decode_4bpp_tiles, decode_bgr555_palette, encode_indexed_png
from .rom import RomError


_ICON_SIZE = 24
_ART_BYTES = _ICON_SIZE * _ICON_SIZE // 2
_PALETTE_BYTES = 32
_NO_ICON = "这个道具没有可预览的原生图标。"


def _decode_stream(rom, pointer, size):
    offset = rom.pointer(pointer)
    raw = rom.read(offset, min(1024, len(rom.source) - offset))
    # Some original streams overshoot in their last token; changed streams must decode strictly.
    decoded, consumed = _decode_lz77(raw, size, allow_overrun=True)
    if raw[:consumed] != rom.source[offset:offset + consumed]:
        decoded, consumed = _decode_lz77(raw, size)
    if len(decoded) != size:
        raise ResourceError("道具图标的解压尺寸不符。")
    return decoded, (offset, offset + consumed)


def _icon_data(project, identifier):
    rom = project.rom
    if getattr(project.adapter, "id", None) != UltimateEmerald55Adapter.id or type(identifier) is not int:
        raise RomError(_NO_ICON)
    try:
        owner(rom)
        _, added = item_layout(rom)
        count = NEW_ITEM_ID + added
        if not 0 < identifier < count:
            raise RomError(_NO_ICON)
        table, second = (rom.pointer(reference) for reference in ICON_REFERENCES)
        valid_span = (table == ICON_TABLE if not added else
                      any(start == table and table + count * 8 <= end for start, end in rom.allocations))
        if table != second or not valid_span:
            raise RomError("道具图标表的位置或范围未通过校验。")
        row = table + identifier * 8
        if rom.read(row, 8) == rom.read(table, 8):
            raise RomError(_NO_ICON)
        tiles, art_span = _decode_stream(rom, row, _ART_BYTES)
        if not any(tiles):
            raise RomError(_NO_ICON)
        palette, palette_span = _decode_stream(rom, row + 4, _PALETTE_BYTES)
        return tiles, palette, art_span, palette_span
    except ResourceError as error:
        raise RomError("道具图标或调色板无法解压。") from error


def item_icon_available(project, identifier):
    try:
        _icon_data(project, identifier)
    except RomError:
        return False
    return True


def preview_item_icon(project, identifier):
    tiles, palette, _, _ = _icon_data(project, identifier)
    return encode_indexed_png(decode_4bpp_tiles(tiles, _ICON_SIZE, _ICON_SIZE),
                              decode_bgr555_palette(palette), transparent_index=0)


def item_icon_spans(project, identifier):
    """Return the current validated image and palette stream boundaries."""
    _, _, art_span, palette_span = _icon_data(project, identifier)
    return art_span, palette_span
