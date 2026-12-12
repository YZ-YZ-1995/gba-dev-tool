"""In-memory IPS/BPS patching; callers own backups and file persistence.

References: byuu's BPS specification and Alcaro/Flips' IPS implementation.
https://floating.muncher.se/byuu/bps/bps_spec.html
https://github.com/Alcaro/Flips/blob/master/libips.cpp
"""

from struct import pack, unpack
from zlib import crc32


MAX_ROM_SIZE = 32 * 1024 * 1024
MAX_PATCH_SIZE = 64 * 1024 * 1024
_IPS_LIMIT = 1 << 24
_IPS_EOF = 0x454F46


class PatchError(ValueError):
    """A patch is invalid, unsupported, corrupt, or for another source."""


def _check_bytes(value: bytes, name: str, limit: int) -> None:
    if not isinstance(value, bytes):
        raise PatchError(f"{name} must be bytes")
    if len(value) > limit:
        raise PatchError(f"{name} exceeds the supported {limit}-byte limit")


def _runs(source: bytes, target: bytes):
    """Yield equal/different runs at matching source and target offsets."""
    offset = 0
    while offset < len(target):
        start = offset
        equal = offset < len(source) and source[offset] == target[offset]
        while offset < len(target):
            # Skip unchanged blocks without a Python iteration per ROM byte.
            if equal and source[offset:offset + 4096] == target[offset:offset + 4096]:
                offset = min(offset + 4096, len(target))
                continue
            if (offset < len(source) and source[offset] == target[offset]) != equal:
                break
            offset += 1
        yield start, offset, equal


def create_ips(source: bytes, target: bytes) -> bytes:
    """Create classic IPS, including the optional 24-bit truncation footer.

    Unchanged data above 16 MiB is preserved. Edits above that boundary and
    truncation to a size >=16 MiB require BPS for portable compatibility.
    """
    _check_bytes(source, "source", MAX_ROM_SIZE)
    _check_bytes(target, "target", MAX_ROM_SIZE)
    if len(target) < len(source) and len(target) >= _IPS_LIMIT:
        raise PatchError("IPS cannot encode this truncation; use BPS")
    patch = bytearray(b"PATCH")
    for start, end, equal in _runs(source, target):
        if equal:
            continue
        if end > _IPS_LIMIT:
            raise PatchError("IPS edits must stay below 16 MiB; use BPS")
        while start < end:
            # An offset spelling EOF would terminate the record stream early.
            if start == _IPS_EOF:
                start -= 1
            stop = min(start + 0xFFFF, end)
            data = target[start:stop]
            patch.extend(start.to_bytes(3, "big"))
            patch.extend(len(data).to_bytes(2, "big"))
            patch.extend(data)
            start = stop
    patch.extend(b"EOF")
    if len(target) < len(source):
        patch.extend(len(target).to_bytes(3, "big"))
    return bytes(patch)


def apply_ips(source: bytes, patch: bytes) -> bytes:
    """Apply classic IPS, validating records before returning any output.

    IPS has no source checksum: callers must identify the correct base ROM.
    """
    _check_bytes(source, "source", MAX_ROM_SIZE)
    _check_bytes(patch, "patch", MAX_PATCH_SIZE)
    if not patch.startswith(b"PATCH"):
        raise PatchError("Invalid IPS header")
    output = bytearray(source)
    position = 5
    while True:
        if position + 3 > len(patch):
            raise PatchError("Truncated IPS offset or missing EOF")
        marker = patch[position:position + 3]
        position += 3
        if marker == b"EOF":
            remaining = len(patch) - position
            if remaining not in (0, 3):
                raise PatchError("Invalid IPS trailing data")
            if remaining:
                size = int.from_bytes(patch[position:], "big")
                del output[size:]
            return bytes(output)
        offset = int.from_bytes(marker, "big")
        if position + 2 > len(patch):
            raise PatchError("Truncated IPS record length")
        length = int.from_bytes(patch[position:position + 2], "big")
        position += 2
        if length:
            if position + length > len(patch):
                raise PatchError("Truncated IPS data")
            data = patch[position:position + length]
            position += length
        else:
            if position + 3 > len(patch):
                raise PatchError("Truncated IPS RLE record")
            length = int.from_bytes(patch[position:position + 2], "big")
            if not length:
                raise PatchError("IPS RLE length must be positive")
            data = patch[position + 2:position + 3] * length
            position += 3
        end = offset + length
        if end > _IPS_LIMIT:
            raise PatchError("IPS record exceeds the portable 16 MiB range; use BPS")
        if end > len(output):
            output.extend(b"\0" * (end - len(output)))
        output[offset:end] = data


def _encode_number(value: int) -> bytes:
    result = bytearray()
    while True:
        low = value & 0x7F
        value >>= 7
        if not value:
            result.append(low | 0x80)
            return bytes(result)
        result.append(low)
        value -= 1


