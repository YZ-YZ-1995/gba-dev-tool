"""Exercise the real ROM through a disposable backed-up project; never edit it."""

import argparse
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import wave

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from gba_tool.rom_profiles import verified_rom_path

from gba_tool.project import Project, atomic_write
from gba_tool import patches
from gba_tool import __version__
from gba_tool.analysis import analyze_expansion
from gba_tool.resources import decode_indexed_bmp, encode_indexed_bmp


def verify(source):
    initial = hashlib.sha256(source.read_bytes()).hexdigest()
    report = {"version": __version__, "source_sha256": initial, "roundtrips": {}, "checks": []}
    with tempfile.TemporaryDirectory(prefix="gba-verify-") as directory:
        directory = Path(directory)
        p = Project.create(source, directory / "project")
        for table in p.adapter.tables:
            count = len(p.adapter.records(table))
            for extension in ("json", "csv"):
                path = directory / f"{table}.{extension}"
                p.export_table(table, path)
                assert p.import_table(table, path) == count
            report["roundtrips"][table] = count
        assert bytes(p.rom.data) == p.rom.source and not p.rom.history
        report["checks"].append("all tables JSON/CSV roundtrip preserves all 32 MiB")

        stats = p.adapter.get_record("species", 1)["stats"]
        stats[0] += 1
        p.adapter.update_record("species", 1, {"stats": stats})
        move = p.adapter.get_record("moves", 33)
        p.adapter.update_record("moves", 33, {"power": (move["power"] + 1) % 256})
        p.adapter.update_record("moves", 33, {"description": "测试技能。"})
        p.copy_record("species", 1, 4)
        assert p.adapter.get_record("species", 4)["stats"] == stats
        evolution = p.adapter.get_record("evolutions", 1)["evolutions"]
        evolution[0]["parameter"] += 1
        p.adapter.update_record("evolutions", 1, {"evolutions": evolution})
        compatible = p.adapter.get_record("tm", 1)["compatible"]
        compatible[0] = not compatible[0]
        p.adapter.update_record("tm", 1, {"compatible": compatible})
        dex = p.adapter.get_record("dex", 1)
        p.adapter.update_record("dex", 1, {"height": dex["height"] + 1})

        for kind in ("front_sprite", "back_sprite", "icon"):
            path = directory / f"original-{kind}.bmp"
            p.resources.export_resource(1, kind, path)
            before = bytes(p.rom.data)
            p.resources.import_resource(1, kind, path)
            assert bytes(p.rom.data) == before
        report["checks"].append("full-frame indexed BMP export/import is byte-exact")
        for species in (1, 385):
            for kind in ("front_sprite", "back_sprite", "icon"):
                path = directory / f"original-{species}-{kind}.png"
                p.resources.export_resource(species, kind, path)
                before = bytes(p.rom.data)
                p.resources.import_resource(species, kind, path)
                assert bytes(p.rom.data) == before
        report["checks"].append("indexed PNG roundtrips preserve complete frames and multi-palette source bytes")
        pixels, colors = decode_indexed_bmp((directory / "original-front_sprite.bmp").read_bytes())
        pixels[0][0] = (pixels[0][0] + 1) % 16
        art = directory / "edited.bmp"
        art.write_bytes(encode_indexed_bmp(pixels, colors))
        p.resources.import_resource(1, "front_sprite", art)
        before_icon = p.resources._asset(4, "icon")["offset"]
        p.resources.copy_resource(1, 4, "icon")
        assert p.resources._asset(4, "icon")["offset"] == p.resources._asset(1, "icon")["offset"]
        p.rom.undo()
        assert p.resources._asset(4, "icon")["offset"] == before_icon
        p.rom.redo()
        other_cry = p.cries.read(901)["cry_id"]
        p.cries.copy_cry(25, 900)
        assert p.cries.read(900)["cry_id"] == p.cries.read(25)["cry_id"]
        assert p.cries.read(901)["cry_id"] == other_cry
        wav = directory / "pikachu.wav"
        p.cries.export_wav(25, wav)
        with wave.open(str(wav), "rb") as sound:
            assert sound.getnframes() == p.cries.read(25)["sample_count"]
            assert sound.getframerate() == p.cries.read(25)["sample_rate"]
        report["checks"].append("move descriptions, existing-record copy, resource reuse and isolated cry replacement work")
        before = (bytes(p.rom.data), list(p.rom.regions), len(p.rom.history))
        analysis = analyze_expansion(p.rom, p.adapter)
        candidates = p.free_candidates()
        assert (bytes(p.rom.data), list(p.rom.regions), len(p.rom.history)) == before
        assert all(not candidate["approved"] for candidate in candidates)
        report["analysis"] = {"table_count": len(analysis["tables"]), "candidate_count": len(candidates), "read_only": True}
        p.save()
        expected = bytes(p.rom.data)
        p = Project.open(p.directory)
        assert bytes(p.rom.data) == expected
        assert p.cries.read(900)["cry_id"] == p.cries.read(25)["cry_id"]
        report["checks"].append("stats/move/evolution/TM/dex/sprite edits survive save/reopen")
        output = directory / "test-build.gba"
        p.build(output)
        assert output.read_bytes() == expected
        report["output_sha256"] = hashlib.sha256(expected).hexdigest()
        patch_path = directory / "test.bps"
        p.create_patch(patch_path)
        assert patches.apply_bps(p.rom.source, patch_path.read_bytes()) == expected
        fresh = Project.create(source, directory / "patch-project")
        fresh.apply_patch(patch_path)
        assert bytes(fresh.rom.data) == expected
        fresh.save()
        assert bytes(Project.open(fresh.directory).rom.data) == expected
        while p.rom.history:
            p.rom.undo()
        assert bytes(p.rom.data) == p.rom.source
        p.apply_patch(patch_path)
        assert bytes(p.rom.data) == expected
        report["checks"].append("independent ROM build and BPS reproduce the same bytes; undo restores source")
        report["checks"].append("generated BPS, including verified sprite bytes, applies to a fresh project")
        report["validation"] = p.validate()
        assert not [item for item in report["validation"] if item["severity"] == "error"]
    final = hashlib.sha256(source.read_bytes()).hexdigest()
    assert final == initial
    report["source_unchanged"] = True
    report["temporary_outputs_removed"] = True
    report["emulator_verified"] = False
    return report


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rom", nargs="?", type=Path)
    parser.add_argument("--report", type=Path, help="Write to a new report file (default: artifacts/verification.json)")
    args = parser.parse_args()
    source = args.rom or verified_rom_path()
    if source is None:
        parser.error("Pass a local original ROM path")
    if args.report is not None and (args.report.exists() or args.report.is_symlink()):
        parser.error("--report requires a new file")
    report = verify(source.resolve())
    output = args.report or ROOT / "artifacts" / "verification.json"
    atomic_write(output, (json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
                 replace=args.report is None)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
