"""Bounded next108 resource edits. The web client supplies logical IDs, never byte ranges."""

import base64

from . import character_art, scene_maps, trainer_teams
from .rom import RomError
from .rom_profiles import NEXT108_SHA256, NEXT108_TRANSACTIONS, VERIFIED_SHA256, journal_checkpoint


EDITORS = {"character": character_art, "scene": scene_maps, "team": trainer_teams}
PREFIX = "可视编辑 · "


def _plan(project, kind, key, payload, reference):
    if (not isinstance(kind, str) or kind not in EDITORS or not isinstance(key, str)
            or not isinstance(payload, dict) or reference is None or project.rom.sha256 != VERIFIED_SHA256):
        raise RomError("请选择已核验的 next108 工程和有效的资源。")
    return EDITORS[kind].edits(project.rom.data, key, payload, reference=reference)


def _authorize(rom, kind, reference, writes):
    allowed = EDITORS[kind].regions(reference)
    for start, data in writes:
        end = start + len(data)
        if not data or not any(a <= start and end <= b for a, b in allowed):
            raise RomError("修改超出已核验的资源范围。")
        rom._bounds(start, len(data))
        for a, b, label in rom.regions:
            if start < b and a < end:
                raise RomError(f"资源与工程已核准的其他区域重叠（{label}），已停止写入。")
        if any(start < b and a < end for a, b, _ in rom.free_ranges):
            raise RomError("资源与已核准的空闲空间重叠。")
    # A later patch, even after undo, must not inherit this transaction's rights.
    if rom._pending is None or rom._pending.changes or rom._pending.verified_writes:
        raise RomError("请在独立的工程事务中修改资源。")
    rom._pending.verified_writes = frozenset(writes)


def apply(project, kind, key, payload, reference):
    writes = _plan(project, kind, key, payload, reference)
    if not writes:
        raise RomError("没有可应用的变化。")
    rom = project.rom
    with rom.transaction(f"{PREFIX}{kind} · {key}"):
        _authorize(rom, kind, reference, writes)
        for at, data in writes:
            rom.write(at, data)


def authorize_replay(project, entry):
    """Reconstruct and validate the exact edit, including IDs, *before* granting writes."""
    rom = project.rom
    if (entry["allocations_before"] != entry["allocations_after"]
            or entry.get("recycled_before") != entry.get("recycled_after")
            or entry.get("allocation_events") or not entry["changes"]):
        raise RomError("可视编辑事务不允许重新分配空间。")
    _, kind, key = entry["label"].split(" · ")
    if kind not in EDITORS or rom.sha256 != VERIFIED_SHA256:
        raise RomError("无法识别此可视编辑事务。")
    ref = journal_checkpoint(rom, NEXT108_TRANSACTIONS, NEXT108_SHA256)
    if ref is None:
        raise RomError("无法验证此事务所需的 next108 发行基准。")
    writes = []
    preview = bytearray(rom.data)
    for change in entry["changes"]:
        at, data = change["offset"], base64.b64decode(change["after"], validate=True)
        rom._bounds(at, len(data))
        writes.append((at, data))
        preview[at:at + len(data)] = data
    module = EDITORS[kind]
    final = module.detail(bytes(preview), key, reference=ref)
    if kind == "scene":
        initial = module.detail(rom.data, key, reference=ref)
        moves = [event for event in final["events"] if event not in initial["events"]]
        payload = {"cells": final["cells"], "moves": moves}
    elif kind == "team":
        payload = {"members": final["members"]}
    else:
        payload = {"pixels": final["pixels"], "palette": final["palette"]}
    planned = _plan(project, kind, key, payload, ref)
    if sorted(planned) != sorted(writes):
        raise RomError("资源事务与重新核验的修改不一致。")
    _authorize(rom, kind, ref, planned)
