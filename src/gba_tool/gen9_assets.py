"""Import pinned Generation IX indexed art without inventing palettes or frames."""

import hashlib
import json
from pathlib import Path

from .resource_manager import ICON_PALETTE_IDS, ICON_PALETTE_TABLE
from .resources import (ResourceError, decode_indexed_png, encode_4bpp_tiles,
                        encode_bgr555_palette)
from .rom import RomError


COMMIT = "201cbf9668b92cf66eabff8ba31aeef5314f6a1a"
REPOSITORY = "https://github.com/rh-hideout/pokeemerald-expansion"
ROOT = Path(__file__).resolve().parents[2]
SOURCE_ROOT = ROOT / "references" / "ue56-upstream"
MANIFEST_PATH = ROOT / "artifacts" / "ue56-assets-audit.json"
RESOURCE_FIELDS = {"frontPic": "front_sprite", "backPic": "back_sprite",
                   "palette": "normal_palette", "shinyPalette": "shiny_palette",
                   "iconSprite": "icon"}


def _sources(source_root, manifest_path):
    source_root = Path(source_root).resolve()
    try:
        manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
        provenance = json.loads((source_root / "provenance.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ResourceError(f"Cannot read pinned asset sources: {error}") from error
    if any(document.get("commit") != COMMIT or document.get("repository") != REPOSITORY
           for document in (manifest, provenance)):
        raise ResourceError("Asset sources do not identify the pinned upstream commit")
    if manifest.get("format") != "ue56-assets-audit-1":
        raise ResourceError("Unsupported Generation IX asset manifest")
    records = manifest.get("species", [])
    if (not isinstance(records, list) or any(not isinstance(row, dict)
            or not isinstance(row.get("source_symbol"), str) for row in records)
            or len({row.get("source_symbol") for row in records}) != len(records)):
        raise ResourceError("Asset manifest species symbols must be unique")
    source_files = provenance.get("files", [])
    if not isinstance(source_files, list) or any(not isinstance(row, dict)
            or not isinstance(row.get("path"), str) or not isinstance(row.get("sha256"), str)
            for row in source_files):
        raise ResourceError("Pinned source provenance requires file paths and SHA-256 hashes")
    hashes = {row["path"]: row["sha256"] for row in source_files}
    return source_root, {row["source_symbol"]: row for row in records}, hashes


def _read_source(root, relative, expected, hashes):
    if not isinstance(relative, str) or relative not in hashes or hashes[relative] != expected:
        raise ResourceError("Asset hash is absent from pinned source provenance")
    path = (root / relative).resolve()
    if root not in path.parents:
        raise ResourceError("Asset path escapes the pinned source directory")
    try:
        data = path.read_bytes()
    except OSError as error:
        raise ResourceError(f"Cannot read asset {relative}: {error}") from error
    if hashlib.sha256(data).hexdigest() != expected:
        raise ResourceError(f"Pinned asset SHA-256 differs: {relative}")
    return data


def _palette(data):
    try:
        lines = data.decode("ascii").splitlines()
        count = int(lines[2])
        if lines[:2] != ["JASC-PAL", "0100"] or not 1 <= count <= 16 or len(lines) != count + 3:
            raise ValueError("expected the declared 1..16 JASC colors")
        colors = [tuple(int(value) for value in line.split()) for line in lines[3:]]
        return encode_bgr555_palette(colors)
    except (UnicodeError, ValueError, IndexError) as error:
        raise ResourceError(f"Invalid pinned palette: {error}") from error


def _load(source_symbol, root, records, hashes):
    if not isinstance(source_symbol, str) or source_symbol not in records:
        raise ResourceError(f"No pinned art for source symbol {source_symbol!r}")
    row = records[source_symbol]
    try:
        palette_index = int(row["icon_palette_index"])
    except (KeyError, TypeError, ValueError) as error:
        raise ResourceError("Source icon palette index is invalid") from error
    if palette_index not in range(6):
        raise ResourceError(f"{source_symbol} requires an unsupported icon palette {palette_index}")
    assets, duplicated, icon_palette = {}, False, None
    palette_counts, sprite_max = [], 0
    for field, kind in RESOURCE_FIELDS.items():
        variants = row.get("resources", {}).get(field, {}).get("variants", [])
        if not isinstance(variants, list) or len(variants) != 1:
            raise ResourceError(f"{source_symbol}/{field} requires one verified source variant")
        variant = variants[0]
        data = _read_source(root, variant.get("path"), variant.get("sha256"), hashes)
        if field in ("palette", "shinyPalette"):
            palette = _palette(data)
            palette_counts.append(len(palette) // 2)
            # Only unused slots pad the engine's fixed 16-color bank.
            assets[kind] = palette.ljust(32, b"\0")
            continue
        pixels, colors = decode_indexed_png(data)
        dimensions = (len(pixels[0]), len(pixels))
        allowed = ((64, 64), (64, 128)) if field == "frontPic" else (
            ((64, 64),) if field == "backPic" else ((32, 64),))
        if dimensions not in allowed:
            raise ResourceError(f"{source_symbol}/{field} has unsupported source dimensions {dimensions}")
        if field == "frontPic" and dimensions == (64, 64):
            pixels = pixels + pixels
            duplicated = True
        if field == "iconSprite":
            icon_palette = encode_bgr555_palette(colors)
        else:
            sprite_max = max(sprite_max, max(max(line) for line in pixels))
        # Back PNG palettes can be placeholders; the registered .pal is authoritative.
        assets[kind] = encode_4bpp_tiles(pixels)
    if any(sprite_max >= count for count in palette_counts):
        raise ResourceError(f"{source_symbol} sprite indices reference undeclared palette colors")
    return {"source_symbol": source_symbol, "key": row["key"], "assets": assets,
            "icon_palette_index": palette_index, "icon_palette": icon_palette,
            "front_frame_duplicated": duplicated}


def load_assets(source_symbol, *, source_root=SOURCE_ROOT, manifest_path=MANIFEST_PATH):
    """Read exact source indices and registered normal/shiny palettes; do not write."""
    return _load(source_symbol, *_sources(source_root, manifest_path))


def _prepare(project, species_map, source_root, manifest_path):
    if not isinstance(species_map, dict) or not species_map:
        raise ResourceError("Asset import requires a nonempty source-symbol to new species-ID mapping")
    if any(type(target) is not int for target in species_map.values()):
        raise ResourceError("Asset import target species IDs must be integers")
    if len(set(species_map.values())) != len(species_map):
        raise ResourceError("Asset import target species IDs must be unique")
    root, records, hashes = _sources(source_root, manifest_path)
    prepared, refused, palettes = [], [], {}
    resources = project.resources
    for symbol, target in species_map.items():
        try:
            if type(target) is not int or target < 1200:
                raise ResourceError("Generation IX art import requires a newly allocated species ID")
            resources._check(target)
            loaded = _load(symbol, root, records, hashes)
            for kind, data in loaded["assets"].items():
                if len(data) != resources._asset(target, kind)["decoded_size"]:
                    raise ResourceError(f"{symbol}/{kind} differs from the target's verified frame size")
            index = loaded["icon_palette_index"]
            if index in palettes and palettes[index] != loaded["icon_palette"]:
                raise ResourceError(f"Asset batch requests different colors for icon palette {index}")
            palette_at = project.rom.pointer(ICON_PALETTE_TABLE + index * 8)
            if index in (3, 5):
                resources.plan_icon_palette(index, loaded["icon_palette"])
            elif project.rom.read(palette_at, 32) != loaded["icon_palette"]:
                raise ResourceError(f"{symbol} icon colors differ from UE55 shared palette {index}")
            palettes[index] = loaded["icon_palette"]
            prepared.append({**loaded, "target_id": target})
        except (ResourceError, RomError) as error:
            refused.append({"source_symbol": symbol, "target_id": target, "reason": str(error)})
    report = {"commit": COMMIT, "ready": [{key: row[key] for key in
               ("source_symbol", "key", "target_id", "icon_palette_index", "front_frame_duplicated")}
              for row in prepared], "refused": refused, "applied": False}
    return prepared, report


def plan_assets(project, species_map, *, source_root=SOURCE_ROOT, manifest_path=MANIFEST_PATH):
    """Report exact resources and refusals without mutating ROM bytes or permissions."""
    return _prepare(project, species_map, source_root, manifest_path)[1]


def import_assets(project, species_map, *, source_root=SOURCE_ROOT, manifest_path=MANIFEST_PATH):
    """Import the whole prepared batch in one transaction, including nested callers."""
    prepared, report = _prepare(project, species_map, source_root, manifest_path)
    if report["refused"]:
        raise ResourceError("Asset batch refused without writes: " + "; ".join(
            f"{row['source_symbol']}: {row['reason']}" for row in report["refused"]))
    resources, rom = project.resources, project.rom
    with rom.transaction("Import pinned Generation IX species art"):
        for row in prepared:
            index = row["icon_palette_index"]
            if index in (3, 5):
                resources.install_icon_palette(index, row["icon_palette"])
        for row in prepared:
            for kind, data in row["assets"].items():
                resources._replace(row["target_id"], kind, data)
            at = resources._layout_offset("icon_palette", ICON_PALETTE_IDS) + row["target_id"]
            rom.write(at, bytes([row["icon_palette_index"]]))
        for row in prepared:
            for kind, data in row["assets"].items():
                if resources._asset(row["target_id"], kind)["decoded"] != data:
                    raise ResourceError(f"Imported pixels/palette differ for {row['source_symbol']}/{kind}")
            reference = resources._icon_palette_reference(row["target_id"])
            if (reference["index"] != row["icon_palette_index"]
                    or resources._icon_palette(row["target_id"]) != row["icon_palette"]):
                raise ResourceError(f"Imported icon colors differ for {row['source_symbol']}")
    report["applied"] = True
    return report
