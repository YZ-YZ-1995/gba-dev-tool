"""Fingerprint-locked cry mapping and bounded M4A sample decoding.

Native mapping and dispatch notes are in docs/rom-internals.md. Samples
remain read-only. Imported audio uses dedicated new cry slots and allocations.
"""

from pathlib import Path
import struct
import wave

from .resources import ResourceError
from .rom import GBA_BASE, RomError


VERIFIED_SHA256 = "54fcca2edaeb359867d7bd3fc5bd88687e84ea069488be1b0a011bb3eefae6cc"
SPECIES_COUNT = 1200
TONE_COUNT = 1200
TONE_TABLES = (0xF484E0, 0xF4BD20)
SPECIAL_MAPPING = 0x32A920
LATER_MAPPING = 0xF4FA10
LATER_MAPPING_REFERENCE = 0x6D534
RESERVED_SPECIES = (0, 412, 1199)
REVERSE_DISPATCH_LITERAL = 0x12582B4
REVERSE_DISPATCH_TARGET = 0x080A35DC
DELTA = (0, 1, 4, 9, 16, 25, 36, 49, -64, -49, -36, -25, -16, -9, -4, -1)
MAX_SAMPLES = 0x100000


def bdpcm_size(sample_count):
    """Return the exact byte count of 64-sample/33-byte BDPCM blocks."""
    if type(sample_count) is not int or not 1 <= sample_count <= MAX_SAMPLES:
        raise ResourceError("Cry sample count is outside the supported 1..1048576 range")
    blocks, tail = divmod(sample_count, 64)
    return blocks * 33 + (0 if not tail else 1 if tail == 1 else (tail + 3) // 2)


def decode_bdpcm(data, sample_count):
    """Decode signed 8-bit M4A BDPCM, with modular rather than clipped deltas."""
    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise ResourceError("BDPCM input must be bytes")
    data = bytes(data)
    if len(data) != bdpcm_size(sample_count):
        raise ResourceError("BDPCM byte count does not match the sample count")
    result = bytearray()
    cursor = 0
    while len(result) < sample_count:
        count = min(64, sample_count - len(result))
        base = data[cursor]
        result.append(base)
        if count > 1:
            base = (base + DELTA[data[cursor + 1] & 15]) & 255
            result.append(base)
        for index in range(2, count):
            value = data[cursor + 2 + (index - 2) // 2]
            nibble = value >> 4 if index % 2 == 0 else value & 15
            base = (base + DELTA[nibble]) & 255
            result.append(base)
        cursor += bdpcm_size(count)
    return bytes(result)


class CryManager:
    def __init__(self, rom, adapter):
        if (getattr(adapter, "id", None) != "ultimate-emerald-55"
                or getattr(adapter, "rom", None) is not rom or rom.sha256 != VERIFIED_SHA256):
            raise ResourceError("Cry editing requires the verified Ultimate Emerald 5.5 source ROM")
        self.rom = rom
        self.adapter = adapter
        for reverse, table in enumerate(TONE_TABLES):
            rom.authorize(table, table + TONE_COUNT * 12, f"UE55 cry tone:{reverse}")
        rom.authorize(SPECIAL_MAPPING, SPECIAL_MAPPING + 25 * 2, "UE55 cry mapping:252..276")
        rom.authorize(LATER_MAPPING, LATER_MAPPING + (SPECIES_COUNT - 277) * 2,
                      "UE55 cry mapping:277..1199")
        self._original_ids = {self._cry_id(species, source=True) for species in range(1, SPECIES_COUNT)}
        self._original_tones = [
            {rom.source[table + index * 12:table + (index + 1) * 12] for index in self._original_ids}
            for table in TONE_TABLES
        ]
        self._dynamic_mapping = (len(rom.source) >= LATER_MAPPING_REFERENCE + 4
                                 and struct.unpack_from("<I", rom.source, LATER_MAPPING_REFERENCE)[0]
                                 == GBA_BASE + LATER_MAPPING)
        self.imports = None
        from .rom_profiles import VERIFIED_SHA256 as native_fingerprint
        if rom.sha256 == native_fingerprint:
            from .cry_import import CryImporter
            self.imports = CryImporter(self)

    def _species_count(self):
        count = getattr(self.adapter, "species_count", SPECIES_COUNT)
        from .capacity import MAX_NEW_IDS, new_id_count
        from .native_next103_species import grown_layout
        if (type(count) is not int or count < SPECIES_COUNT
                or (count > SPECIES_COUNT + MAX_NEW_IDS["species"] and grown_layout(self.rom) is None)
                or (count > SPECIES_COUNT + 1
                    and count != SPECIES_COUNT + new_id_count(self.rom, "species"))):
            raise ResourceError("Cry species count has no verified layout")
        return count

    def _check_species(self, species):
        if type(species) is not int or not 1 <= species < self._species_count():
            raise ResourceError(f"Cry species ID must be in 1..{self._species_count() - 1}")

    def _mapping_at(self, species, source=False):
        if species <= 251:
            return None
        if species <= 276:
            return SPECIAL_MAPPING + (species - 252) * 2
        base = (LATER_MAPPING if source or not self._dynamic_mapping
                else self.rom.pointer(LATER_MAPPING_REFERENCE))
        from .native_next103_species import CRY_MAPPING_BIAS, FIRST_ID, grown_layout
        if not source and species >= FIRST_ID and grown_layout(self.rom) is not None:
            return base + (species - CRY_MAPPING_BIAS) * 2
        return base + (species - 277) * 2

    def _cry_id(self, species, source=False):
        at = self._mapping_at(species, source=source)
        if at is None:
            return species - 1
        data = self.rom.source[at:at + 2] if source else self.rom.read(at, 2)
        index = int.from_bytes(data, "little")
        if index >= TONE_COUNT:
            raise ResourceError(f"Species {species} cry index {index} exceeds the verified table")
        return index

    def _tone(self, cry_id, reverse=False):
        if type(reverse) is not bool:
            raise ResourceError("Reverse must be a boolean")
        at = TONE_TABLES[int(reverse)] + cry_id * 12
        raw = self.rom.read(at, 12)
        if raw not in self._original_tones[int(reverse)]:
            if self.imports is None or not self.imports.owns_slot(cry_id):
                raise ResourceError("Cry tone is not an existing verified source descriptor")
            self.imports.read_slot(cry_id)
        return at, raw

    def _wave(self, raw):
        offset = struct.unpack_from("<I", raw, 4)[0] - GBA_BASE
        header = self.rom.read(offset, 16)
        kind, status, frequency, loop_start, last_sample = struct.unpack("<HHIII", header)
        sample_count = last_sample + 1
        if kind != 1 or status != 0 or loop_start != 0 or frequency != 10764288:
            raise ResourceError("Cry sample header differs from the verified non-looping BDPCM format")
        size = bdpcm_size(sample_count)
        payload = self.rom.read(offset + 16, size)
        imported = {}
        if self.rom.read(offset, size + 16) != self.rom.source[offset:offset + size + 16]:
            if self.imports is None:
                raise ResourceError("Cry sample data is read-only and differs from the source")
            imported = self.imports.wave_info(offset, payload)
        return {"wave_offset": offset, "encoding": "M4A BDPCM", "sample_rate": frequency // 1024,
                "sample_count": sample_count, "compressed_size": size, "loop_start": loop_start,
                **imported}, payload

    def read(self, species, reverse=False):
        """Describe the sample actually selected by the verified native cry path."""
        self._check_species(species)
        cry_id = self._cry_id(species)
        at, raw = self._tone(cry_id, reverse)
        info, _ = self._wave(raw)
        shared = [other for other in range(1, self._species_count())
                  if other != species and self._cry_id(other) == cry_id]
        return {"species": species, "cry_id": cry_id, "reverse": reverse,
                "tone_offset": at, "mapping_offset": self._mapping_at(species),
                "tone_type": raw[0], "key": raw[1], "adsr": list(raw[8:12]),
                "shared_species": shared, "shared_count": len(shared),
                "reverse_dispatch_valid": int.from_bytes(self.rom.read(REVERSE_DISPATCH_LITERAL, 4), "little") == REVERSE_DISPATCH_TARGET,
                "editable": species not in RESERVED_SPECIES and (species > 251 or not shared), **info}

    def list_cries(self):
        return [self.read(species) for species in range(1, self._species_count())]

    @property
    def sample_ranges(self):
        """Known source sample bytes must never appear as free-space candidates."""
        spans = set()
        for raw in self._original_tones[0] | self._original_tones[1]:
            info, _ = self._wave(raw)
            start = info["wave_offset"]
            spans.add((start, start + 16 + info["compressed_size"]))
        return sorted(spans)

    def export_wav(self, species, path, reverse=False):
        """Export the unprocessed sample at its base rate, without battle effects."""
        info = self.read(species, reverse)
        _, raw = self._tone(info["cry_id"], reverse)
        _, payload = self._wave(raw)
        pcm = decode_bdpcm(payload, info["sample_count"])
        if reverse:
            pcm = pcm[::-1]
        path = Path(path)
        if path.suffix.lower() != ".wav":
            raise ResourceError("Cry export needs a .wav destination")
        if path.exists():
            raise ResourceError("Export destination already exists; choose a new file")
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as target:
            with wave.open(target, "wb") as wav:
                wav.setparams((1, 1, info["sample_rate"], len(pcm), "NONE", "not compressed"))
                wav.writeframes(bytes(value ^ 128 for value in pcm))
        return {"path": str(path.resolve()), "bytes": path.stat().st_size,
                "sample_count": len(pcm), "sample_rate": info["sample_rate"]}

    def copy_cry(self, source_species, target_species):
        """Reuse an existing cry for one species; never alter another species' cry."""
        source = self.read(source_species)
        target = self.read(target_species)
        if source["cry_id"] not in self._original_ids:
            raise ResourceError("Imported audio must be imported separately for each new species")
        if target_species in RESERVED_SPECIES:
            raise ResourceError("Reserved species cries cannot be modified")
        if not target["editable"]:
            raise ResourceError("Direct cry slot is shared; copying would change other species: "
                                + ", ".join(map(str, target["shared_species"])))
        source_tones = [self._tone(source["cry_id"], reverse)[1] for reverse in (False, True)]
        target_tones = [self._tone(target["cry_id"], reverse)[1] for reverse in (False, True)]
        if source_tones == target_tones:
            return {"changed": False, "species": target_species, "cry_id": target["cry_id"]}
        label = f"Copy cry {source_species} to species {target_species}"
        with self.rom.transaction(label):
            at = target["mapping_offset"]
            if at is not None:
                self.rom.write(at, struct.pack("<H", source["cry_id"]), label)
            else:
                for reverse, raw in enumerate(source_tones):
                    self.rom.write(TONE_TABLES[reverse] + target["cry_id"] * 12, raw, label)
        return {"changed": True, "species": target_species, "cry_id": self._cry_id(target_species)}

    def import_wav(self, species, path, expected_sha256=None):
        """Install a source WAV in one new species' dedicated native cry slot."""
        if self.imports is None:
            raise ResourceError("Cry sample import requires the verified native ROM layout")
        return self.imports.import_wav(species, path, expected_sha256)

    def validate(self):
        """Reject forged mapping indices, new tone formats and sample modifications."""
        issues = []
        dispatch = self.rom.read(REVERSE_DISPATCH_LITERAL, 4)
        if int.from_bytes(dispatch, "little") != REVERSE_DISPATCH_TARGET:
            issues.append({"severity": "warning" if dispatch == self.rom.source[REVERSE_DISPATCH_LITERAL:REVERSE_DISPATCH_LITERAL + 4] else "error",
                           "message": "Source reverse cry hook points to FF bytes; reverse WAV is an offline sample preview, not verified game playback"})
        for species in range(1, self._species_count()):
            try:
                index = self._cry_id(species)
                if index not in self._original_ids:
                    if species < SPECIES_COUNT or self.imports is None or not self.imports.owns_slot(index):
                        raise ResourceError("cry mapping points to an unverified source cry index")
                    self.imports.read_slot(index)
                if species in RESERVED_SPECIES and index != self._cry_id(species, source=True):
                    raise ResourceError("reserved species cry mapping was modified")
            except (ResourceError, RomError) as error:
                issues.append({"severity": "error", "message": f"Species {species} cry: {error}"})
        for reverse, table in enumerate(TONE_TABLES):
            for index in range(TONE_COUNT):
                at = table + index * 12
                raw = self.rom.read(at, 12)
                if raw == self.rom.source[at:at + 12]:
                    continue
                if self.imports is not None and self.imports.owns_slot(index):
                    continue
                if index not in self._original_ids or raw not in self._original_tones[reverse]:
                    issues.append({"severity": "error", "message": f"Cry {index}: unsupported tone descriptor"})
                if any(self._cry_id(species, source=True) == index
                       for species in RESERVED_SPECIES if species):
                    issues.append({"severity": "error", "message": f"Cry {index}: reserved species tone was modified"})
        checked = set()
        for table in TONE_TABLES:
            for index in self._original_ids:
                raw = self.rom.source[table + index * 12:table + (index + 1) * 12]
                pointer = raw[4:8]
                if pointer in checked:
                    continue
                checked.add(pointer)
                try:
                    self._wave(raw)
                except (ResourceError, RomError) as error:
                    issues.append({"severity": "error", "message": f"Cry {index} sample: {error}"})
        if self.imports is not None:
            issues += self.imports.validate()
        return issues
