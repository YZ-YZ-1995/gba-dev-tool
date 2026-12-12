"""Import verified WAV audio into unused native cry slots without replacing old samples."""

import hashlib
import io
import math
from pathlib import Path
import struct
import wave

from .cry_codec import encode_bdpcm
from .cries import (MAX_SAMPLES, REVERSE_DISPATCH_LITERAL, REVERSE_DISPATCH_TARGET,
                    TONE_TABLES, bdpcm_size)
from .resources import ResourceError
from .rom import GBA_BASE
from .rom_profiles import VERIFIED_SHA256


FIRST_SPECIES, FIRST_CRY, IMPORT_COUNT = 1200, 388, 120
SAMPLE_RATE = 10512
MAGIC = b"GBA-CRY1"
METADATA = struct.Struct("<8s32s32sIIII")
MAX_WAV_BYTES = MAX_SAMPLES * 2 + 65536
EVIDENCE = (
    (0xA359A, "381cc9f7b8ff00490847fb782509"),
    (0x12578FA, "494600f0ccfc12490847"),
    (0x1258298, "002906d1044b1b6842001018800018187047024b1b68f7e7"),
    (0xA35DC, "20bdf408"),
    (0xA35EC, "e084f408"),
    (REVERSE_DISPATCH_LITERAL, "24ef6908"),
)


