"""GBA resource codecs; these functions never read or modify a ROM.

Tile order is 8 x 8 tiles, left to right then top to bottom (1D mapping).
Palette components are 8-bit RGB; GBA colors store R in bits 0..4.
Raw PCM is signed 8-bit mono and contains no game-specific sound header.

Format references:
https://github.com/pret/pokeemerald/blob/master/tools/gbagfx/lz.c
https://gbadev.net/tonc/bitmaps.html
https://gbadev.net/tonc/regbg.html
https://www.w3.org/TR/png-3/
"""

from __future__ import annotations

import io
import struct
import wave
import zlib
from collections import deque
from collections.abc import Sequence


class ResourceError(ValueError):
    """A resource is malformed or unsupported by the selected codec."""


def _binary(data: bytes) -> bytes:
    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise ResourceError("Resource data must be bytes")
    return bytes(data)


def lz77_decompress(data: bytes, *, max_output_size: int = 0xFFFFFF) -> bytes:
    """Decode a BIOS LZ10 stream, ignoring padding after its final token.

    The output limit is checked before allocation. Invalid distances, truncated
    tokens and tokens exceeding the declared output length are rejected.
    """
    return _decode_lz77(data, max_output_size)[0]


def lz77_stream_size(data: bytes, *, max_output_size: int = 0xFFFFFF) -> int:
    """Return the consumed LZ10 bytes, excluding any following alignment padding."""
    return _decode_lz77(data, max_output_size)[1]


def _decode_lz77(data: bytes, max_output_size: int, *, allow_overrun: bool = False) -> tuple[bytes, int]:
    data = _binary(data)
    if type(max_output_size) is not int or max_output_size < 0:
        raise ResourceError("Output limit must be a nonnegative integer")
    if len(data) < 4 or data[0] != 0x10:
        raise ResourceError("Expected a GBA LZ77 0x10 header")
    size = int.from_bytes(data[1:4], "little")
    if size > max_output_size:
        raise ResourceError("LZ77 output exceeds the configured size limit")
    output = bytearray()
    cursor = 4
    while len(output) < size:
        if cursor >= len(data):
            raise ResourceError("Truncated LZ77 flag byte")
        flags = data[cursor]
        cursor += 1
        for bit in range(7, -1, -1):
            if len(output) == size:
                break
            if flags & (1 << bit):
                if cursor + 2 > len(data):
                    raise ResourceError("Truncated LZ77 back reference")
                first, second = data[cursor:cursor + 2]
                cursor += 2
                length = (first >> 4) + 3
                distance = ((first & 15) << 8 | second) + 1
                if distance > len(output):
                    raise ResourceError("LZ77 back reference precedes output")
                if len(output) + length > size:
                    if not allow_overrun:
                        raise ResourceError("LZ77 token exceeds declared output length")
                    length = size - len(output)
                for _ in range(length):
                    output.append(output[-distance])
            else:
                if cursor >= len(data):
                    raise ResourceError("Truncated LZ77 literal")
                output.append(data[cursor])
                cursor += 1
    return bytes(output), cursor


def lz77_compress(data: bytes) -> bytes:
    """Encode a 4-byte padded BIOS LZ10 stream using greedy sliding-window matches."""
    data = _binary(data)
    if len(data) > 0xFFFFFF:
        raise ResourceError("LZ77 supports at most 0xFFFFFF decompressed bytes")
    output = bytearray(b"\x10" + len(data).to_bytes(3, "little"))
    positions: dict[bytes, deque[int]] = {}
    cursor = 0
    while cursor < len(data):
        flag_offset = len(output)
        output.append(0)
        for bit in range(7, -1, -1):
            if cursor == len(data):
                break
            length, distance = 0, 0
            key = data[cursor:cursor + 3]
            if len(key) == 3:
                for candidate in reversed(positions.get(key, ())):
                    match = 3
                    while match < 18 and cursor + match < len(data) and data[candidate + match] == data[cursor + match]:
                        match += 1
                    if match > length:
                        length, distance = match, cursor - candidate
                    if match == 18:
                        break
            if length >= 3:
                output[flag_offset] |= 1 << bit
                packed = (length - 3) << 12 | distance - 1
                output.extend(packed.to_bytes(2, "big"))
            else:
                length = 1
                output.append(data[cursor])
            for at in range(cursor, cursor + length):
                if at >= 4096:
                    old_key = data[at - 4096:at - 4093]
                    old_positions = positions.get(old_key)
                    if old_positions:
                        old_positions.popleft()
                        if not old_positions:
                            del positions[old_key]
                if at + 3 <= len(data):
                    positions.setdefault(data[at:at + 3], deque()).append(at)
            cursor += length
    output.extend(b"\0" * (-len(output) % 4))
    return bytes(output)


