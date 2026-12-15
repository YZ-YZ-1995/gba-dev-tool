"""Browser-facing catalogs and checked actions for the visual workspaces."""

from functools import lru_cache
from struct import iter_unpack, pack

from . import scene_maps, visual_assets
from .rom import RomError
from .rom_profiles import NEXT108_SHA256
from .wild_encounters import HEADERS, HEADER_COUNT, HEADER_STRIDE


@lru_cache(maxsize=1)
def _fixed_encounters(ref):
    """Species fields used by native scripts and checked on project reopen."""
    from . import (native_dex_encounters as dex, native_dlc_end_encounters as dlc,
                   native_late_paradox_habitats as habitats, native_paradox_encounters as paradox,
                   native_gourgeist_sizes as sizes, native_gimmighoul_roaming as roaming,
                   native_squawkabilly_plumage as plumage, native_artisan_tea as tea,
                   native_tatsugiri_pose as pose, native_bisharp_evolution as bisharp)
    return scene_maps._protected(ref)[2], {
        *(site.wild_slot for site in (*dex.SITES, *dlc.SITES)),
        *(entry.former_slot for entry in (*paradox.METEOR, *paradox.MAUVILLE)),
        *(offset for site in dlc.PLACEMENTS for offset in (site.island, site.destination)),
        *(slot.offset for site in habitats.HABITATS for slot in (site.previous, site.destination)),
        sizes.FIELD, sizes.PUMPKABOO_TABLE + 4 * sizes.PUMPKABOO_SLOT + 2, roaming.FIELD,
        plumage.WILD_CELL, plumage.STOCK_DUPLICATE, tea.SLOT + 2, pose.WILD_CELL,
        bisharp.PAYLOAD + 4 * bisharp.SLOT + 2,
    }


def _land_rows(project, ref):
    wild = project.wild_encounters
    if wild is None:
        raise RomError("工程没有已核验的野外遭遇表。")
    rom = project.rom
    bounds, fixed = _fixed_encounters(ref)
    seen = {}
    names = {row["key"]: row["name"] for row in scene_maps.catalog(rom.data, reference=ref)}
    for index in range(HEADER_COUNT):
        at = HEADERS + index * HEADER_STRIDE
        if not any(rom.read(at + 4, 4)):
            continue
        info = rom.pointer(at + 4)
        actual = rom.pointer(info + 4)
        row = wild._tables.get(actual)
        group, number = rom.read(at, 2)
        map_id = f"{group}/{number}"
        seen[map_id] = seen.get(map_id, 0) + 1
        key = map_id if seen[map_id] == 1 else f"{map_id}-{seen[map_id]}"
        editable = bool(row and row["candidate_eligible"] and (group, number) in row["maps"])
        maps = [f"{g}/{m}" for g, m in row["maps"]] if editable else [map_id]
        # 36/21 also belongs to a native_stock_frame_tails_next77 checksum.
        locked = [i for i in range(12) if (pos := actual + i * 4 + 2) in fixed
                  or scene_maps._overlaps(bounds, pos, pos + 2) or 0xA19C18 <= pos < 0xA19C48]
        editable = editable and len(locked) < 12
        notice = "" if editable else "此表存在未核验引用或受剧情保护，仅供查阅。"
        if len(maps) > 1:
            notice = "以下地图共用该表，修改会同步生效。"
        yield dict(key=key, maps=maps, name=names.get(map_id, "未命名区域"), offset=actual, rate=rom.read(info, 1)[0],
                   group="陆地", editable=editable, notice=notice, locked=locked)


def _choices(metadata, table, maximum=None):
    return [dict(id=row["id"], name=row["name"]) for row in metadata.rows(table)
            if (maximum is None or row["id"] <= maximum)
            and not (table == "species" and row["id"] in (0, 412, 1199))
            and not (table == "items" and (row["id"] == 377 or 754 <= row["id"] <= 767
                                           or row["name"] in ("预留道具槽", "背包箭头（占位）", "暂无可读名称")))]