def _wav_pcm(path, expected_sha256):
    path = Path(path)
    if path.suffix.lower() != ".wav":
        raise ResourceError("Cry import requires a WAV file")
    with path.open("rb") as source:
        raw = source.read(MAX_WAV_BYTES + 1)
    if len(raw) > MAX_WAV_BYTES:
        raise ResourceError("Cry WAV exceeds the bounded input size")
    digest = hashlib.sha256(raw).hexdigest()
    if expected_sha256 is not None and digest != expected_sha256:
        raise ResourceError("Cry WAV SHA-256 differs from the pinned source")
    try:
        with wave.open(io.BytesIO(raw), "rb") as audio:
            channels, width, rate, count, compression, _ = audio.getparams()
            if (channels != 1 or width not in (1, 2) or compression != "NONE"
                    or not 8000 <= rate <= 96000 or not 1 <= count <= MAX_SAMPLES):
                raise ResourceError("Cry WAV must be bounded, uncompressed mono 8/16-bit PCM")
            frames = audio.readframes(count)
            if len(frames) != count * width:
                raise ResourceError("Cry WAV PCM is truncated")
    except (wave.Error, EOFError) as error:
        raise ResourceError(f"Invalid cry WAV: {error}") from error
    if rate == SAMPLE_RATE and width == 1:
        pcm = bytes(value ^ 128 for value in frames)
    else:
        try:
            import numpy as np
            from scipy.signal import resample_poly
        except ImportError as error:
            raise ResourceError("Cry sample conversion requires the installed NumPy/SciPy runtime") from error
        values = (np.frombuffer(frames, dtype=np.uint8).astype(np.float64) - 128 if width == 1
                  else np.frombuffer(frames, dtype="<i2").astype(np.float64) / 256)
        if rate != SAMPLE_RATE:
            divisor = math.gcd(rate, SAMPLE_RATE)
            values = resample_poly(values, SAMPLE_RATE // divisor, rate // divisor)
        pcm = np.clip(np.rint(values), -128, 127).astype(np.int8).tobytes()
    if not 1 <= len(pcm) <= MAX_SAMPLES:
        raise ResourceError("Resampled cry length exceeds the native sample bound")
    return pcm, digest, rate, count, width


class CryImporter:
    def __init__(self, manager):
        self.manager, self.rom = manager, manager.rom
        if self.rom.sha256 != VERIFIED_SHA256:
            raise ResourceError("Cry sample import requires the verified UE55 source ROM")
        source = self.rom.source
        for at, expected in EVIDENCE:
            raw = bytes.fromhex(expected)
            if source[at:at + len(raw)] != raw:
                raise ResourceError(f"Native cry import evidence differs at 0x{at:X}")
        for table, reference in zip(TONE_TABLES, (0xA35EC, 0xA35DC)):
            pointer = struct.pack("<I", GBA_BASE + table)
            if source.find(pointer) != reference or source.find(pointer, reference + 1) != -1:
                raise ResourceError("Cry tone table does not have its sole reviewed native reference")
            template = source[table + 12:table + 24]
            if any(source[table + index * 12:table + (index + 1) * 12] != template
                   for index in range(FIRST_CRY, FIRST_CRY + IMPORT_COUNT)):
                raise ResourceError("Reserved new cry slots differ from the reviewed unused descriptors")
        if manager._original_ids.intersection(range(FIRST_CRY, FIRST_CRY + IMPORT_COUNT)):
            raise ResourceError("A new cry slot is used by an original species")
        if not self.rom._writable(REVERSE_DISPATCH_LITERAL, REVERSE_DISPATCH_LITERAL + 4):
            self.rom.authorize(REVERSE_DISPATCH_LITERAL, REVERSE_DISPATCH_LITERAL + 4,
                               "UE55 verified native reverse cry table dispatch")

    @staticmethod
    def owns_slot(index):
        return FIRST_CRY <= index < FIRST_CRY + IMPORT_COUNT

    def wave_info(self, offset, payload):
        size = 16 + len(payload)
        end = offset + size + METADATA.size
        if offset % 4 or (offset, end) not in self.rom.allocations:
            raise ResourceError("Imported cry needs one complete aligned sample/provenance allocation")
        magic, source_hash, payload_hash, species, rate, count, width = METADATA.unpack(
            self.rom.read(offset + size, METADATA.size))
        if (magic != MAGIC or source_hash == bytes(32)
                or payload_hash != hashlib.sha256(payload).digest()
                or not FIRST_SPECIES <= species < FIRST_SPECIES + IMPORT_COUNT
                or not 8000 <= rate <= 96000 or not 1 <= count <= MAX_SAMPLES or width not in (1, 2)):
            raise ResourceError("Imported cry sample hash or source provenance is invalid")
        return {"imported": True, "source_wav_sha256": source_hash.hex(), "source_sample_rate": rate,
                "source_sample_count": count, "source_sample_width": width,
                "source_species": species, "allocation_end": end}

    def read_slot(self, index):
        if not self.owns_slot(index):
            raise ResourceError("Cry ID is outside the reviewed import slots")
        pointer = None
        for table in TONE_TABLES:
            raw = self.rom.read(table + index * 12, 12)
            template = self.rom.source[table + 12:table + 24]
            if raw[:4] != template[:4] or raw[8:] != template[8:]:
                raise ResourceError("Imported cry tone format differs from the native descriptor")
            at = struct.unpack_from("<I", raw, 4)[0] - GBA_BASE
            if pointer is not None and at != pointer:
                raise ResourceError("Imported normal and reverse cries use different samples")
            pointer = at
        header = self.rom.read(pointer, 16)
        kind, status, frequency, loop, last = struct.unpack("<HHIII", header)
        if (kind, status, frequency, loop) != (1, 0, SAMPLE_RATE * 1024, 0):
            raise ResourceError("Imported cry header differs from the native BDPCM format")
        payload = self.rom.read(pointer + 16, bdpcm_size(last + 1))
        info = self.wave_info(pointer, payload)
        if info["source_species"] != FIRST_SPECIES + index - FIRST_CRY:
            raise ResourceError("Imported cry provenance belongs to another species slot")
        expected_count = (info["source_sample_count"] * SAMPLE_RATE + info["source_sample_rate"] - 1) \
            // info["source_sample_rate"]
        if last + 1 != expected_count:
            raise ResourceError("Imported cry length differs from its source resampling ratio")
        return {**info, "wave_offset": pointer, "sample_rate": SAMPLE_RATE,
                "sample_count": last + 1, "compressed_size": len(payload), "cry_id": index}

    def import_wav(self, species, path, expected_sha256=None):
        self.manager._check_species(species)
        if not FIRST_SPECIES <= species < FIRST_SPECIES + IMPORT_COUNT:
            raise ResourceError("Sample import is limited to the 120 reviewed new species slots")
        index = FIRST_CRY + species - FIRST_SPECIES
        normal, reverse = [self.rom.read(table + index * 12, 12) for table in TONE_TABLES]
        changed = any(raw != self.rom.source[table + index * 12:table + (index + 1) * 12]
                      for table, raw in zip(TONE_TABLES, (normal, reverse)))
        previous = self.read_slot(index) if changed else None
        shared = [other for other in range(1, self.manager._species_count())
                  if other != species and self.manager._cry_id(other) == index]
        if shared:
            raise ResourceError("Imported cry slot is shared; replacing it would change other species")
        pcm, digest, rate, count, width = _wav_pcm(path, expected_sha256)
        if previous is not None and previous["source_wav_sha256"] == digest \
                and self.manager._cry_id(species) == index:
            return {"changed": False, "species": species, **previous}
        dispatch = struct.unpack("<I", self.rom.read(REVERSE_DISPATCH_LITERAL, 4))[0]
        original_dispatch = struct.unpack_from("<I", self.rom.source, REVERSE_DISPATCH_LITERAL)[0]
        if dispatch not in (original_dispatch, REVERSE_DISPATCH_TARGET):
            raise ResourceError("Reverse cry dispatch differs from the reviewed source or repair")
        payload = encode_bdpcm(pcm)
        raw = (struct.pack("<HHIII", 1, 0, SAMPLE_RATE * 1024, 0, len(pcm) - 1) + payload
               + METADATA.pack(MAGIC, bytes.fromhex(digest), hashlib.sha256(payload).digest(),
                               species, rate, count, width))
        with self.rom.transaction(f"Import source WAV cry for species {species}"):
            if previous is not None:
                self.rom.release(previous["wave_offset"], previous["allocation_end"])
            at = self.rom.allocate(len(raw))
            self.rom.write(at, raw)
            for table in TONE_TABLES:
                tone = bytearray(self.rom.source[table + 12:table + 24])
                struct.pack_into("<I", tone, 4, GBA_BASE + at)
                self.rom.write(table + index * 12, tone)
            self.rom.write(self.manager._mapping_at(species), struct.pack("<H", index))
            self.rom.write(REVERSE_DISPATCH_LITERAL, struct.pack("<I", REVERSE_DISPATCH_TARGET))
            result = self.read_slot(index)
        return {"changed": True, "species": species, "source_path": str(Path(path).resolve()), **result}

    def validate(self):
        issues = []
        for index in range(FIRST_CRY, FIRST_CRY + IMPORT_COUNT):
            if all(self.rom.read(table + index * 12, 12)
                   == self.rom.source[table + index * 12:table + (index + 1) * 12]
                   for table in TONE_TABLES):
                continue
            try:
                self.read_slot(index)
            except (ResourceError, ValueError, struct.error) as error:
                issues.append({"severity": "error", "message": f"Imported cry {index}: {error}"})
        return issues
