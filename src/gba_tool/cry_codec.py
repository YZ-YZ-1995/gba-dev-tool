"""Encode signed PCM samples in the BDPCM format used by the audited ROM."""

from .cries import DELTA, bdpcm_size
from .resources import ResourceError


def encode_bdpcm(pcm):
    """Encode signed 8-bit PCM in independent 64-sample blocks.

    BDPCM is lossy; each delta is the nearest representable signed sample.
    Each block starts from an exact sample, preventing error accumulation.
    """
    if not isinstance(pcm, (bytes, bytearray, memoryview)):
        raise ResourceError("PCM input must be bytes")
    pcm = bytes(pcm)
    size = bdpcm_size(len(pcm))
    result = bytearray()
    for start in range(0, len(pcm), 64):
        block = pcm[start:start + 64]
        level = block[0] if block[0] < 128 else block[0] - 256
        result.append(block[0])
        deltas = []
        for value in block[1:]:
            target = value if value < 128 else value - 256
            index = min((i for i, delta in enumerate(DELTA) if -128 <= level + delta <= 127),
                        key=lambda i: abs(target - (level + DELTA[i])))
            level += DELTA[index]
            deltas.append(index)
        if deltas:
            result.append(deltas[0])
            for at in range(1, len(deltas), 2):
                result.append(deltas[at] << 4 | (deltas[at + 1] if at + 1 < len(deltas) else 0))
    if len(result) != size:
        raise ResourceError("BDPCM encoder produced an unexpected block length")
    return bytes(result)
