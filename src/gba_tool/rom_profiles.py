"""Exact ROM fingerprint registry and read-only variant diagnostics.

The editor only authorizes writes against one fully audited source image. A
different build of the same game can be *recognized* and inspected, but it must
never be silently promoted to a writable baseline: table bases, native machine
code and reference inventories are all hardcoded against the verified bytes.

Run ``scripts/audit_rom_variant.py`` to reproduce the evidence behind the
variant profile registered here.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re

VERIFIED_SHA256 = "54fcca2edaeb359867d7bd3fc5bd88687e84ea069488be1b0a011bb3eefae6cc"
NEXT108_SHA256 = "eb08d184c73b67a568feebb811a436e7add79ca42610e4dd44e3e41be222523e"
# A different UE55 build found in the workspace (究极绿宝石5.5.gba). Its table
# layout is shifted by -0x40 from 0x1D5xxxx onward and its battle code differs.
VARIANT_SHA256 = "2c33a082a8d8d3ee70e8ba36f9f565572d4ac0510b4b9b31099de0413702a8ac"
VARIANT_NAME = "究极绿宝石5.5.gba"
SHIFT = -0x40

PROFILES = {
    VERIFIED_SHA256: {
        "profile": "verified",
        "name": "究极绿宝石 5.5 · 失落之古遗（已验证基准）",
        "writable": True,
        "layout": "audited",
        "reason": "全部数据表偏移、19 表迁移、原生钩子与机器码证据均在此指纹上逐字节核实。",
    },
    VARIANT_SHA256: {
        "profile": "variant",
        "name": "究极绿宝石 5.5（另一构建，只读）",
        "writable": False,
        "layout": "shifted-unverified",
        "reason": (
            "与已验证基准约 213947 字节不同：蛋表、技能数据表、升级技能指针表等基址整体位移 -0x40，"
            "且招式相关原生机器码证据有 7 处不匹配。表偏移和战斗钩子未在该构建上重新审计，"
            "以它作为写入基准会生成损坏的 ROM。"
        ),
    },
}

ROOT = Path(__file__).resolve().parents[2]
BASELINE_BACKUP = ROOT / "workspace" / "default" / "base.gba"
AUDIT_REPORT = ROOT / "artifacts" / "rom-variant-audit.json"
AUDIT_SCRIPT = "scripts/audit_rom_variant.py"


def profile_for(fingerprint):
    """Return a copy of the registered profile, or a generic unknown profile."""
    entry = PROFILES.get(fingerprint)
    if entry is None:
        return {"profile": "unknown", "name": "未识别的 GBA 镜像", "writable": False,
                "layout": "unknown",
                "reason": "该指纹没有经过任何数据表或原生代码审计，不能作为写入基准。"}
    return dict(entry)


def discover_rom(root=None):
    """Find the workspace ROM without hardcoding the filename in callers."""
    root = Path(root) if root is not None else ROOT
    locations = (root, root / "workspace" / "base")
    for name in (VARIANT_NAME, "究极绿宝石 V-5.gba"):
        for directory in locations:
            candidate = directory / name
            if candidate.is_file():
                return candidate
    return next((p for directory in locations for p in sorted(directory.glob("*.gba"))
                 if p.is_file()), None)


def _published_deliveries(root):
    versions = []
    for directory in (Path(root) / "artifacts").glob("ue56-next*-development"):
        match = re.fullmatch(r"ue56-next([0-9]+)-development", directory.name)
        if match and (directory / "project" / "project.json").is_file():
            versions.append((int(match[1]), directory))
    for version, directory in sorted(versions, reverse=True):
        published = sorted(rom for rom in directory.glob("究极绿宝石V*.gba")
                           if re.fullmatch(r"究极绿宝石V[0-9]+\.[0-9]+\.[0-9]+\.gba", rom.name))
        for rom in published + sorted(directory.glob(f"究极绿5.6-next{version}-*.gba")):
            if rom.is_file() and rom.with_suffix(".gba.build.json").is_file():
                yield rom


def discover_latest_delivery(root=None):
    """Find the newest numbered delivery with its build report and project."""
    return next(_published_deliveries(ROOT if root is None else root), None)


def discover_delivery_by_sha256(fingerprint, root=None):
    """Find the saved project for a byte-identical copy of a published ROM."""
    for rom in _published_deliveries(ROOT if root is None else root):
        try:
            report = json.loads(rom.with_suffix(".gba.build.json").read_bytes())
        except (OSError, ValueError):
            continue
        if isinstance(report, dict) and report.get("output_sha256") == fingerprint:
            return rom
    return None


def verified_rom_path(root=None):
    """Locate a readable image whose bytes still match the audited fingerprint.

    Test fixtures and verification scripts call this instead of grabbing the
    first ``*.gba`` in the workspace: the workspace ROM may be a different
    build, while ``workspace/default/base.gba`` is the audited project backup.
    """
    root = Path(root) if root is not None else ROOT
    candidates = [root / "workspace" / "default" / "base.gba", *sorted(root.glob("*.gba")),
                  *sorted((root / "workspace" / "base").glob("*.gba"))]
    for candidate in candidates:
        if candidate.is_file() and hashlib.sha256(candidate.read_bytes()).hexdigest() == VERIFIED_SHA256:
            return candidate
    return None


def _shifted_bases(source):
    """Lightweight check of the three table bases that moved in the variant."""
    from . import egg_expansion, move_addition
    import struct

    from .rom import GBA_BASE
    checked = 0
    matched = 0
    for base, expected_refs in ((egg_expansion.SOURCE_OFFSET, 2),
                                (move_addition.STATS, 271),
                                (0x1D89518, 14)):
        needle = struct.pack("<I", GBA_BASE + base + SHIFT)
        count = 0
        at = 0
        while True:
            at = source.find(needle, at)
            if at < 0:
                break
            count += 1
            at += 1
        checked += 1
        matched += count == expected_refs
    return {"shift": hex(SHIFT), "tables_checked": checked, "refcounts_match": matched}


def _evidence_mismatches(source):
    """Count hardcoded native byte evidence that differs in this image."""
    from . import ability_addition, item_addition, move_addition
    mismatched = 0
    total = 0
    for module in (item_addition, move_addition, ability_addition):
        for at, expected in module.EVIDENCE:
            raw = bytes.fromhex(expected) if isinstance(expected, str) else expected
            total += 1
            mismatched += source[at:at + len(raw)] != raw
    return {"checked": total, "mismatched": mismatched}


def fingerprint_diagnosis(fingerprint):
    """Human-readable reason used when a write path refuses this ROM."""
    entry = profile_for(fingerprint)
    if entry["writable"]:
        return ""
    parts = [f"该 ROM 是「{entry['name']}」，指纹 {fingerprint[:16]}… 未通过写入授权：{entry['reason']}"]
    if entry["profile"] == "variant":
        parts.append(
            f"当前可用于写入的已验证基准是 workspace/default/base.gba（{VERIFIED_SHA256[:16]}…）；"
            f"默认工程读取的也是该备份，不是 {VARIANT_NAME}。"
        )
        parts.append(
            f"完整审计见 artifacts/rom-variant-audit.json，可用 {AUDIT_SCRIPT} 重跑；"
            "只有完成新布局与原生证据的重新核实后，才能为这个构建开放写入。"
        )
    return "\n".join(parts)


def inspect_rom(rom, path=None):
    """Read-only structured identification, including unwritable variants."""
    info = rom.header_info()
    fingerprint = hashlib.sha256(rom.source).hexdigest()
    entry = profile_for(fingerprint)
    info.update({
        "path": str(Path(path).resolve()) if path else None,
        "size": len(rom.source),
        "sha256": fingerprint,
        "profile": entry["profile"],
        "profile_name": entry["name"],
        "layout": entry["layout"],
        "writable": entry["writable"],
        "reason": entry["reason"],
    })
    try:
        info["adapter"] = _adapter_name(fingerprint) if entry["writable"] else None
    except ValueError as error:  # defensive; inspect should not fail
        info["adapter_error"] = str(error)
    info["validation"] = rom.validate()
    if not entry["writable"]:
        info["diagnosis"] = fingerprint_diagnosis(fingerprint)
        info["recommended_baseline"] = {
            "path": str(BASELINE_BACKUP),
            "sha256": VERIFIED_SHA256,
            "note": "默认工程的实际 ROM 基准；用户工作区的 gba 文件仅作为来源路径记录。",
        }
        info["audit"] = {"script": AUDIT_SCRIPT, "report": str(AUDIT_REPORT)}
        if entry["profile"] == "variant":
            info["audit"]["shifted_tables"] = _shifted_bases(rom.source)
            info["audit"]["native_evidence"] = _evidence_mismatches(rom.source)
            if BASELINE_BACKUP.is_file():
                baseline = BASELINE_BACKUP.read_bytes()
                info["audit"]["differing_bytes"] = sum(
                    a != b for a, b in zip(rom.source, baseline))
    else:
        info["audit"] = {"layout": "audited", "report": "docs/development.md"}
    return info


def _adapter_name(fingerprint):
    from .adapters import ADAPTERS
    factory = ADAPTERS.get(fingerprint)
    if factory is None:
        raise ValueError("No adapter registered for this fingerprint")
    return factory.name


# The next108 release receipt records this many transactions.
NEXT108_TRANSACTIONS = 747


def journal_checkpoint(rom, index, digest):
    """Reverse only verified post-images to recover the exact published ROM."""
    if len(rom.history) < index:
        return None
    data = bytearray(rom.data)
    for transaction in reversed(rom.history[index:]):
        for change in reversed(transaction.changes):
            start, end = change.offset, change.offset + len(change.after)
            if (start < 0 or end > len(data) or len(change.before) != len(change.after)
                    or data[start:end] != change.after):
                return None
            data[start:end] = change.before
    return bytes(data) if hashlib.sha256(data).hexdigest() == digest else None
