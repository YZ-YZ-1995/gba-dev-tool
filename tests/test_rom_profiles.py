"""ROM variant recognition: read-only identification, never silent write access."""

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest

from gba_tool import rom_profiles
from gba_tool.cli import execute
from gba_tool.project import Project
from gba_tool.rom import RomError, RomImage


ROOT = Path(__file__).resolve().parents[1]
BASELINE = ROOT / "workspace" / "default" / "base.gba"


def variant_path():
    found = rom_profiles.discover_rom()
    if found is None or hashlib.sha256(found.read_bytes()).hexdigest() != rom_profiles.VARIANT_SHA256:
        return None
    return found


class RomProfileTests(unittest.TestCase):
    def test_verified_rom_path_prefers_the_audited_project_backup(self):
        found = rom_profiles.verified_rom_path()
        self.assertIsNotNone(found)
        self.assertEqual(hashlib.sha256(found.read_bytes()).hexdigest(), rom_profiles.VERIFIED_SHA256)
        self.assertEqual(found, BASELINE)

    def test_profile_registry_and_discovery(self):
        verified = rom_profiles.profile_for(rom_profiles.VERIFIED_SHA256)
        variant = rom_profiles.profile_for(rom_profiles.VARIANT_SHA256)
        unknown = rom_profiles.profile_for("0" * 64)
        self.assertTrue(verified["writable"])
        self.assertFalse(variant["writable"])
        self.assertFalse(unknown["writable"])
        self.assertEqual(variant["layout"], "shifted-unverified")
        discovered = rom_profiles.discover_rom()
        if variant_path() is not None:
            self.assertEqual(discovered.name, "究极绿宝石5.5.gba")

    def test_latest_delivery_uses_numeric_version_and_skips_candidates(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for version in (9, 40, 41, 42):
                directory = root / "artifacts" / f"ue56-next{version}-development"
                (directory / "project").mkdir(parents=True)
                (directory / "project" / "project.json").touch()
                if version == 41:
                    (directory / "候选.gba").touch()
                    continue
                rom = directory / f"究极绿5.6-next{version}-交付.gba"
                rom.touch()
                if version != 42:
                    rom.with_suffix(".gba.build.json").touch()
            self.assertEqual(rom_profiles.discover_latest_delivery(root).name, "究极绿5.6-next40-交付.gba")
            latest = root / "artifacts" / "ue56-next42-development"
            published = latest / "究极绿宝石V5.5.1.gba"
            published.touch()
            published.with_suffix(".gba.build.json").touch()
            (latest / "究极绿5.6-next42-交付.gba.build.json").touch()
            self.assertEqual(rom_profiles.discover_latest_delivery(root), published)

    def test_inspect_verified_baseline_is_writable(self):
        info = rom_profiles.inspect_rom(RomImage.from_file(BASELINE), BASELINE)
        self.assertEqual(info["profile"], "verified")
        self.assertTrue(info["writable"])
        self.assertIn("究极绿宝石 5.5", info["adapter"])

    def test_inspect_variant_is_read_only_with_reproducible_evidence(self):
        path = variant_path()
        if path is None:
            self.skipTest("Workspace variant ROM is not present")
        info = rom_profiles.inspect_rom(RomImage.from_file(path), path)
        self.assertEqual(info["profile"], "variant")
        self.assertFalse(info["writable"])
        self.assertIsNone(info["adapter"])
        self.assertIn("-0x40", info["reason"])
        self.assertIn("未通过写入授权", info["diagnosis"])
        self.assertIn("base.gba", info["diagnosis"])
        audit = info["audit"]
        self.assertEqual(audit["shifted_tables"], {"shift": "-0x40", "tables_checked": 3,
                                                 "refcounts_match": 3})
        self.assertEqual(audit["native_evidence"], {"checked": 95, "mismatched": 7})
        self.assertEqual(audit["differing_bytes"], 213947)
        self.assertEqual(info["recommended_baseline"]["sha256"], rom_profiles.VERIFIED_SHA256)

    def test_variant_fingerprint_cannot_construct_an_adapter(self):
        path = variant_path()
        if path is None:
            self.skipTest("Workspace variant ROM is not present")
        from gba_tool.adapters import detect_adapter
        with self.assertRaisesRegex(RomError, "未通过写入授权") as caught:
            detect_adapter(RomImage.from_file(path))
        self.assertIn("base.gba", str(caught.exception))

    def test_create_rejects_variant_without_creating_a_project(self):
        path = variant_path()
        if path is None:
            self.skipTest("Workspace variant ROM is not present")
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary) / "should-not-exist"
            with self.assertRaisesRegex(RomError, "create 需要已验证的写入基准"):
                execute(SimpleNamespace(command="create", rom=str(path), directory=str(directory)))
            self.assertFalse(directory.exists())
            with self.assertRaises(RomError):
                Project.create(path, directory)
            self.assertFalse(directory.exists())

    def test_cli_inspect_and_rom_profiles_are_read_only(self):
        path = variant_path()
        if path is None:
            self.skipTest("Workspace variant ROM is not present")
        auto = execute(SimpleNamespace(command="inspect", rom=None))
        explicit = execute(SimpleNamespace(command="inspect", rom=str(path)))
        self.assertEqual(auto["sha256"], explicit["sha256"])
        self.assertFalse(auto["writable"])
        self.assertIn("audit", auto)
        profiles = execute(SimpleNamespace(command="rom-profiles"))
        self.assertEqual(profiles["discovered"]["profile"], "variant")
        self.assertIn(rom_profiles.VARIANT_SHA256, profiles["profiles"])
        self.assertEqual(Path(profiles["writable_project_baseline"]), BASELINE)

    def test_audit_report_exists_and_keeps_the_variant_verdict(self):
        report_path = ROOT / "artifacts" / "rom-variant-audit.json"
        if not report_path.exists():
            self.skipTest("Variant audit report not generated")
        report = json.loads(report_path.read_text(encoding="utf-8"))
        self.assertEqual(report["sha256"], rom_profiles.VARIANT_SHA256)
        self.assertFalse(report["verdict"]["safe_to_register_as_verified"])
        self.assertGreater(report["verdict"]["failed_count"]["bytes"], 0)


if __name__ == "__main__":
    unittest.main()