def _tile_dimensions(width: int, height: int) -> None:
    if (type(width) is not int or type(height) is not int
            or width <= 0 or height <= 0 or width % 8 or height % 8):
        raise ResourceError("Tile image width and height must be positive multiples of 8")


def decode_4bpp_tiles(data: bytes, width: int, height: int) -> list[list[int]]:
    """Decode tiled 4bpp bytes to rows of palette indices (0..15)."""
    data = _binary(data)
    _tile_dimensions(width, height)
    if len(data) != width * height // 2:
        raise ResourceError("4bpp data size does not match image dimensions")
    pixels = [[0] * width for _ in range(height)]
    cursor = 0
    for tile_y in range(0, height, 8):
        for tile_x in range(0, width, 8):
            for y in range(tile_y, tile_y + 8):
                for x in range(tile_x, tile_x + 8, 2):
                    value = data[cursor]
                    cursor += 1
                    pixels[y][x] = value & 15
                    pixels[y][x + 1] = value >> 4
    return pixels


def encode_4bpp_tiles(pixels: Sequence[Sequence[int]]) -> bytes:
    """Encode rectangular pixel rows in GBA 1D tile order; no quantization."""
    if not isinstance(pixels, Sequence) or not pixels:
        raise ResourceError("Expected nonempty pixel rows")
    if not isinstance(pixels[0], Sequence):
        raise ResourceError("Expected pixel rows")
    width, height = len(pixels[0]), len(pixels)
    _tile_dimensions(width, height)
    for row in pixels:
        if not isinstance(row, Sequence) or len(row) != width:
            raise ResourceError("Pixel rows must have the same width")
        if any(type(pixel) is not int or not 0 <= pixel <= 15 for pixel in row):
            raise ResourceError("4bpp pixel indices must be integers from 0 to 15")
    output = bytearray()
    for tile_y in range(0, height, 8):
        for tile_x in range(0, width, 8):
            for y in range(tile_y, tile_y + 8):
                for x in range(tile_x, tile_x + 8, 2):
                    output.append(pixels[y][x] | pixels[y][x + 1] << 4)
    return bytes(output)


def decode_bgr555_palette(data: bytes) -> list[tuple[int, int, int]]:
    """Decode little-endian GBA colors; unused bit 15 is ignored."""
    data = _binary(data)
    if len(data) % 2:
        raise ResourceError("Palette data must contain complete 16-bit colors")
    colors = []
    for offset in range(0, len(data), 2):
        value = int.from_bytes(data[offset:offset + 2], "little")
        components = [(value >> shift) & 31 for shift in (0, 5, 10)]
        colors.append(tuple((component << 3) | (component >> 2) for component in components))
    return colors


