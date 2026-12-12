"""Read-only prototype; mirror-reference uncertainty blocks sprite reuse."""
import hashlib
from pathlib import Path

from .learnset_recovery import _words_into
from .resources import _decode_lz77
from .rom import RomError
from .rom_profiles import VERIFIED_SHA256

START, TAIL, END = 0x15ABE84, 0x15AC574, 0x15AC675
SPECIES = 234
PACKED_SHA = 'bcc469f64d0a9693e05249aad87a9be6c377e732bdb4d144a41848917bd38f89'
SOURCE_SHA = '49caf39ef83bf69ee3857d2c34d96b6b1e6e76f6acd485887d69004536701d45'
DECODED_SHA = 'efd775addba3f3595da32bd570e29263c026a29551e3e17f4cef0bbf4ce25ea9'


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _packed():
    return (Path(__file__).parent / 'data' / 'recompressed_species234_front.lz').read_bytes()


class RecompressedSpriteRecovery:
    def __init__(self, rom, adapter, resources, authorize):
        if rom.sha256 != VERIFIED_SHA256 or resources.rom is not rom:
            raise RomError('Sprite compression requires the verified source')
        self.rom, self.adapter, self.resources, self._authorize = rom, adapter, resources, authorize

    def prepare(self):
        source = self.rom.source
        original = self.resources._asset(SPECIES, 'front_sprite', source=True)
        packed = _packed()
        decoded, used = _decode_lz77(packed, 0x10000)
        spans = self.resources._source_intervals()
        if (original['offset'] != START or original['size'] != END - START
                or _sha(original['data']) != SOURCE_SHA or _sha(original['decoded']) != DECODED_SHA
                or len(packed) != TAIL - START or _sha(packed) != PACKED_SHA
                or used != len(packed) or decoded != original['decoded']
                or (START, END) not in spans
                or any(a < END and START < b and (a, b) != (START, END) for a, b in spans)
                or dict(_words_into(source, [(START, END)])) != {original['pointer_offset']: START}):
            raise RomError('Sprite compression ownership or byte identity differs')
        return {'owners': [(START, END)], 'bytes': END - TAIL}

    @property
    def active(self):
        return any(a <= TAIL and END <= b for a, b in self.rom.recycled_ranges)

    def apply(self):
        # shortcut: mirror-address reference at 0x12F494E is unclassified; enable only after its owner is proven.
        raise RomError('Sprite compression is blocked by an unclassified ROM mirror reference')

    def validate(self):
        if not self.active:
            return []
        try:
            self.prepare()
            if (self.rom.read(START, TAIL - START) != _packed()
                    or self.resources._asset(SPECIES, 'front_sprite')['decoded']
                    != self.resources._asset(SPECIES, 'front_sprite', source=True)['decoded']):
                raise RomError('Recompressed sprite differs from source')
        except (RomError, ValueError) as error:
            return [{'severity': 'error', 'message': str(error)}]
        return []
