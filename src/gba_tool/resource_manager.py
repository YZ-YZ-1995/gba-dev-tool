"""Verified Ultimate Emerald 5.5 sprite assets with copy-on-write replacement.

The exact ROM fingerprint and GFRomHeader pointer fields identify these tables.
No animation script, cry format, unused bytes or free-space arena is inferred.
"""

from pathlib import Path
import struct

from .resources import (
    ResourceError, decode_4bpp_tiles, encode_4bpp_tiles,
    decode_bgr555_palette, encode_bgr555_palette,
    decode_indexed_bmp, encode_indexed_bmp,
    decode_indexed_png, encode_indexed_png,
    _decode_lz77, lz77_compress,
)
from .rom import GBA_BASE, RomError


VERIFIED_SHA256 = "54fcca2edaeb359867d7bd3fc5bd88687e84ea069488be1b0a011bb3eefae6cc"
SPECIES_COUNT = 1200
TABLES = {
    "front_sprite": {"offset": 0xF20A20, "stride": 8, "compressed": True, "width": 64},
    "back_sprite": {"offset": 0xF22FA0, "stride": 8, "compressed": True, "width": 64},
    "normal_palette": {"offset": 0xF25520, "stride": 8, "compressed": True},
    "shiny_palette": {"offset": 0xF27AA0, "stride": 8, "compressed": True},
    "icon": {"offset": 0xF2A020, "stride": 4, "compressed": False, "width": 32, "size": 1024},
}
ICON_PALETTE_IDS = 0xF2B2E0
ICON_PALETTE_TABLE = 0x57C540
ICON_PALETTE_REFERENCES = (0x140, 0xD2F24, 0xD2F64, 0xD2F98, 0xD2FBC,
                           0xD2FEC, 0xD3010, 0xD307C, 0xD30D4)
ICON_PALETTE_NATIVE = {
    0xD2F04: "30b50024064de000401935f719fc601c0006040e052cf6d930bc01bc00470000",
    0xD2F9C: "30b50024064de0004019808835f750fc601c0006040e052cf5d930bc01bc0047",
    0xD304C: "70b50004040ca02c0ed8094e05253068211c2022cef76afc201c10300004040c0836013d002df2da70bc01bc0047",
}
MAX_ASSET_SIZE = 0x10000
LAYOUT_KEYS = {"front_sprite": "front", "back_sprite": "back", "normal_palette": "normal",
               "shiny_palette": "shiny", "icon": "icon"}