def encode_bgr555_palette(colors: Sequence[Sequence[int]]) -> bytes:
    """Quantize 8-bit RGB components to their nearest GBA 5-bit values."""
    if not isinstance(colors, Sequence):
        raise ResourceError("Expected a sequence of RGB colors")
    output = bytearray()
    for color in colors:
        if (not isinstance(color, Sequence) or len(color) != 3
                or any(type(component) is not int or not 0 <= component <= 255 for component in color)):
            raise ResourceError("Palette colors must contain three integer RGB components from 0 to 255")
        red, green, blue = [(component * 31 + 127) // 255 for component in color]
        output.extend((red | green << 5 | blue << 10).to_bytes(2, "little"))
    return bytes(output)


def wav_to_pcm8(data: bytes) -> tuple[bytes, int]:
    """Read an uncompressed mono 8-bit WAV as GBA signed PCM and sample rate.

    No resampling, game-specific cry header or loop metadata is inferred.
    """
    data = _binary(data)
    try:
        with wave.open(io.BytesIO(data), "rb") as source:
            if source.getnchannels() != 1 or source.getsampwidth() != 1:
                raise ResourceError("WAV must be mono 8-bit PCM")
            if source.getcomptype() != "NONE":
                raise ResourceError("WAV must contain uncompressed PCM")
            rate = source.getframerate()
            expected = source.getnframes()
            frames = source.readframes(expected)
            if rate <= 0 or len(frames) != expected:
                raise ResourceError("Invalid sample rate or truncated WAV samples")
    except (wave.Error, EOFError) as error:
        raise ResourceError(f"Invalid WAV: {error}") from error
    return bytes(sample ^ 0x80 for sample in frames), rate


def pcm8_to_wav(data: bytes, sample_rate: int) -> bytes:
    """Write raw signed 8-bit mono PCM to a standard unsigned 8-bit WAV."""
    data = _binary(data)
    if type(sample_rate) is not int or not 1 <= sample_rate <= 0xFFFFFFFF:
        raise ResourceError("Sample rate must be a positive 32-bit integer")
    output = io.BytesIO()
    with wave.open(output, "wb") as target:
        target.setnchannels(1)
        target.setsampwidth(1)
        target.setframerate(sample_rate)
        target.writeframes(bytes(sample ^ 0x80 for sample in data))
    return output.getvalue()


def encode_indexed_bmp(pixels: Sequence[Sequence[int]], palette: Sequence[Sequence[int]]) -> bytes:
    """Export a tiled-image-sized indexed BMP retaining all palette indices."""
    encode_4bpp_tiles(pixels)
    encode_bgr555_palette(palette)
    if not 1 <= len(palette) <= 16 or any(pixel >= len(palette) for row in pixels for pixel in row):
        raise ResourceError("BMP requires 1..16 colors and valid palette indices")
    width, height = len(pixels[0]), len(pixels)
    stride = (width + 3) & ~3
    offset = 54 + 4 * len(palette)
    header = struct.pack("<2sIHHI", b"BM", offset + stride * height, 0, 0, offset)
    header += struct.pack("<IiiHHIIiiII", 40, width, height, 1, 8, 0, stride * height,
                          2835, 2835, len(palette), 0)
    colors = b"".join(bytes((blue, green, red, 0)) for red, green, blue in palette)
    rows = b"".join(bytes(row) + b"\0" * (stride - width) for row in reversed(pixels))
    return header + colors + rows


def decode_indexed_bmp(data: bytes) -> tuple[list[list[int]], list[tuple[int, int, int]]]:
    """Read uncompressed 4/8-bit indexed BMPs with at most 16 used colors."""
    data = _binary(data)
    if len(data) < 54 or data[:2] != b"BM":
        raise ResourceError("Expected a Windows indexed BMP")
    declared_size, offset = struct.unpack_from("<I4xI", data, 2)
    dib_size, width, height, planes, bits, compression = struct.unpack_from("<IiiHHI", data, 14)
    if (dib_size < 40 or 14 + dib_size > len(data) or width <= 0 or height == 0
            or width * abs(height) > 0x1000000 or planes != 1 or bits not in (4, 8) or compression != 0):
        raise ResourceError("BMP must be uncompressed 4/8-bit indexed pixels")
    _tile_dimensions(width, abs(height))
    color_count = struct.unpack_from("<I", data, 46)[0] or 1 << bits
    if not 1 <= color_count <= 1 << bits:
        raise ResourceError("Invalid BMP palette size")
    palette_end = 14 + dib_size + color_count * 4
    stride = ((width * bits + 31) // 32) * 4
    if (offset < palette_end or offset + stride * abs(height) > len(data)
            or declared_size > len(data) or declared_size < offset + stride * abs(height)):
        raise ResourceError("Truncated BMP palette or pixels")
    palette = []
    for index in range(min(color_count, 16)):
        blue, green, red = data[14 + dib_size + index * 4:17 + dib_size + index * 4]
        palette.append((red, green, blue))
    pixels = []
    for y in range(abs(height)):
        row = data[offset + y * stride:offset + (y + 1) * stride]
        if bits == 4:
            values = [component for value in row for component in (value >> 4, value & 15)][:width]
        else:
            values = list(row[:width])
        if any(value >= len(palette) for value in values):
            raise ResourceError("BMP uses more than the first 16 palette colors")
        pixels.append(values)
    if height > 0:
        pixels.reverse()
    return pixels, palette


_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_PNG_MAX_PIXELS = 0x1000000
_PNG_MAX_FILE_SIZE = 0x2000000


def _png_dimensions(width: int, height: int) -> None:
    if (type(width) is not int or type(height) is not int
            or width <= 0 or height <= 0 or width * height > _PNG_MAX_PIXELS):
        raise ResourceError("PNG dimensions must be positive and contain at most 16 million pixels")


def _png_chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def encode_indexed_png(pixels: Sequence[Sequence[int]], colors: Sequence[Sequence[int]],
                       transparent_index: int | None = None) -> bytes:
    """Write a static 4-bit PNG with unchanged palette order and color values."""
    if not isinstance(pixels, Sequence) or not pixels or not isinstance(pixels[0], Sequence):
        raise ResourceError("Expected nonempty pixel rows")
    width, height = len(pixels[0]), len(pixels)
    _png_dimensions(width, height)
    encode_bgr555_palette(colors)
    if not 1 <= len(colors) <= 16:
        raise ResourceError("PNG requires 1..16 RGB palette colors")
    if transparent_index is not None and (type(transparent_index) is not int
                                          or not 0 <= transparent_index < len(colors)):
        raise ResourceError("PNG transparent index must reference a palette color")
    rows = bytearray()
    for row in pixels:
        if not isinstance(row, Sequence) or len(row) != width:
            raise ResourceError("Pixel rows must have the same width")
        if any(type(pixel) is not int or not 0 <= pixel < len(colors) for pixel in row):
            raise ResourceError("PNG pixel indices must reference one of the first 16 palette colors")
        rows.append(0)
        rows.extend(row[x] << 4 | (row[x + 1] if x + 1 < width else 0) for x in range(0, width, 2))
    output = _PNG_SIGNATURE + _png_chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 4, 3, 0, 0, 0))
    output += _png_chunk(b"PLTE", bytes(component for color in colors for component in color))
    if transparent_index is not None:
        output += _png_chunk(b"tRNS", b"\xff" * transparent_index + b"\0")
    return output + _png_chunk(b"IDAT", zlib.compress(rows)) + _png_chunk(b"IEND", b"")