def _decode_number(patch: bytes, position: int, limit: int) -> tuple[int, int]:
    value, shift = 0, 1
    for _ in range(10):
        if position >= limit:
            raise PatchError("Truncated BPS variable-length integer")
        byte = patch[position]
        position += 1
        value += (byte & 0x7F) * shift
        if value > 0xFFFFFFFFFFFFFFFF:
            raise PatchError("BPS integer exceeds 64 bits")
        if byte & 0x80:
            return value, position
        shift <<= 7
        value += shift
    raise PatchError("BPS variable-length integer is too long")


def create_bps(source: bytes, target: bytes, metadata: bytes = b"") -> bytes:
    """Create a CRC-protected BPS1 patch using SourceRead and TargetRead."""
    _check_bytes(source, "source", MAX_ROM_SIZE)
    _check_bytes(target, "target", MAX_ROM_SIZE)
    _check_bytes(metadata, "metadata", 1024 * 1024)
    patch = bytearray(b"BPS1")
    patch.extend(_encode_number(len(source)))
    patch.extend(_encode_number(len(target)))
    patch.extend(_encode_number(len(metadata)))
    patch.extend(metadata)
    # shortcut: linear diffs omit dictionary compression; upgrade for smaller patches.
    for start, end, equal in _runs(source, target):
        patch.extend(_encode_number(((end - start - 1) << 2) | (0 if equal else 1)))
        if not equal:
            patch.extend(target[start:end])
    patch.extend(pack("<II", crc32(source), crc32(target)))
    patch.extend(pack("<I", crc32(patch)))
    return bytes(patch)


def read_bps_metadata(patch: bytes) -> bytes:
    """Read bounded metadata; apply_bps separately validates the source and actions."""
    _check_bytes(patch, "patch", MAX_PATCH_SIZE)
    if len(patch) < 19 or not patch.startswith(b"BPS1") or crc32(patch[:-4]) != unpack("<I", patch[-4:])[0]:
        raise PatchError("Invalid BPS header or CRC32")
    limit = len(patch) - 12
    _, position = _decode_number(patch, 4, limit)
    _, position = _decode_number(patch, position, limit)
    size, position = _decode_number(patch, position, limit)
    if size > 1024 * 1024 or size > limit - position:
        raise PatchError("BPS metadata is truncated or exceeds 1 MiB")
    return patch[position:position + size]


def apply_bps(source: bytes, patch: bytes) -> bytes:
    """Apply BPS1, including SourceCopy/overlapping TargetCopy and all CRCs."""
    _check_bytes(source, "source", MAX_ROM_SIZE)
    _check_bytes(patch, "patch", MAX_PATCH_SIZE)
    if len(patch) < 19 or not patch.startswith(b"BPS1"):
        raise PatchError("Invalid or truncated BPS header")
    source_crc, target_crc, patch_crc = unpack("<III", patch[-12:])
    if crc32(patch[:-4]) != patch_crc:
        raise PatchError("BPS patch CRC32 mismatch")
    if crc32(source) != source_crc:
        raise PatchError("BPS source CRC32 mismatch: wrong base ROM")
    limit = len(patch) - 12
    source_size, position = _decode_number(patch, 4, limit)
    target_size, position = _decode_number(patch, position, limit)
    metadata_size, position = _decode_number(patch, position, limit)
    if source_size != len(source):
        raise PatchError("BPS source size mismatch")
    if target_size > MAX_ROM_SIZE:
        raise PatchError("BPS target exceeds the 32 MiB GBA ROM limit")
    if metadata_size > limit - position:
        raise PatchError("Truncated BPS metadata")
    position += metadata_size
    output = bytearray()
    source_relative = target_relative = 0
    while position < limit:
        action, position = _decode_number(patch, position, limit)
        command, length = action & 3, (action >> 2) + 1
        if length > target_size - len(output):
            raise PatchError("BPS action exceeds declared target size")
        if command == 0:
            offset = len(output)
            if offset + length > len(source):
                raise PatchError("BPS SourceRead exceeds source")
            output.extend(source[offset:offset + length])
        elif command == 1:
            if length > limit - position:
                raise PatchError("Truncated BPS TargetRead")
            output.extend(patch[position:position + length])
            position += length
        else:
            encoded, position = _decode_number(patch, position, limit)
            delta = -(encoded >> 1) if encoded & 1 else encoded >> 1
            if command == 2:
                source_relative += delta
                if source_relative < 0 or source_relative + length > len(source):
                    raise PatchError("BPS SourceCopy exceeds source")
                output.extend(source[source_relative:source_relative + length])
                source_relative += length
            else:
                target_relative += delta
                if target_relative < 0 or target_relative >= len(output):
                    raise PatchError("BPS TargetCopy references unwritten data")
                available = len(output) - target_relative
                pattern = output[target_relative:target_relative + min(length, available)]
                output.extend((pattern * ((length + len(pattern) - 1) // len(pattern)))[:length])
                target_relative += length
    if len(output) != target_size:
        raise PatchError("BPS output size does not match declared target size")
    if crc32(output) != target_crc:
        raise PatchError("BPS target CRC32 mismatch")
    return bytes(output)