class ResourceManager:
    def __init__(self, rom, adapter):
        if (getattr(adapter, "id", None) != "ultimate-emerald-55"
                or getattr(adapter, "rom", None) is not rom or rom.sha256 != VERIFIED_SHA256):
            raise ResourceError("Resource editing requires the verified Ultimate Emerald 5.5 source ROM")
        self.rom = rom
        self.adapter = adapter
        self._source_spans = None
        self._source_asset_cache = {}
        for kind, table in TABLES.items():
            rom.authorize(table["offset"], table["offset"] + SPECIES_COUNT * table["stride"], f"resource table:{kind}")
        if SPECIES_COUNT == 1200:
            self._verify_icon_palette_native()
            for index in (3, 5):
                at = ICON_PALETTE_TABLE + index * 8
                rom.authorize(at, at + 4, "UE55 unused icon palette pointer")

    def _verify_icon_palette_native(self):
        source = self.rom.source
        needle = struct.pack("<I", GBA_BASE + ICON_PALETTE_TABLE)
        refs, at = [], 0
        while (at := source.find(needle, at)) >= 0:
            refs.append(at)
            at += 1
        if tuple(refs) != ICON_PALETTE_REFERENCES:
            raise ResourceError("Native icon palette references differ from reviewed source")
        for at, expected in ICON_PALETTE_NATIVE.items():
            if source[at:at + len(expected) // 2] != bytes.fromhex(expected):
                raise ResourceError("Native six-palette load/free dispatch differs")
        if any(index not in (0, 1, 2) for index in source[
                ICON_PALETTE_IDS:ICON_PALETTE_IDS + SPECIES_COUNT - 1]):
            raise ResourceError("Source species already reference reserved icon palettes")
        for index in range(6):
            pointer, tag, reserved = struct.unpack_from("<IHH", source, ICON_PALETTE_TABLE + index * 8)
            if (pointer != GBA_BASE + 0xDDE1F8 + index * 32 or tag != 0xDAC0 + index
                    or reserved != 0 or source.count(struct.pack("<I", pointer)) != (3 if index == 0 else 2 if index == 3 else 1)):
                raise ResourceError("Source icon palette descriptor ownership differs")

    def plan_icon_palette(self, index, decoded):
        """Only unused native slots 3/5 may receive a new owned palette."""
        if SPECIES_COUNT != 1200 or type(index) is not int or index not in (3, 5):
            raise ResourceError("Only verified unused native icon palette slots 3 and 5 can be installed")
        if not isinstance(decoded, bytes) or len(decoded) != 32:
            raise ResourceError("An icon palette must contain exactly 16 BGR555 colors")
        issues = self._validate_icon_palettes()
        if issues:
            raise ResourceError(issues[0]["message"])
        at = ICON_PALETTE_TABLE + index * 8
        offset = self.rom.pointer(at)
        changed = self.rom.read(offset, 32) != decoded
        palette_ids = self._layout_offset("icon_palette", ICON_PALETTE_IDS)
        references = [species for species, value in enumerate(
            self.rom.read(palette_ids, self._species_count())) if value == index]
        if changed and references:
            raise ResourceError(f"Icon palette {index} is already used by species {references}; "
                                "replacing it would change existing user icons")
        return {"index": index, "offset": offset, "changed": changed, "references": references}

    def install_icon_palette(self, index, decoded):
        plan = self.plan_icon_palette(index, decoded)
        if not plan["changed"]:
            return plan
        with self.rom.transaction(f"Install native icon palette {index}"):
            offset = plan["offset"]
            if (offset, offset + 32) not in self.rom.allocations:
                offset = self.rom.allocate(32, alignment=4)
                self.rom.write_pointer(ICON_PALETTE_TABLE + index * 8, offset)
            self.rom.write(offset, decoded)
        return {**plan, "offset": offset}

    def _validate_icon_palettes(self):
        issues = []
        for index in range(6):
            at = ICON_PALETTE_TABLE + index * 8
            before = self.rom.source[at:at + 8]
            after = self.rom.read(at, 8)
            try:
                if after[4:] != before[4:] or (index not in (3, 5) and after != before):
                    raise ResourceError("source descriptor tag, padding or protected pointer was modified")
                source_at = struct.unpack_from("<I", before)[0] - GBA_BASE
                if self.rom.read(source_at, 32) != self.rom.source[source_at:source_at + 32]:
                    raise ResourceError("original palette bytes were modified")
                offset = self.rom.pointer(at)
                self.rom.read(offset, 32)
                if after != before and (offset, offset + 32) not in self.rom.allocations:
                    raise ResourceError("replacement palette is not a complete owned 32-byte allocation")
            except (ResourceError, RomError) as error:
                issues.append({"severity": "error", "message": f"Icon palette {index}: {error}"})
        return issues

    def _check(self, species_id, kind=None):
        if type(species_id) is not int or not 1 <= species_id < self._species_count() or species_id == SPECIES_COUNT - 1:
            raise ResourceError("Species 0 is reserved and the last species has invalid source assets")
        if kind is not None and kind not in TABLES:
            raise ResourceError(f"Unsupported resource kind: {kind}")

    def _species_count(self):
        count = getattr(self.adapter, "species_count", SPECIES_COUNT)
        if SPECIES_COUNT != 1200:
            # Synthetic fixtures patch SPECIES_COUNT to a tiny table; keep their
            # original two-value contract intact.
            if type(count) is not int or count not in (SPECIES_COUNT, SPECIES_COUNT + 1):
                raise ResourceError("Species resource count has no verified layout")
        else:
            from .capacity import MAX_NEW_IDS, new_id_count
            from .native_next103_species import grown_layout
            old_maximum = SPECIES_COUNT + MAX_NEW_IDS["species"]
            if (type(count) is not int or count < SPECIES_COUNT
                    or (count > old_maximum and grown_layout(self.rom) is None)
                    or (count > SPECIES_COUNT + 1
                        and count != SPECIES_COUNT + new_id_count(self.rom, "species"))):
                raise ResourceError("Species resource count has no verified layout")
        if count > SPECIES_COUNT and not callable(getattr(self.adapter, "species_offset", None)):
            raise ResourceError("Expanded species resources require the verified relocated layout")
        return count

    def _layout_offset(self, key, fallback):
        layout = getattr(self.adapter, "species_offset", None)
        return layout(key) if callable(layout) else fallback

    def _pointer_at(self, species_id, kind, source=False):
        table = TABLES[kind]
        offset = table["offset"] if source else self._layout_offset(LAYOUT_KEYS[kind], table["offset"])
        return offset + species_id * table["stride"]

    def _source_record(self, species_id, kind):
        table = TABLES[kind]
        at = self._pointer_at(1 if species_id >= SPECIES_COUNT else species_id, kind, source=True)
        row = bytearray(self.rom.source[at:at + table["stride"]])
        if species_id >= SPECIES_COUNT and table["stride"] == 8:
            struct.pack_into("<H", row, 6 if kind in ("front_sprite", "back_sprite") else 4, species_id)
        return bytes(row)

    def _asset(self, species_id, kind, source=False):
        table = TABLES[kind]
        pointer_at = self._pointer_at(1 if source and species_id >= SPECIES_COUNT else species_id, kind, source=source)
        static_icon = False
        if source:
            pointer = struct.unpack_from("<I", self.rom.source, pointer_at)[0] - GBA_BASE
            if not 0 <= pointer < len(self.rom.source):
                raise ResourceError("Source asset pointer is outside ROM")
            cached = self._source_asset_cache.get((kind, pointer))
            if cached is not None:
                return {**cached, "pointer_offset": pointer_at}
            payload = self.rom.source[pointer:pointer + (MAX_ASSET_SIZE if table["compressed"] else table["size"])]
        else:
            value = struct.unpack("<I", self.rom.read(pointer_at, 4))[0]
            if kind == "icon" and value >> 25 == 6:
                from .compressed_static_icons import asset
                return asset(self.rom, species_id, value, pointer_at)
            if kind == "icon" and species_id >= SPECIES_COUNT and 0x0A000000 <= value < 0x0C000000:
                from .static_icons import icon_offset
                pointer = icon_offset(self.rom, species_id, value)
                static_icon = True
            else:
                pointer = self.rom.pointer(pointer_at)
            size = (min(MAX_ASSET_SIZE, len(self.rom.data) - pointer) if table["compressed"]
                    else 512 if static_icon else table["size"])
            payload = self.rom.read(pointer, size)
        if table["compressed"]:
            # The fingerprinted ROM has legacy final-token overruns; preserve bytes and clamp the preview.
            decoded, consumed = _decode_lz77(payload, MAX_ASSET_SIZE, allow_overrun=True)
        else:
            decoded, consumed = payload, 512 if static_icon else table["size"]
            if len(decoded) != consumed:
                raise ResourceError("Truncated raw icon")
        if "width" in table:
            height = len(decoded) * 2 // table["width"]
            decode_4bpp_tiles(decoded, table["width"], height)
            if height < (64 if table["width"] == 64 else 32):
                raise ResourceError("Sprite contains fewer pixels than its verified frame dimensions")
        elif not decoded or len(decoded) % 32 or len(decoded) > 512:
            raise ResourceError("Expected complete groups of 16 palette colors")
        result = {"kind": kind, "offset": pointer, "size": consumed, "decoded_size": len(decoded),
                  "compressed": table["compressed"], "pointer_offset": pointer_at,
                  "width": table.get("width"), "height": height if "width" in table else None,
                  "palette_count": len(decoded) // 32 if "width" not in table else None,
                  "frame_width": table.get("width"),
                  "frame_height": (64 if table["width"] == 64 else 32) if "width" in table else None,
                  "frame_count": height // (64 if table["width"] == 64 else 32) if "width" in table else None,
                  "data": payload[:consumed], "decoded": decoded, "static_icon": static_icon}
        if source:
            self._source_asset_cache[kind, pointer] = result
        return result

    def _references(self, offset):
        data = self.rom.data
        return (data.count(struct.pack("<I", offset + GBA_BASE))
                + data.count(struct.pack("<I", offset + 0x0A000000))
                + data.count(struct.pack("<I", offset + 0x0C000000)))

    def _icon_palette_reference(self, species_id):
        palette_ids = self._layout_offset("icon_palette", ICON_PALETTE_IDS)
        index = self.rom.read(palette_ids + species_id, 1)[0]
        if index > (5 if SPECIES_COUNT == 1200 else 2):
            raise ResourceError("Icon uses an unverified palette index")
        pointer_at = ICON_PALETTE_TABLE + index * 8
        offset = self.rom.pointer(pointer_at)
        self.rom.read(offset, 32)
        return {"kind": "icon_palette", "index": index, "offset": offset,
                "pointer_offset": pointer_at, "palette_id_offset": palette_ids + species_id,
                "size": 32, "decoded_size": 32, "palette_count": 1}

    def _icon_palette(self, species_id):
        return self.rom.read(self._icon_palette_reference(species_id)["offset"], 32)

    def _palette_references(self, species_id, kind):
        if kind == "icon":
            return [self._icon_palette_reference(species_id)]
        references = []
        for palette_kind in ("normal_palette", "shiny_palette"):
            palette = self._asset(species_id, palette_kind)
            references.append({key: palette[key] for key in
                               ("kind", "offset", "pointer_offset", "size", "decoded_size", "palette_count")})
        return references

    def preview_image(self, species_id, kind, shiny=False, *, first_frame=False):
        """Return the sprite or icon as PNG without writing files or the ROM."""
        self._check(species_id, kind)
        asset = self._asset(species_id, kind)
        if not asset["width"]:
            raise ResourceError("Preview requires a front sprite, back sprite, or icon")
        if kind == "icon":
            palette = self._icon_palette(species_id)
        else:
            palette = self._asset(species_id, "shiny_palette" if shiny else "normal_palette")["decoded"][:32]
        height = asset["frame_height"] if first_frame else asset["height"]
        pixels = asset["decoded"][:asset["width"] * height // 2]
        return encode_indexed_png(decode_4bpp_tiles(pixels, asset["width"], height),
                                  decode_bgr555_palette(palette), transparent_index=0)

    def list_resources(self, species_id):
        self._check(species_id)
        result = []
        for kind in TABLES:
            try:
                asset = self._asset(species_id, kind)
                del asset["data"], asset["decoded"]
                asset["shared_refs"] = self._references(asset["offset"])
                if asset["width"]:
                    asset["palette_references"] = self._palette_references(species_id, kind)
                if species_id == 201:
                    asset["warning"] = "Unown alternate letters use other species slots"
                elif species_id == 308:
                    asset["warning"] = "Spinda PID spots are rendered by game code and are not part of these pixels"
                result.append(asset)
            except (ResourceError, RomError) as error:
                result.append({"kind": kind, "warning": str(error), "editable": False})
        return result

    def export_resource(self, species_id, kind, path):
        self._check(species_id, kind)
        asset = self._asset(species_id, kind)
        path = Path(path)
        suffix = path.suffix.lower()
        if suffix in (".bmp", ".png") and asset["width"]:
            palette = self._icon_palette(species_id) if kind == "icon" else self._asset(species_id, "normal_palette")["decoded"][:32]
            encoder = encode_indexed_png if suffix == ".png" else encode_indexed_bmp
            data = encoder(decode_4bpp_tiles(asset["decoded"], asset["width"], asset["height"]),
                           decode_bgr555_palette(palette))
        elif suffix == ".bin":
            data = asset["decoded"]
        elif suffix == ".lz" and asset["compressed"]:
            data = asset["data"]
        else:
            raise ResourceError("Use .png/.bmp for sprite/icon art, .bin for decoded bytes, or .lz for compressed assets")
        if path.exists():
            raise ResourceError("Export destination already exists; choose a new file")
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as target:
            target.write(data)
        return {"path": str(path.resolve()), "bytes": len(data)}

    def _source_intervals(self):
        if self._source_spans is None:
            spans = set()
            seen = set()
            for kind in TABLES:
                for species_id in range(SPECIES_COUNT):
                    pointer_at = self._pointer_at(species_id, kind, source=True)
                    offset = struct.unpack_from("<I", self.rom.source, pointer_at)[0] - GBA_BASE
                    if (kind, offset) in seen:
                        continue
                    seen.add((kind, offset))
                    try:
                        asset = self._asset(species_id, kind, source=True)
                        spans.add((asset["offset"], asset["offset"] + asset["size"]))
                    except (ResourceError, RomError):
                        pass
            self._source_spans = sorted(spans)
        return self._source_spans

    @property
    def write_regions(self):
        """Persist only original resource spans actually used for in-place edits."""
        return [[a, b] for a, b, name in self.rom.regions if name == f"resource data:0x{a:X}"]

    def restore_write_regions(self, regions):
        """Restore journal permissions only for unique, nonoverlapping source assets."""
        if not isinstance(regions, list):
            raise ResourceError("Resource write regions must be a list")
        if not regions:
            return
        spans = self._source_intervals()
        for region in regions:
            if (not isinstance(region, list) or len(region) != 2
                    or any(type(value) is not int for value in region)
                    or tuple(region) not in spans):
                raise ResourceError("Journal resource region is not an exact verified source asset")
            start, end = region
            if (any(a != start and a < end and start < b for a, b in spans)
                    or self.rom.source.count(struct.pack("<I", start + GBA_BASE)) != 1):
                raise ResourceError("Shared or overlapping source assets cannot authorize in-place journal writes")
            self.rom.authorize(start, end, f"resource data:0x{start:X}")

    def authorize_patch_region(self, start, end):
        """Authorize patch bytes only inside one independently verified source asset."""
        if type(start) is not int or type(end) is not int or start < 0 or end <= start:
            raise ResourceError("Patch resource range must be nonempty integer offsets")
        matches = [[a, b] for a, b in self._source_intervals() if a <= start < end <= b]
        if len(matches) != 1:
            raise ResourceError("Patch bytes are outside a single verified source resource")
        self.restore_write_regions(matches)

    def validate(self):
        """Validate changed assets against cached source sizes, retaining source warnings."""
        issues = []
        reviewed_recoveries = {}
        if SPECIES_COUNT == 1200:
            issues.extend(self._validate_icon_palettes())
        palette_ids = self._layout_offset("icon_palette", ICON_PALETTE_IDS)
        for species_id in range(self._species_count()):
            source_id = 1 if species_id >= SPECIES_COUNT else species_id
            before = self.rom.source[ICON_PALETTE_IDS + source_id]
            after = self.rom.read(palette_ids + species_id, 1)[0]
            if after > (5 if SPECIES_COUNT == 1200 else 2):
                unchanged = species_id < SPECIES_COUNT and after == before
                issues.append({"severity": "warning" if unchanged else "error",
                               "message": f"Species {species_id} icon: unverified palette index {after}"})
            elif species_id in (0, SPECIES_COUNT - 1) and after != before:
                issues.append({"severity": "error", "message": f"Species {species_id} icon: reserved palette index was modified"})
        for kind, table in TABLES.items():
            for species_id in range(self._species_count()):
                at = self._pointer_at(species_id, kind)
                before = self._source_record(species_id, kind)
                after = self.rom.read(at, table["stride"])
                prefix = f"Species {species_id} {kind}: "
                recovery = getattr(getattr(self.adapter, "space_recovery", None), "reserved_icon", None)
                relocated = recovery is not None and recovery.relocated(kind, species_id)
                if after[4:] != before[4:]:
                    issues.append({"severity": "error", "message": prefix + "unsupported size/tag metadata modification"})
                try:
                    original = self._asset(species_id, kind, source=True)
                except (ResourceError, RomError) as error:
                    issues.append({"severity": "warning" if after == before or relocated else "error",
                                   "message": prefix + f"invalid original asset: {error}"})
                    continue
                if after == before and self.rom.read(original["offset"], original["size"]) == original["data"]:
                    continue
                if species_id in (0, SPECIES_COUNT - 1) and not relocated:
                    issues.append({"severity": "error", "message": prefix + "reserved source resource was modified"})
                    continue
                try:
                    current = self._asset(species_id, kind)
                    if kind == "icon":
                        self._icon_palette_reference(species_id)
                    if current["decoded_size"] != original["decoded_size"] and not current["static_icon"]:
                        raise ResourceError("decoded size differs from the verified source frame count")
                    if current["compressed"] and current["data"] != original["data"]:
                        try:
                            _decode_lz77(current["data"], MAX_ASSET_SIZE)
                        except ResourceError:
                            from . import lossless_sprite_tail_batch
                            if lossless_sprite_tail_batch.recognizes_resource(self.rom, kind, species_id):
                                if lossless_sprite_tail_batch not in reviewed_recoveries:
                                    reviewed_recoveries[lossless_sprite_tail_batch] = lossless_sprite_tail_batch.recognized(self.rom)
                                if reviewed_recoveries[lossless_sprite_tail_batch]:
                                    continue
                            from .repacked_sprites15e78_recovery import RepackedSprites15e78Recovery
                            from .recompressed_front453_recovery import RecompressedFront453Recovery
                            from .recompressed_front267_recovery import RecompressedFront267Recovery
                            from .stock_sprite_tails import SPECIES as stock_tails, StockSpriteTailRecovery
                            from .stock_sprite_tails_next53 import StockSpriteTailBatchRecovery
                            from .stock_sprite_tails_next55 import StockSpriteTailSupplementRecovery
                            from .stock_sprite_tails_next77 import StockSpriteTailNext77Recovery
                            from .stock_sprite_tails_extra_next77 import StockSpriteTailExtraNext77Recovery
                            from .stock_sprite_tails_next78 import StockSpriteTailNext78Recovery
                            recovery_type = (RepackedSprites15e78Recovery if (kind, species_id) in
                                             (("front_sprite", 256), ("back_sprite", 256), ("front_sprite", 257))
                                             else RecompressedFront453Recovery if (kind, species_id) == ("front_sprite", 453)
                                             else RecompressedFront267Recovery if (kind, species_id) == ("front_sprite", 267)
                                             else StockSpriteTailRecovery if species_id in stock_tails.get(kind, ())
                                             else StockSpriteTailBatchRecovery if StockSpriteTailBatchRecovery.owns(kind, species_id)
                                             else StockSpriteTailSupplementRecovery if StockSpriteTailSupplementRecovery.owns(kind, species_id)
                                             else StockSpriteTailNext77Recovery if StockSpriteTailNext77Recovery.owns(kind, species_id)
                                             else StockSpriteTailExtraNext77Recovery if StockSpriteTailExtraNext77Recovery.owns(kind, species_id)
                                             else StockSpriteTailNext78Recovery if StockSpriteTailNext78Recovery.owns(kind, species_id)
                                             else None)
                            manager = getattr(self.adapter, "space_recovery", None)
                            recovery = next((entry for entry in getattr(manager, "extra_recompressed_sprites", ())
                                             if isinstance(entry, recovery_type)), None) if recovery_type else None
                            if recovery is None or not recovery.active:
                                raise
                            if recovery_type not in reviewed_recoveries:
                                reviewed_recoveries[recovery_type] = not recovery.validate()
                            if not reviewed_recoveries[recovery_type]:
                                raise
                except (ResourceError, RomError) as error:
                    issues.append({"severity": "error", "message": prefix + str(error)})
        return issues

    def _replace(self, species_id, kind, decoded, encoded=None, *, at=None):
        current = self._asset(species_id, kind)
        if current["static_icon"]:
            raise ResourceError("Static icons require the dedicated static icon installer")
        if decoded == current["decoded"]:
            return False
        if len(decoded) != current["decoded_size"]:
            raise ResourceError("Replacement must preserve every sprite frame and the verified decoded byte count")
        if encoded is not None:
            _decode_lz77(encoded, MAX_ASSET_SIZE)
        if encoded is None:
            if current["compressed"]:
                encoded = lz77_compress(decoded)
                encoded = encoded[:_decode_lz77(encoded, MAX_ASSET_SIZE)[1]]
            else:
                encoded = decoded
        offset = current["offset"]
        capacity = 0
        owned_allocation = next(((a, b) for a, b in self.rom.allocations if a == offset), None)
        if owned_allocation:
            capacity = owned_allocation[1] - offset
        else:
            original = self._asset(species_id, kind, source=True)
            if offset == original["offset"]:
                end = offset + original["size"]
                if not any(a != offset and a < end and offset < b for a, b in self._source_intervals()):
                    capacity = original["size"]
        if self._references(offset) != 1:
            capacity = 0
        if len(encoded) <= capacity:
            if not owned_allocation:
                label = f"resource data:0x{offset:X}"
                if not any(a <= offset and offset + capacity <= b and name == label for a, b, name in self.rom.regions):
                    self.rom.authorize(offset, offset + capacity, label)
            self.rom.write(offset, encoded)
        else:
            offset = self.rom.allocate(len(encoded), alignment=4, at=at)
            self.rom.write(offset, encoded)
            self.rom.write_pointer(current["pointer_offset"], offset)
        return True

    def copy_resource(self, source_species, target_species, kind):
        """Reuse a compatible existing asset pointer, retaining target metadata."""
        self._check(source_species, kind)
        self._check(target_species, kind)
        source = self._asset(source_species, kind)
        target = self._asset(target_species, kind)
        if source["decoded_size"] != target["decoded_size"]:
            raise ResourceError("Resource reuse must preserve the target frame dimensions and palette group count")
        for species_id, asset in ((source_species, source), (target_species, target)):
            original = self._asset(species_id, kind, source=True)
            if asset["decoded_size"] != original["decoded_size"]:
                raise ResourceError("Current resource size differs from the verified source frame count")
            at, stride = asset["pointer_offset"], TABLES[kind]["stride"]
            if self.rom.read(at + 4, stride - 4) != self._source_record(species_id, kind)[4:]:
                raise ResourceError("Resource has unsupported size/tag metadata modifications")
            if asset["compressed"] and asset["data"] != original["data"]:
                _decode_lz77(asset["data"], MAX_ASSET_SIZE)
        changed = source["offset"] != target["offset"]
        if changed:
            if source["compressed"]:
                _decode_lz77(source["data"], MAX_ASSET_SIZE)
            with self.rom.transaction(f"Reuse {kind} from species {source_species} for species {target_species}"):
                self.rom.write_pointer(target["pointer_offset"], source["offset"])
        return {"changed": changed, "resource": kind,
                "source_species": source_species, "target_species": target_species}

    def import_resource(self, species_id, kind, path):
        self._check(species_id, kind)
        path = Path(path)
        if path.stat().st_size > MAX_ASSET_SIZE + 4096:
            raise ResourceError("Resource file exceeds the supported size limit")
        data = path.read_bytes()
        current = self._asset(species_id, kind)
        palette = None
        encoded = None
        suffix = path.suffix.lower()
        if suffix in (".bmp", ".png") and current["width"]:
            decoder = decode_indexed_png if suffix == ".png" else decode_indexed_bmp
            pixels, colors = decoder(data)
            if len(pixels) != current["height"] or len(pixels[0]) != current["width"] or len(colors) != 16:
                raise ResourceError("Image must preserve all frame dimensions and contain a 16-color palette")
            decoded = encode_4bpp_tiles(pixels)
            palette = encode_bgr555_palette(colors)
            if kind == "icon" and palette != self._icon_palette(species_id):
                raise ResourceError("Icon palette is shared; retain the exported palette when importing icon art")
        elif suffix == ".bin":
            decoded = data
        elif suffix == ".lz" and current["compressed"]:
            decoded, consumed = _decode_lz77(data, MAX_ASSET_SIZE, allow_overrun=True)
            encoded = data[:consumed]
        else:
            raise ResourceError("Use .png/.bmp for sprite/icon art, .bin for decoded bytes, or .lz for compressed assets")
        with self.rom.transaction(f"Import {kind} for species {species_id}"):
            changed = self._replace(species_id, kind, decoded, encoded)
            if palette is not None and kind != "icon":
                trailing = self._asset(species_id, "normal_palette")["decoded"][32:]
                changed = self._replace(species_id, "normal_palette", palette + trailing) or changed
        return {"changed": changed, "resource": kind,
                "normal_palette_included": palette is not None and kind != "icon"}