def decode_indexed_png(data: bytes) -> tuple[list[list[int]], list[tuple[int, int, int]]]:
    """Read static, noninterlaced 4/8-bit indexed PNGs using at most 16 colors.

    Unused palette entries after the first 16 are ignored, as in the BMP codec.
    Transparency, if present, must retain GBA's transparent index 0; partial
    alpha and transparency on other indices cannot be represented in GBA art.
    """
    data = _binary(data)
    if not data.startswith(_PNG_SIGNATURE):
        raise ResourceError("Expected an indexed PNG signature")
    if len(data) > _PNG_MAX_FILE_SIZE:
        raise ResourceError("PNG file exceeds the supported size limit")
    cursor = len(_PNG_SIGNATURE)
    header = palette = None
    compressed = bytearray()
    idat_seen = idat_finished = transparency_seen = ended = False
    while cursor < len(data):
        if cursor + 12 > len(data):
            raise ResourceError("Truncated PNG chunk")
        length, kind = struct.unpack_from(">I4s", data, cursor)
        end = cursor + 12 + length
        if length > 0x7FFFFFFF or end > len(data):
            raise ResourceError("Truncated or excessive PNG chunk length")
        if any(not (65 <= char <= 90 or 97 <= char <= 122) for char in kind) or not 65 <= kind[2] <= 90:
            raise ResourceError("Invalid PNG chunk type")
        payload = data[cursor + 8:end - 4]
        expected_crc = struct.unpack_from(">I", data, end - 4)[0]
        if zlib.crc32(kind + payload) != expected_crc:
            raise ResourceError("PNG chunk CRC does not match its contents")
        if header is None and kind != b"IHDR":
            raise ResourceError("PNG IHDR must be its first chunk")
        if idat_seen and kind != b"IDAT":
            idat_finished = True
        if kind == b"IHDR":
            if header is not None or length != 13:
                raise ResourceError("PNG must contain one 13-byte IHDR")
            width, height, bits, color_type, compression, filtering, interlace = struct.unpack(">IIBBBBB", payload)
            _png_dimensions(width, height)
            if color_type != 3:
                raise ResourceError("PNG must use indexed color; export a 16-color indexed PNG without RGB/RGBA conversion")
            if bits not in (4, 8) or compression or filtering or interlace:
                raise ResourceError("PNG must use 4/8-bit indexed pixels, standard compression/filtering, and no interlace")
            header = width, height, bits
        elif kind == b"PLTE":
            if palette is not None or idat_seen or not length or length % 3 or length > 3 * (1 << bits):
                raise ResourceError("Invalid or misplaced PNG palette")
            palette = [tuple(payload[index:index + 3]) for index in range(0, length, 3)]
        elif kind == b"tRNS":
            if palette is None or idat_seen or transparency_seen or not 1 <= length <= len(palette):
                raise ResourceError("Invalid or misplaced PNG transparency")
            if payload[0] not in (0, 255) or any(alpha != 255 for alpha in payload[1:]):
                raise ResourceError("GBA PNG transparency supports only palette index 0, without partial alpha")
            transparency_seen = True
        elif kind == b"IDAT":
            if palette is None or idat_finished:
                raise ResourceError("PNG IDAT chunks must follow PLTE and be consecutive")
            compressed.extend(payload)
            idat_seen = True
        elif kind == b"IEND":
            if length or not idat_seen or end != len(data):
                raise ResourceError("Invalid PNG end chunk or trailing data")
            ended = True
            break
        elif kind in (b"acTL", b"fcTL", b"fdAT"):
            raise ResourceError("Animated PNG is unsupported; export a static indexed sprite sheet containing every frame")
        elif not kind[0] & 32:
            raise ResourceError("Unsupported critical PNG chunk")
        cursor = end
    if not ended:
        raise ResourceError("PNG is missing image data or its end chunk")
    stride = (width * bits + 7) // 8
    expected_size = (stride + 1) * height
    try:
        decoder = zlib.decompressobj()
        raw = decoder.decompress(compressed, expected_size + 1)
        if len(raw) > expected_size or decoder.unconsumed_tail:
            raise ResourceError("PNG decompressed data exceeds its declared dimensions")
        if len(raw) != expected_size or not decoder.eof or decoder.unused_data:
            raise ResourceError("Truncated PNG pixels or extra compressed image data")
    except zlib.error as error:
        raise ResourceError(f"Invalid PNG compression: {error}") from error
    pixels = []
    previous = bytearray(stride)
    for offset in range(0, len(raw), stride + 1):
        filtering = raw[offset]
        if filtering > 4:
            raise ResourceError("Unsupported PNG scanline filter")
        row = bytearray(raw[offset + 1:offset + stride + 1])
        for x in range(stride):
            left = row[x - 1] if x else 0
            above, upper_left = previous[x], previous[x - 1] if x else 0
            if filtering == 1:
                predictor = left
            elif filtering == 2:
                predictor = above
            elif filtering == 3:
                predictor = (left + above) // 2
            elif filtering == 4:
                estimate = left + above - upper_left
                distances = abs(estimate - left), abs(estimate - above), abs(estimate - upper_left)
                predictor = (left, above, upper_left)[distances.index(min(distances))]
            else:
                predictor = 0
            row[x] = (row[x] + predictor) & 255
        values = ([component for value in row for component in (value >> 4, value & 15)][:width]
                  if bits == 4 else list(row))
        if any(value >= min(16, len(palette)) for value in values):
            raise ResourceError("PNG uses more than the first 16 palette colors")
        pixels.append(values)
        previous = row
    return pixels, palette[:16]
