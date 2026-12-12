"""Trace next108 graphics extents to every owner in the verified native tables."""

import argparse
from bisect import bisect_right
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import struct
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from gba_tool import item_addition, native_item_icon_bounds
from gba_tool.gui_labels import index_records
from gba_tool.lossless_sprite_tail_batch import _footprints
from gba_tool.project import Project
from gba_tool.resource_manager import TABLES
from gba_tool.resources import _decode_lz77
from gba_tool.rom import GBA_BASE, MAX_ROM_SIZE, RomError

AUDITED_SOURCES = {
    "ResourceManager 当前物种资源指针和图标调色板号",
    "已核实道具图标表原生指针",
}


def index_assets(project):
    rom, adapter, manager = project.rom, project.adapter, project.resources
    data = rom.data
    spans = {}

    def claim(owner, start, end, codec, decoded, **metadata):
        assert type(start) is int and 0 <= start < end <= len(data)
        site = owner["pointerOffset"]
        pointer, = struct.unpack_from("<I", data, site)
        assert GBA_BASE <= pointer < GBA_BASE + 3 * MAX_ROM_SIZE
        assert (pointer - GBA_BASE) % MAX_ROM_SIZE == start
        owner["pointerValue"] = pointer
        info = dict(start=start, end=end, codec=codec, decodedBytes=decoded, **metadata)
        target = spans.setdefault((start, end), {**info, "owners": []})
        assert all(target[key] == value for key, value in info.items()), (start, end, owner)
        target["owners"].append(owner)

    count = adapter.species_count
    footprints = adapter.species_offset("footprints")
    for identifier, (start, end) in enumerate(_footprints(data, footprints, count)):
        if identifier not in (0, 1199):
            claim(dict(table="species", id=identifier, kind="footprint", pointerOffset=footprints + identifier * 4),
                  start, end, "1bpp", 32, width=16, height=16)

    for identifier in range(1, count):
        if identifier == 1199:
            continue
        for kind in TABLES:
            asset = manager._asset(identifier, kind)
            start, size, decoded = asset["offset"], asset["size"], asset["decoded_size"]
            owner = dict(table="species", id=identifier, kind=kind, pointerOffset=asset["pointer_offset"])
            options = {}
            if asset["width"] is not None:
                options.update(width=asset["width"], height=asset["height"], frameWidth=asset["frame_width"],
                               frameHeight=asset["frame_height"], frameCount=asset["frame_count"])
            else:
                options["paletteColors"] = 16 * asset["palette_count"]
            codec = "LZ10" if asset["compressed"] else "4bpp"
            if asset["compressed"] and asset["static_icon"]:
                _, used = _decode_lz77(data[start:start + size], decoded)
                if used != size:
                    assert not any(data[start + used:start + size])
                    options["streamEnd"] = start + used
            claim(owner, start, start + size, codec, decoded, **options)
        palette = manager._icon_palette_reference(identifier)
        index = palette["index"]
        selector = palette["palette_id_offset"]
        assert data[selector] == index
        start = palette["offset"]
        claim(dict(table="species", id=identifier, kind="icon_palette", pointerOffset=palette["pointer_offset"],
                   selectorOffset=selector, selectorValue=index),
              start, start + palette["size"], "BGR555", palette["decoded_size"], paletteColors=16)

    if native_item_icon_bounds.owner(rom) is None:
        raise RomError("未找到 next108 的道具图标读取器")
    table, second = (rom.pointer(site) for site in item_addition.ICON_REFERENCES)
    _, added = item_addition.item_layout(rom)
    item_count = item_addition.NEW_ITEM_ID + added
    assert table == second and any(a == table and end >= table + item_count * 8 for a, end in rom.allocations)
    visible = index_records(project, "items")
    fallback = rom.read(table, 8)
    for identifier in range(item_count):
        site = table + identifier * 8
        placeholder = rom.read(site, 8) == fallback
        for kind, cell, expected in (("item_art", site, 288), ("item_palette", site + 4, 32)):
            start = rom.pointer(cell)
            decoded, used = _decode_lz77(data[start:start + 1024], expected, allow_overrun=True)
            assert len(decoded) == expected
            owner = dict(table="items", id=identifier, kind=kind, pointerOffset=cell)
            if placeholder:
                owner["placeholder"] = True
            if identifier not in visible:
                owner["editorVisible"] = False
            options = dict(width=24, height=24, frameWidth=24, frameHeight=24, frameCount=1) if kind == "item_art" else {"paletteColors": 16}
            claim(owner, start, start + used, "LZ10", expected, **options)

    return [spans[key] for key in sorted(spans)]


def verify_index(report, spans):
    known = {(row["start"], row["end"]) for row in report["ranges"] if row.get("source") in AUDITED_SOURCES}
    extracted = {(row["start"], row["end"]) for row in spans}
    assert known <= extracted, sorted(known - extracted)[:10]
    free = sorted((r["start"], r["end"]) for r in report["usable"]["segments"])
    ends = [end for _, end in free]
    for span in spans:
        i = bisect_right(ends, span["start"])
        assert i == len(free) or free[i][0] >= span["end"]
    return len(known)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, default=ROOT / "src/gba_tool/data/next108_rom_map.json")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = json.loads(args.report.read_bytes())
    standard = (ROOT / report["rom"]["file"]).read_bytes()
    digest = sha256(standard).hexdigest()
    if digest != report["rom"]["sha256"] or len(standard) != report["rom"]["bytes"]:
        raise RomError("标准 ROM 指纹或容量与地图不符")
    project = Project.open(ROOT / report["editor"]["projectPath"], use_cache=True)
    if project.rom.data != standard:
        raise RomError("工程回放内容与标准 ROM 不符")
    spans = index_assets(project)
    known_count = verify_index(report, spans)
    for span in spans:
        span["sha256"] = sha256(standard[span["start"]:span["end"]]).hexdigest()
    kinds = Counter(owner["kind"] for span in spans for owner in span["owners"])
    result = dict(sha256=digest, spans=spans, bundledSpans=known_count, ownersByKind=dict(kinds))
    with args.output.open("x", encoding="utf8") as stream:
        json.dump(result, stream, ensure_ascii=False, separators=(",", ":"))
        stream.write("\n")
    print(args.output, len(spans), sum(kinds.values()), known_count)
    print(dict(kinds))


if __name__ == "__main__":
    main()
