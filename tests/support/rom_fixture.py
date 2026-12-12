"""Reconstruct verified test fixtures without keeping full ROM copies."""
import hashlib
import json
from pathlib import Path
import zlib

from gba_tool.patches import apply_bps


FIXTURES = Path(__file__).resolve().parents[1] / 'fixtures'


def load(source, name):
    metadata = json.loads((FIXTURES / (name + '.json')).read_bytes())
    patch = zlib.decompress((FIXTURES / (name + '.bps.z')).read_bytes())
    payload = apply_bps(source, patch)
    if hashlib.sha256(payload).hexdigest() != metadata['candidate_sha256']:
        raise ValueError(f'Test fixture fingerprint differs: {name}')
    return payload, metadata