def _encounter(project, key, ref):
    item = next((entry for entry in _land_rows(project, ref) if entry["key"] == key), None)
    if not item:
        raise RomError("没有找到该地图的陆地遭遇表。")
    row = project.wild_encounters._tables.get(item["offset"])
    slots = list(iter_unpack("<BBH", project.rom.read(item["offset"], 48)))
    source = row["slots"] if row else slots
    item["slots"] = [dict(lo=lo, hi=hi, species=species, original=source[i][2],
                          locked=i in item["locked"])
                     for i, (lo, hi, species) in enumerate(slots)]
    locked = [str(i + 1) for i, slot in enumerate(item["slots"]) if slot["locked"]]
    if locked and item["editable"]:
        item["notice"] += "剧情、特殊形态或校验占用的槽位已锁定（" + "、".join(locked) + "）。"
    return item


def _check(workbench, kind):
    if (not workbench.project or workbench.map_checkpoint is None
            or workbench.rom_map.sha256 != NEXT108_SHA256):
        raise RomError("请打开 next108 标准工程或它的副本。当前工程无法核验资源地址。")
    if not isinstance(kind, str) or kind not in (*visual_assets.EDITORS, "encounter"):
        raise RomError("未知的资源类型。")
    return workbench.project, workbench.map_checkpoint


def read(workbench, kind, key=None):
    project, ref = _check(workbench, kind)
    data = project.rom.data
    if key is None:
        if kind == "encounter":
            rows = list(_land_rows(project, ref))
        else:
            rows = visual_assets.EDITORS[kind].catalog(data, reference=ref)
        return {"rows": rows}
    if kind == "encounter":
        item = _encounter(project, key, ref)
        item["choices"] = _choices(workbench.metadata, "species", project.wild_encounters._native_maximum())
        return item
    item = visual_assets.EDITORS[kind].detail(data, key, reference=ref)
    if kind == "scene":
        item["encounter"] = any(row["key"] == key for row in _land_rows(project, ref))
    elif kind == "team":
        item["choices"] = {table: _choices(workbench.metadata, table) for table in ("species", "items", "moves")}
    elif kind == "character" and key.startswith("front:"):
        item["teams"] = [dict(key=row["key"], name=row["name"]) for row in visual_assets.EDITORS["team"].catalog(data, reference=ref)
                         if row["artKey"] == key]
    return item


def apply(workbench, arguments):
    kind, key, payload = (arguments.get(k) for k in ("kind", "key", "payload"))
    project, ref = _check(workbench, kind)
    if kind != "encounter":
        visual_assets.apply(project, kind, key, payload, ref)
        return "修改已应用，可撤销。保存工程后可在下次打开时继续编辑。"

    item = _encounter(project, key, ref)
    if not item["editable"]:
        raise RomError(item["notice"])
    values = payload.get("species") if isinstance(payload, dict) else None
    maximum = project.wild_encounters._native_maximum()
    if (not isinstance(values, list) or len(values) != 12
            or any(type(v) is not int or not 1 <= v <= maximum or v in (412, 1199) for v in values)):
        raise RomError("请为 12 个遭遇槽位选择有效的物种。")
    if not {slot["original"] for slot in item["slots"]} <= set(values):
        raise RomError("原版表中的每种宝可梦至少需要保留一个槽位。")
    if any(slot.get("locked") and slot["species"] != value for slot, value in zip(item["slots"], values)):
        raise RomError("不能修改剧情或特殊形态占用的槽位。")
    if all(slot.get("species") == value for slot, value in zip(item["slots"], values)):
        raise RomError("没有可应用的变化。")
    with project.rom.transaction(f"野外遭遇 · {key}"):
        for i, species in enumerate(values):
            project.rom.write(item["offset"] + i * 4 + 2, pack("<H", species))
        # Native additions bind certain encounter slots to story events.
        errors = [i["message"] for i in project.validate() if i["severity"] == "error"]
        if errors:
            raise RomError("遭遇修改未通过工程校验，已回滚。" + errors[0])
    return "遭遇表已应用，等级与遭遇率保持不变。"
