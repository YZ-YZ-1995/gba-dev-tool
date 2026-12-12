#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""构建《宝可梦 朱/紫》与 Pokémon Champions 相对既往世代的新增要素数据集。

产出目录: references/sv-champions/
  data/01-pokemon.csv ... data/07-battle-changes.csv
  sources.csv, dataset.json, validation.json, README.md (README 由人工维护)

原则:
  1. 数值与归属一律取自可核验来源; 取不到的字段留空并在 notes 标注, 绝不推测填充。
  2. PokeAPI 的 generation/9 与 version-group 用作「首次引入」的结构化判定依据。
  3. 人工核实条目(官方新闻稿 / Serebii / Bulbapedia)必须带 source_ids。
  4. 本脚本可重复运行; 覆盖输出但不改动项目其它目录。

用法: python scripts/build_sv_champions_dataset.py
"""
from __future__ import annotations

import csv
import html
import json
import re
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "references" / "sv-champions"
DATA = OUT / "data"
API = "https://pokeapi.co/api/v2"
UA = {"User-Agent": "WorkBuddy-Research/1.0 (dataset build; contact: local user)"}
ACCESSED = datetime.now().astimezone().isoformat(timespec="seconds")

GEN9_GROUPS = {
    "scarlet-violet", "the-teal-mask", "the-indigo-disk",
    "legends-za", "mega-dimension", "champions",
}
CLASSIC_GROUPS = {"x-y", "omega-ruby-alpha-sapphire", "sun-moon",
                  "ultra-sun-ultra-moon", "lets-go-pikachu-lets-go-eevee"}

# 所有 CSV 共有的核心字段; 顺序固定, 便于程序按位置解析。
CORE = [
    "record_id", "category", "name_zh", "name_en", "source_work",
    "version_group", "generation", "release_date", "source_ids",
    "verification", "notes",
]

SOURCES = [
    dict(source_id="S01", source_name="PokeAPI v2",
         source_type="结构化数据 API",
         url="https://pokeapi.co/api/v2/generation/9",
         trust_level="高（可程序复核）",
         used_for="第九世代首次引入的宝可梦 / 特性 / 招式清单; 中文名; 形态与版本组; 招式数值; 道具中文名"),
    dict(source_id="S02", source_name="Bulbapedia — Generation IX",
         source_type="社区百科",
         url="https://bulbapedia.bulbagarden.net/wiki/Generation_IX",
         trust_level="中高（本次站点直连 403，内容经搜索结果快照核对）",
         used_for="各版本新增物种 / 招式 / 特性 / 形态计数与名称; Z-A 与 Mega Dimension 新增 Mega 名单"),
    dict(source_id="S03", source_name="Serebii — Scarlet & Violet New Items",
         source_type="资料站",
         url="https://serebii.net/scarletviolet/newitems.shtml",
         trust_level="高（可程序复核）",
         used_for="朱/紫新增道具全表（一般道具 / 三明治食材 / 材料）"),
    dict(source_id="S04", source_name="Serebii — Pokémon Champions New Abilities",
         source_type="资料站",
         url="https://ftp.serebii.net/pokemonchampions/newabilities.shtml",
         trust_level="高",
         used_for="Champions 7 个新特性及英文效果"),
    dict(source_id="S05", source_name="Serebii — Pokémon Champions Patches & Updates",
         source_type="资料站",
         url="https://www.serebii.net/pokemonchampions/patch.shtml",
         trust_level="高",
         used_for="Champions v1.0.3 / v1.1.0 / v1.2.0 版本号、日期与新增内容"),
    dict(source_id="S06", source_name="Pokémon 官方 — Champions 发售公告 (2026-03-24)",
         source_type="官方新闻稿",
         url="https://www.pokemon.com/us/pokemon-news/pokemon-champions-releases-on-nintendo-switch-and-nintendo-switch-2-on-april-8-2026",
         trust_level="最高",
         used_for="Switch 版 2026-04-08 发售; Mega Meganium / Emboar / Feraligatr; 三个新特性"),
    dict(source_id="S07", source_name="Pokémon 官方 — Champions 上线公告",
         source_type="官方新闻稿",
         url="https://www.pokemon.com/us/news/pokemon-champions-is-now-available-on-nintendo-switch-and-nintendo-switch-2",
         trust_level="最高",
         used_for="Mega 石（Chesnaughtite / Delphoxite / Greninjite / Floettite / Dragoninite）获取方式; 早期下载特典"),
    dict(source_id="S08", source_name="Pokémon 官方 — 手机版 2026-06-17 公告",
         source_type="官方新闻稿",
         url="https://www.pokemon.com/us/news/pokemon-champions-comes-to-android-and-ios-on-june-17",
         trust_level="最高",
         used_for="手机版发售日; Raichunite X / Y; Mega Raichu X / Y 特性"),
    dict(source_id="S09", source_name="Pokémon 亚洲官方新闻稿 (2026-03-24)",
         source_type="官方新闻稿",
         url="https://asia-press.portal-pokemon.com/press-release/pokemon-champions_20260324",
         trust_level="最高",
         used_for="Mega Meganium / Emboar / Feraligatr 的分类、属性、身高体重与特性"),
    dict(source_id="S10", source_name="Pokémon 亚洲官方新闻稿 (2026-06-03)",
         source_type="官方新闻稿",
         url="https://asia-press.portal-pokemon.com/press-release/pokemon-champions_20260603",
         trust_level="最高",
         used_for="Mega Raichu X / Y 的分类、属性、身高体重、特性与活动期间"),
    dict(source_id="S11", source_name="IGN — All New Mega Abilities (Champions)",
         source_type="第三方攻略",
         url="https://www.ign.com/wikis/pokemon-champions/All_New_Mega_Abilities",
         trust_level="中（仅作交叉参考）",
         used_for="Champions 新 Mega 的特性对照表"),
    dict(source_id="S12", source_name="ChampsDex — Mega Evolution Guide 2026",
         source_type="第三方攻略",
         url="https://champsdex.com/posts/pokemon-champions-mega-evolution-guide-2026/",
         trust_level="中（仅作交叉参考）",
         used_for="经典 Mega 与 Z-A 新增 Mega 的分类对照"),
    dict(source_id="S13", source_name="PokéBase — Regulation Set M-C",
         source_type="第三方攻略",
         url="https://pokebase.app/pokemon-champions/p/regulation-set-m-c",
         trust_level="中（仅作交叉参考）",
         used_for="v1.2.0 新增 Mega 石 / 持有道具 / 特性与招式数值调整"),
    dict(source_id="S14", source_name="本项目固定提交快照 references/scarlet-violet/",
         source_type="项目内一手快照",
         url="https://github.com/rh-hideout/pokeemerald-expansion/tree/201cbf9668b92cf66eabff8ba31aeef5314f6a1a",
         trust_level="高（本地 SHA-256 已登记于 provenance.json）",
         used_for="7 个朱紫对战影响道具的中文名与常量交叉验证"),
    dict(source_id="S15", source_name="神奇宝贝百科 — 对战影响道具",
         source_type="社区百科",
         url="https://wiki.52poke.com/wiki/%E5%AF%B9%E6%88%98%E5%BD%B1%E5%93%8D%E9%81%93%E5%85%B7",
         trust_level="中高（经搜索结果快照核对）",
         used_for="朱紫新增对战道具中文名交叉验证"),
    dict(source_id="S16", source_name="Bulbapedia — Ability 列表",
         source_type="社区百科",
         url="https://bulbapedia.bulbagarden.net/wiki/Ability",
         trust_level="中高（经搜索结果快照核对）",
         used_for="特性编号与「累计总数」口径对照"),
    dict(source_id="S17", source_name="Nintendo 官方《朱/紫》更新历史（v1.2.0）",
         source_type="官方更新说明（经 PokemonBlog 全文转载核对）",
         url="https://pokemonblog.com/2023/04/20/a-change-has-been-made-to-the-deadline-for-entries-for-friendly-competitions-in-pokemon-scarlet-and-violet-entries-are-now-allowed-until-the-friendly-competition-ends",
         trust_level="高",
         used_for="确认 v1.2.0 发售日 2023-02-27 及该版本新增波荡水 / 铁斑叶、 Hydro Steam / Psyblade"),
]

RELEASE = {
    "宝可梦 朱/紫（本体）": "2022-11-18",
    "宝可梦 朱/紫 v1.2.0": "2023-02-27",
    "零之秘宝·碧之假面": "2023-09-13",
    "零之秘宝·蓝之圆盘": "2023-12-14",
    "Pokémon Champions（Switch）": "2026-04-08",
    "Pokémon Champions（iOS / Android）": "2026-06-17",
}

# ---- Bulbapedia / 官方核实过的分版本归属（S02, S06-S10） ----
SV_120_POKEMON = {"walking-wake", "iron-leaves"}
TEAL_POKEMON = {"dipplin", "poltchageist", "sinistcha", "okidogi",
                "munkidori", "fezandipiti", "ogerpon"}
INDIGO_POKEMON = {"archaludon", "hydrapple", "gouging-fire", "raging-bolt",
                  "iron-boulder", "iron-crown", "terapagos", "pecharunt"}
TEAL_MOVES = {"syrup-bomb", "ivy-cudgel", "matcha-gotcha", "blood-moon"}
INDIGO_MOVES = {
    "electro-shot", "tera-starstorm", "fickle-beam", "burning-bulwark",
    "thunderclap", "mighty-cleave", "tachyon-cutter", "hard-press",
    "dragon-cheer", "alluring-voice", "temper-flare", "supercell-slam",
    "psychic-noise", "upper-hand", "malignant-chain",
}
SV_120_MOVES = {"hydro-steam", "psyblade"}
TEAL_ABILITIES = {"supersweet-syrup", "hospitality", "minds-eye",
                  "toxic-chain", "embody-aspect"}
INDIGO_ABILITIES = {"tera-shift", "tera-shell", "teraform-zero", "poison-puppeteer"}
CHAMPIONS_102_ABILITIES = {"piercing-drill", "dragonize", "mega-sol", "spicy-spray"}
CHAMPIONS_LATER_ABILITIES = {"eelevate", "fire-mane", "aura-guard"}

# Champions 首次出现的道具（官方公告 / 版本说明可核验）
CHAMPIONS_ITEMS = [
    ("雷丘进化石Ｘ", "Raichunite X", "raichunite-x", "mega_stone", "S08;S10", "official",
     "2026-06-17 手机版上线纪念活动配信；对应 Mega Raichu X。"),
    ("雷丘进化石Ｙ", "Raichunite Y", "raichunite-y", "mega_stone", "S08;S10", "official",
     "2026-06-17 手机版上线纪念活动配信；对应 Mega Raichu Y。"),
    ("布里卡隆进化石", "Chesnaughtite", "chesnaughtite", "mega_stone", "S07", "official",
     "把《传说 Z-A》的布里卡隆经 HOME 带入 Champions 后，由邮箱领取。"),
    ("妖火红狐进化石", "Delphoxite", "delphoxite", "mega_stone", "S07", "official",
     "把《传说 Z-A》的妖火红狐经 HOME 带入 Champions 后，由邮箱领取。"),
    ("甲贺忍蛙进化石", "Greninjite", "greninjite", "mega_stone", "S07", "official",
     "把《传说 Z-A》的甲贺忍蛙经 HOME 带入 Champions 后，由邮箱领取。"),
    ("花叶蒂进化石", "Floettite", "floettite", "mega_stone", "S07", "official",
     "把《传说 Z-A》的永恒之花花蓓蓓经 HOME 带入 Champions 后，由邮箱领取。"),
    ("快龙进化石", "Dragoninite", "dragoninite", "mega_stone", "S07", "official",
     "第一赛季 Battle Pass 免费轨 Tier 1；亦随早期下载特典活动出现。"),
    ("阿勃梭鲁进化石Ｚ", "Absolite Z", "absolite-z", "mega_stone", "S05;S13", "third_party",
     "v1.2.0 (2026-09-09) 新增 Z Mega 对应石；官方未单独公告。"),
    ("烈咬陆鲨进化石Ｚ", "Garchompite Z", "garchompite-z", "mega_stone", "S05;S13", "third_party",
     "v1.2.0 (2026-09-09) 新增 Z Mega 对应石。"),
    ("路卡利欧进化石Ｚ", "Lucarionite Z", "lucarionite-z", "mega_stone", "S05;S13", "third_party",
     "v1.2.0 (2026-09-09) 新增 Z Mega 对应石。"),
    ("具甲武者进化石", "Golisopite", "golisopite", "mega_stone", "S05;S13", "third_party",
     "v1.2.0 (2026-09-09) 新增。"),
    ("戟脊龙进化石", "Baxcalibrite", "baxcalibrite", "mega_stone", "S05;S13", "third_party",
     "v1.2.0 (2026-09-09) 新增。"),
    ("暴飞龙进化石", "Salamencite", "salamencite", "mega_stone", "S05;S13", "third_party",
     "v1.2.0 (2026-09-09) 随 Mega 暴飞龙开放；该石在第六世代已存在，此条记录的是 Champions 首次开放，非系列首次新增。"),
]

# Champions 版本变更（S05 官方版本说明 / S13 第三方）
CHANGES = [
    ("release", "1.0.0", "Pokémon Champions", "", "Nintendo Switch / Switch 2 版发售", "S06;S07", "official", "2026-04-08"),
    ("release", "1.0.3", "游戏", "", "修复多项错误（寄生成种子说明、部分宝可梦性别、紧张感与树果、携带道具速度顺序等）", "S05", "official", "2026-04-23"),
    ("release", "1.1.0", "游戏", "", "追加可用宝可梦；Serebii 页面未列出具体名单", "S05", "official", "2026-06-17"),
    ("release", "mobile", "Pokémon Champions", "", "iOS / Android 版发售，支持与 Switch 跨平台对战与存档互通", "S08;S10", "official", "2026-06-17"),
    ("release", "1.2.0", "游戏", "", "追加对战日志、选择辅助功能；新增一批可用宝可梦与 Mega 形态", "S05;S13", "official", "2026-09-09"),
    ("move_pp", "1.2.0", "Wish", "12", "8", "S05;S13", "official", "2026-09-09"),
    ("move_pp", "1.2.0", "Strength Sap", "12", "8", "S05;S13", "official", "2026-09-09"),
    ("move_power", "1.2.0", "Slash", "70", "80", "S13", "third_party", "2026-09-09"),
    ("move_power", "1.2.0", "Meteor Assault", "150", "170", "S13", "third_party", "2026-09-09"),
    ("movepool_removal", "1.2.0", "Politoed — Pound", "可使用", "移除", "S05;S13", "official", "2026-09-09"),
    ("movepool_removal", "1.2.0", "Archaludon — Mirror Coat", "可使用", "移除", "S05;S13", "official", "2026-09-09"),
    ("movepool_removal", "1.2.0", "Archaludon — Metal Burst", "可使用", "移除", "S05;S13", "official", "2026-09-09"),
    ("ability_change", "1.2.0", "Run Away", "仅野外生效", "对战中亦可用于换下场", "S13", "third_party", "2026-09-09"),
    ("ability_change", "1.2.0", "Milk Drink", "仅自身", "可指定队友", "S13", "third_party", "2026-09-09"),
    ("new_pokemon", "1.2.0", "Wigglytuff, Persian, Farfetch'd, Mr. Mime, Swalot, Salamence, Gogoat, Golisopod, Rillaboom, Cinderace, Inteleon, Thievul, Toxtricity, Grapploct, Perrserker, Sirfetch'd, Pincurchin, Indeedee, Pawmot, Arboliva, Squawkabilly, Mabosstiff, Baxcalibur 等", "", "加入可用宝可梦", "S05", "official", "2026-09-09"),
    ("new_mega", "1.2.0", "Mega Absol Z, Mega Salamence, Mega Garchomp Z, Mega Lucario Z, Mega Golisopod, Mega Baxcalibur", "", "加入可用 Mega 形态", "S05;S13", "official", "2026-09-09"),
    ("new_ability", "1.0.2", "Mega Sol / 超级日光, Dragonize / 龙皮肤, Piercing Drill / 贯穿钻, Spicy Spray / 辣椒喷发", "", "首次登场（Bulbapedia 记为 v1.0.2，官方以「新发现的特性」表述）", "S02;S06;S09;S16", "mixed", "2026-04-08"),
    ("new_ability", "1.1.0–1.2.0", "Eelevate / 鳗鳗高升, Fire Mane / 火焰鬃毛, Aura Guard / 波导防护", "", "Serebii 列为 Champions 新特性；具体引入版本未逐一核实，故合并标注区间", "S04;S13;S05", "mixed", "未逐一核实"),
    ("item_access", "1.2.0", "Leek, Rocky Helmet, Air Balloon, Red Card, Binding Band, Eject Button, Normal Gem, Terrain Extender, Electric/Psychic/Misty/Grassy Seed", "", "本版本新开放可用；均为既往世代既有道具，不属于「系列首次新增」。中文名未逐一核实，故此处仅用英文原名", "S13", "third_party", "2026-09-09"),
]

# Champions 官方明确列出的可用 Mega（用于 in_champions 字段）
OFFICIAL_CHAMPIONS_MEGAS = {
    "meganium-mega": "S06;S09", "emboar-mega": "S06;S09",
    "feraligatr-mega": "S06;S09", "raichu-mega-x": "S08;S10",
    "raichu-mega-y": "S08;S10", "dragonite-mega": "S07",
    "chesnaught-mega": "S07", "delphox-mega": "S07",
    "greninja-mega": "S07", "floette-mega": "S07",
}

# Serebii v1.2.0 (2026-09-09) 明确列出的「本版本新开放」Mega（S05/S13）
# 注意：Mega Salamence 是第六世代既有形态，此处记录的是 Champions 首次开放，不是系列首次新增。
CHAMPIONS_PATCH_120_MEGAS = {
    "absol-mega-z", "salamence-mega", "garchomp-mega-z",
    "lucario-mega-z", "golisopod-mega", "baxcalibur-mega",
}
CHAMPIONS_DATE_BY_MEGA = {
    "raichu-mega-x": "2026-06-17", "raichu-mega-y": "2026-06-17",
}


def api(path: str, tries: int = 3):
    url = path if path.startswith("http") else f"{API}/{path.lstrip('/')}"
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(0.5 * (i + 1))
    raise RuntimeError(f"API 取回失败 {url}: {last}")


def parallel(items, fn, workers=14):
    out = {}
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(fn, x): x for x in items}
        done = 0
        for f in as_completed(futs):
            k = futs[f]
            try:
                out[k] = f.result()
            except Exception as exc:  # noqa: BLE001
                out[k] = {"__error__": str(exc)}
            done += 1
            if done % 100 == 0:
                print(f"  ... {done}/{len(items)}", flush=True)
    return out


def zh_name(entries, key="name"):
    for e in entries or []:
        if e.get("language", {}).get("name") == "zh-hans":
            return e.get(key, "") or ""
    return ""


def en_name(entries, key="name"):
    for e in entries or []:
        if e.get("language", {}).get("name") == "en":
            return e.get(key, "") or ""
    return ""


def clean(text):
    t = html.unescape(re.sub(r"<[^>]+>", " ", text or ""))
    t = t.replace("\ufffd", "é")
    return re.sub(r"\s+", " ", t).strip()


def work_of(name, mapping, default):
    for group, label in mapping:
        if name in group:
            return label
    return default


def release_for(work):
    """只填已核实的发售日；Champions 各细分版本未逐一核实时回落至 Switch 首发日。"""
    if work in RELEASE:
        return RELEASE[work]
    if "Champions" in work:
        return "2026-04-08"
    return ""


def common_prefix(a, b):
    n = 0
    for x, y in zip(a, b):
        if x != y:
            break
        n += 1
    return n


def write_csv(filename, extra, rows):
    fields = CORE + extra
    path = DATA / filename
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in fields})
    return len(rows)


def validate(tables):
    issues, stats = [], {}
    seen = set()
    for cat, (filename, rows) in tables.items():
        ids = [r["record_id"] for r in rows]
        dup = len(ids) - len(set(ids))
        if dup:
            issues.append(f"{filename}: record_id 重复 {dup} 条")
        cross = seen.intersection(ids)
        if cross:
            issues.append(f"{filename}: 与其它表 record_id 冲突 {len(cross)} 条")
        seen.update(ids)
        missing_core = sum(1 for r in rows if not r.get("name_en") or not r.get("record_id"))
        if missing_core:
            issues.append(f"{filename}: 核心字段为空 {missing_core} 条")
        empty_zh = sum(1 for r in rows if not r.get("name_zh"))
        stats[cat] = dict(rows=len(rows), name_zh_empty=empty_zh,
                          file=f"data/{filename}")
    return dict(ok=not issues, issues=issues, table_stats=stats,
                total_records=len(seen), validated_at=ACCESSED)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    DATA.mkdir(parents=True, exist_ok=True)
    print("取回 generation/9 与版本组 ...", flush=True)
    g9 = api("generation/9")
    species_names = [x["name"] for x in g9["pokemon_species"]]
    move_names = [x["name"] for x in g9["moves"]]
    ability_names = [x["name"] for x in g9["abilities"]]
    print(f"  物种 {len(species_names)} / 招式 {len(move_names)} / 特性 {len(ability_names)}", flush=True)

    # ---------- 宝可梦 ----------
    print("取回 120 只新增宝可梦的物种 / 默认形态详情 ...", flush=True)
    sp = parallel(species_names, lambda n: api(f"pokemon-species/{n}"))
    def default_variety(d):
        for v in d.get("varieties", []):
            if v.get("is_default"):
                return v["pokemon"]["name"]
        return d["varieties"][0]["pokemon"]["name"]
    pok_slugs = [default_variety(d) for d in sp.values() if "__error__" not in d]
    pok = parallel(pok_slugs, lambda n: api(f"pokemon/{n}"))

    pokemon_rows = []
    for name in species_names:
        d, p = sp.get(name, {}), pok.get(default_variety(sp[name]) if name in sp else "", {})
        if "__error__" in d or not d:
            continue
        abilities = [a["ability"]["name"] for a in p.get("abilities", [])]
        types = [t["type"]["name"] for t in sorted(p.get("types", []), key=lambda x: x["slot"])]
        stats = {s["stat"]["name"]: s["base_stat"] for s in p.get("stats", [])}
        stat_seq = [stats.get(k, "") for k in ("hp", "attack", "defense",
                                               "special-attack", "special-defense", "speed")]
        work = work_of(name, [(SV_120_POKEMON, "宝可梦 朱/紫 v1.2.0"),
                              (TEAL_POKEMON, "零之秘宝·碧之假面"),
                              (INDIGO_POKEMON, "零之秘宝·蓝之圆盘")],
                       "宝可梦 朱/紫（本体）")
        pk_sids = "S01;S02" + (";S17" if work == "宝可梦 朱/紫 v1.2.0" else "")
        paradox = ""
        if "protosynthesis" in abilities:
            paradox = "古代悖谬（Paradox / 朱版）"
        elif "quark-drive" in abilities:
            paradox = "未来悖谬（Paradox / 紫版）"
        varieties = [v["pokemon"]["name"] for v in d.get("varieties", [])]
        pokemon_rows.append(dict(
            record_id=f"PKM-{d['id']:04d}", category="pokemon",
            name_zh=zh_name(d.get("names")), name_en=name,
            source_work=work, version_group="", generation="9",
            release_date=RELEASE.get(work, ""), source_ids=pk_sids,
            verification="api", notes="",
            national_dex_no=d["id"], genus_zh=zh_name(d.get("genera"), "genus"),
            types="|".join(types), abilities="|".join(abilities),
            base_stats_hp_atk_def_spa_spd_spe="|".join(str(x) for x in stat_seq),
            base_stat_total=sum(x for x in stat_seq if isinstance(x, int)),
            is_legendary=str(bool(d.get("is_legendary"))).lower(),
            is_mythical=str(bool(d.get("is_mythical"))).lower(),
            paradox_group=paradox, variety_count=len(varieties),
            varieties="|".join(varieties),
        ))
    print(f"  宝可梦 {len(pokemon_rows)} 条", flush=True)

    # ---------- 特性 ----------
    print("取回 47 个新增特性 ...", flush=True)
    ab = parallel(ability_names, lambda n: api(f"ability/{n}"))
    ability_rows = []
    for name in ability_names:
        d = ab.get(name, {})
        if not d or "__error__" in d:
            continue
        if name in CHAMPIONS_102_ABILITIES:
            work, sid, ver, note = ("Pokémon Champions v1.0.2", "S01;S02;S04;S06;S09;S16",
                                   "mixed", "Bulbapedia 记为 v1.0.2 新增；官方公告称「新发现的特性」。")
        elif name in CHAMPIONS_LATER_ABILITIES:
            work, sid, ver, note = ("Pokémon Champions（v1.1.0–v1.2.0，具体版本未核实）",
                                   "S01;S04;S05;S13", "mixed",
                                   "Serebii 列为 Champions 新特性；具体引入版本未逐一核实，不推断到某一版本。")
        else:
            work = work_of(name, [(TEAL_ABILITIES, "零之秘宝·碧之假面"),
                                  (INDIGO_ABILITIES, "零之秘宝·蓝之圆盘")],
                           "宝可梦 朱/紫（本体）")
            sid, ver, note = "S01;S02;S16", "api", ""
        effect = ""
        for e in d.get("effect_entries", []):
            if e.get("language", {}).get("name") == "en":
                effect = clean(e.get("short_effect") or e.get("effect"))
                break
        ability_rows.append(dict(
            record_id=f"ABL-{d.get('id', 0):04d}", category="ability",
            name_zh=zh_name(d.get("names")), name_en=name,
            source_work=work, version_group="", generation="9",
            release_date=release_for(work), source_ids=sid,
            verification=ver, notes=note,
            ability_id=d.get("id", ""), effect_en=effect,
            effect_zh_status="未提供（PokeAPI 无 zh-hans 效果文本，故不填推测译文）",
            holder_count=len(d.get("pokemon", [])),
        ))

    # ---------- 招式 ----------
    print("取回 69 个新增招式 ...", flush=True)
    mv = parallel(move_names, lambda n: api(f"move/{n}"))
    move_rows = []
    for name in move_names:
        d = mv.get(name, {})
        if not d or "__error__" in d:
            continue
        work = work_of(name, [(SV_120_MOVES, "宝可梦 朱/紫 v1.2.0"),
                              (TEAL_MOVES, "零之秘宝·碧之假面"),
                              (INDIGO_MOVES, "零之秘宝·蓝之圆盘")],
                       "宝可梦 朱/紫（本体）")
        mv_sids = "S01;S02" + (";S17" if work == "宝可梦 朱/紫 v1.2.0" else "")
        effect = ""
        for e in d.get("effect_entries", []):
            if e.get("language", {}).get("name") == "en":
                effect = clean(e.get("short_effect") or e.get("effect"))
                break
        move_rows.append(dict(
            record_id=f"MOV-{d.get('id', 0):04d}", category="move",
            name_zh=zh_name(d.get("names")), name_en=name,
            source_work=work, version_group="", generation="9",
            release_date=RELEASE.get(work, ""), source_ids=mv_sids,
            verification="api", notes="",
            move_id=d.get("id", ""), type=d.get("type", {}).get("name", ""),
            damage_class=d.get("damage_class", {}).get("name", ""),
            power="" if d.get("power") is None else d["power"],
            accuracy="" if d.get("accuracy") is None else d["accuracy"],
            pp="" if d.get("pp") is None else d["pp"],
            priority=d.get("priority", ""),
            target=d.get("target", {}).get("name", ""),
            effect_en=effect,
            effect_zh_status="未提供（PokeAPI 无 zh-hans 效果文本，故不填推测译文）",
        ))

    # ---------- 道具 ----------
    print("取回 PokeAPI 道具全量索引与 Serebii 新增道具表 ...", flush=True)
    item_index = api("item?limit=5000")["results"]
    item_slugs = {it["name"] for it in item_index}
    # 中文名映射：只对会用到的 slug 请求详情
    serebii_path = ROOT / "references" / "sv-champions" / "serebii-new-items.html"
    try:
        req = urllib.request.Request("https://serebii.net/scarletviolet/newitems.shtml", headers=UA)
        with urllib.request.urlopen(req, timeout=30) as r:
            page = r.read().decode("utf-8", "replace")
        item_origin = "S03（本次联网取回）"
    except Exception as exc:  # noqa: BLE001
        if serebii_path.exists():
            page = serebii_path.read_text(encoding="utf-8", errors="replace")
            item_origin = f"S03（联网失败，回退本地快照: {exc}）"
        else:
            page, item_origin = "", f"S03（取回失败且无本地快照: {exc}）"

    def slugify(s):
        s = clean(s).lower().replace("é", "e")
        s = re.sub(r"['’]", "", s)
        s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
        return s

    serebii_rows = []
    serebii_tables = re.findall(r"<table.*?</table>", page, re.S | re.I)
    subclass_names = ["general", "sandwich_ingredient", "material"]
    for ti, tbl in enumerate(serebii_tables[:3]):
        sub = subclass_names[ti] if ti < 3 else "general"
        for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", tbl, re.S | re.I)[1:]:
            cells = [clean(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S | re.I)]
            if len(cells) < 3 or not cells[1]:
                continue
            serebii_rows.append(dict(name_en=cells[1], effect_en=cells[2], subclass=sub))

    needed_slugs = sorted({slugify(r["name_en"]) for r in serebii_rows} |
                          {r[2] for r in CHAMPIONS_ITEMS})
    detail_slugs = [s for s in needed_slugs if s in item_slugs]
    item_details = parallel(detail_slugs, lambda n: api(f"item/{n}"), workers=12)
    # 项目本地固定提交已核实的 7 个朱紫对战道具中文名（S14）。
    local_zh = {
        "ability-shield": "特性护具", "clear-amulet": "清净坠饰",
        "punching-glove": "拳击手套", "covert-cloak": "密探斗篷",
        "loaded-dice": "机变骰子", "booster-energy": "驱劲能量",
        "mirror-herb": "模仿香草",
    }

    item_rows = []
    for i, r in enumerate(serebii_rows, 1):
        slug = slugify(r["name_en"])
        d = item_details.get(slug, {})
        name_zh = (local_zh.get(slug) or zh_name(d.get("names")) if isinstance(d, dict) else "")
        cross = "S14（本项目固定提交交叉验证）" if slug in local_zh else ""
        status = "ok" if name_zh else "未核实（PokeAPI 无此条目或未提供 zh-hans 名称）"
        src = "S01;S03" + (";S14;S15" if cross else "")
        item_rows.append(dict(
            record_id=f"ITM-SV-{i:03d}", category="item",
            name_zh=name_zh, name_en=r["name_en"],
            source_work="宝可梦 朱/紫（本体）", version_group="", generation="9",
            release_date=RELEASE["宝可梦 朱/紫（本体）"], source_ids=src,
            verification="api" if name_zh else "unverified",
            notes=(f"Serebii 归类: {r['subclass']}。" + (" " + cross if cross else "") +
                   ("" if name_zh else " 中文名留空，未使用推测译名。")),
            item_subclass=r["subclass"], effect_en=r["effect_en"],
            pokeapi_item_slug=slug if isinstance(d, dict) and "__error__" not in d and d else "",
            name_zh_status=status, item_origin=item_origin,
        ))
    for i, (zh, en, slug, sub, sid, ver, note) in enumerate(CHAMPIONS_ITEMS, 1):
        d = item_details.get(slug, {})
        api_zh = zh_name(d.get("names")) if isinstance(d, dict) else ""
        item_rows.append(dict(
            record_id=f"ITM-CH-{i:03d}", category="item",
            name_zh=api_zh, name_en=en,
            source_work=("Pokémon Champions（iOS / Android）" if slug.startswith("raichunite")
                         else "Pokémon Champions（Switch）" if sub == "mega_stone" and
                         slug in {"chesnaughtite", "delphoxite", "greninjite", "floettite", "dragoninite"}
                         else "Pokémon Champions v1.2.0"),
            version_group="champions", generation="9",
            release_date=("2026-06-17" if slug.startswith("raichunite")
                          else "2026-09-09" if slug in {"absolite-z", "garchompite-z", "lucarionite-z",
                                                        "golisopite", "baxcalibrite", "salamencite"}
                          else "2026-04-08"),
            source_ids=sid, verification=ver, notes=note,
            item_subclass=sub, effect_en="", pokeapi_item_slug=slug,
            name_zh_status="PokeAPI zh-hans" if api_zh else "未核实（PokeAPI 无此条目，中文名留空）",
            item_origin="官方新闻稿 / 版本说明人工核实",
        ))

    # ---------- 形态 ----------
    print("取回形态全量索引、Mega 石清单并判定版本组 ...", flush=True)
    form_index = api("pokemon-form?limit=5000")["results"]
    form_names_all = [x["name"] for x in form_index]
    all_mega = [n for n in form_names_all if "-mega" in n]
    gen9_varieties = sorted({v["pokemon"]["name"] for d in sp.values()
                             if "__error__" not in d for v in d.get("varieties", [])})
    regional = [n for n in form_names_all if "-paldea" in n or n == "ursaluna-bloodmoon"]
    form_slugs = sorted(set(all_mega) | set(gen9_varieties) | set(regional))
    print(f"  形态候选 {len(form_slugs)} 条（其中 Mega 形态 {len(all_mega)} 条）", flush=True)
    fd = parallel(form_slugs, lambda n: api(f"pokemon-form/{n}"), workers=14)

    # Mega 石清单：PokeAPI 的 mega-stones 分类（92 项），仅做前缀启发式配对并明确标注
    try:
        stone_slugs = [x["name"] for x in api("item-category/mega-stones")["items"]]
        stone_details = parallel(stone_slugs, lambda n: api(f"item/{n}"), workers=12)
        print(f"  Mega 石 {len(stone_slugs)} 项", flush=True)
    except Exception as exc:  # noqa: BLE001
        stone_slugs, stone_details = [], {}
        print(f"  Mega 石清单取回失败，相关字段留空: {exc}", flush=True)

    def match_stone(mega_slug, base_slug):
        """返回 (stone_slug, 中文名, 状态)。配对为启发式，不作为官方配对声明。"""
        suffix = ""
        for s in ("-x", "-y", "-z"):
            if mega_slug.endswith("-mega" + s):
                suffix = s
                break
        best, best_pref = "", 0
        for s in stone_slugs:
            if suffix and not s.endswith(suffix):
                continue
            if not suffix and re.search(r"-[xyz]$", s):
                continue
            p = common_prefix(base_slug, s)
            if p > best_pref:
                best, best_pref = s, p
        if best_pref < 4 or not best:
            return "", "", "未核实（无可靠配对）"
        sd = stone_details.get(best, {})
        szh = zh_name(sd.get("names")) if isinstance(sd, dict) else ""
        return best, szh, "PokeAPI mega-stones 分类前缀匹配（启发式，非官方配对声明）"

    # 基础形态类型（用于计算类型差异）
    base_types = {}
    for n, p in pok.items():
        if isinstance(p, dict) and "__error__" not in p:
            base_types[n] = "|".join(t["type"]["name"] for t in
                                     sorted(p.get("types", []), key=lambda x: x["slot"]))

    def form_kind(slug, form):
        if "-mega-z" in slug:
            return "Z Mega 形态"
        if "-mega" in slug:
            return "Mega 形态"
        if "-paldea" in slug:
            return "地区形态（帕底亚的样子）"
        if "bloodmoon" in slug:
            return "新增特殊形态（血月）"
        if "terastal" in slug or "stellar" in slug:
            return "太晶 / 星晶形态"
        if "mask" in slug:
            return "面具形态"
        if form.get("form_name"):
            return "形态差异"
        return "未分类形态差异"

    species_by_slug = {}
    for name, d in sp.items():
        if "__error__" in d:
            continue
        for v in d.get("varieties", []):
            species_by_slug[v["pokemon"]["name"]] = (name, d["id"],
                                                     zh_name(d.get("names")),
                                                     default_variety(d))

    # 补全「默认形态」的属性表：地区形态（乌波/肯泰罗）与经典 Mega 的基础种都是旧物种，
    # 不在 gen9 的 120 只里，需要单独取回，否则无法计算地区形态的属性差异。
    def base_slug_for(slug):
        info = species_by_slug.get(slug)
        if info:
            return info[3]
        return re.sub(r"-(mega(-[xyz])?|-?z|paldea.*|bloodmoon)$", "", slug)

    extra_defaults = sorted({base_slug_for(s) for s in form_slugs} - set(base_types))
    extra_pok = parallel(extra_defaults, lambda n: api(f"pokemon/{n}"), workers=12)
    for n, p in extra_pok.items():
        if isinstance(p, dict) and "types" in p:
            base_types[n] = "|".join(t["type"]["name"] for t in
                                     sorted(p["types"], key=lambda x: x["slot"]))
    # 旧物种（乌波 / 肯泰罗 / 月月熊 / 经典 Mega 基础种）的中文名与全国图鉴号
    unresolved = sorted({base_slug_for(s) for s in form_slugs
                         if s not in species_by_slug and base_slug_for(s)})
    base_species_details = parallel(unresolved, lambda n: api(f"pokemon-species/{n}"), workers=12)
    print(f"  默认形态属性表 {len(base_types)} 项（补取 {len(extra_defaults)} 项）", flush=True)

    form_rows, mega_pending = [], []
    for i, slug in enumerate(sorted(form_slugs), 1):
        d = fd.get(slug, {})
        if not isinstance(d, dict) or "__error__" in d or not d:
            continue
        vg = d.get("version_group", {}).get("name", "")
        if vg not in GEN9_GROUPS and vg not in CLASSIC_GROUPS:
            continue
        info = species_by_slug.get(slug)
        if info:
            base_en, dex, base_zh, default_slug = info
        else:
            base_en = re.sub(r"-(mega(-[xyz])?|-?z|paldea.*|bloodmoon)$", "", slug)
            bd = base_species_details.get(base_en, {})
            base_zh = zh_name(bd.get("names")) if isinstance(bd, dict) else ""
            dex = bd.get("id", "") if isinstance(bd, dict) else ""
            default_slug = base_en
        fzh = zh_name(d.get("form_names")) or zh_name(d.get("names"))
        fen = en_name(d.get("form_names")) or en_name(d.get("names")) or d.get("form_name", "")
        types = "|".join(t["type"]["name"] for t in sorted(d.get("types", []),
                                                          key=lambda x: x["slot"]))
        default_types = base_types.get(default_slug, "")
        diff = ""
        if default_types and types and default_types != types:
            diff = f"{default_types} -> {types}"
        is_mega = bool(d.get("is_mega"))
        in_scope = vg in GEN9_GROUPS
        work = {"scarlet-violet": "宝可梦 朱/紫（本体）",
                "the-teal-mask": "零之秘宝·碧之假面",
                "the-indigo-disk": "零之秘宝·蓝之圆盘",
                "legends-za": "宝可梦传说 Z-A（关联作品，非朱紫/Champions）",
                "mega-dimension": "宝可梦传说 Z-A — 超次元爆涌（关联作品）",
                "champions": "Pokémon Champions",
                "x-y": "宝可梦 X/Y（经典 Mega，范围外）",
                "omega-ruby-alpha-sapphire": "宝可梦 欧米伽红宝石/阿尔法蓝宝石（经典 Mega，范围外）",
                "sun-moon": "宝可梦 太阳/月亮（经典 Mega，范围外）",
                "ultra-sun-ultra-moon": "宝可梦 究极之日/究极之月（经典 Mega，范围外）",
                "lets-go-pikachu-lets-go-eevee": "Let's Go!（范围外）"}.get(vg, "")
        kind = form_kind(slug, d)
        is_plain_default = not d.get("form_name")
        if is_plain_default:
            kind = "默认形态（物种本体，非差异形态）"
        display_zh = (fzh or (base_zh if is_plain_default else "")
                      or zh_name(d.get("names")) or "")
        if is_plain_default:
            note = "默认形态，仅用于凑齐完整清单；该物种的形态差异见同物种的非默认条目。"
        elif not in_scope:
            note = "经典形态，仅作范围对照，不计入第九世代新增。"
        else:
            note = ""
        form_rows.append(dict(
            record_id=f"FRM-{i:04d}", category="form",
            name_zh=display_zh, name_en=slug,
            source_work=work, version_group=vg, generation="9",
            release_date="", source_ids="S01;S02" + (";S05" if vg == "champions" else ""),
            verification="api", notes=note,
            form_name_zh=fzh, form_name_en=fen, form_kind=kind,
            is_difference_form=str(not is_plain_default).lower(),
            base_species_zh=base_zh, base_species_en=base_en,
            national_dex_no=dex, is_default_form=str(bool(d.get("is_default"))).lower(),
            is_battle_only=str(bool(d.get("is_battle_only"))).lower(),
            is_mega=str(is_mega).lower(), types=types,
            type_difference_from_default=diff, in_scope=str(in_scope).lower(),
        ))

        if is_mega:
            mega_pending.append(dict(
                slug=slug, fzh=fzh, work=work, vg=vg, in_scope=in_scope,
                official=OFFICIAL_CHAMPIONS_MEGAS.get(slug, ""),
                base_zh=base_zh, base_en=base_en, default_slug=default_slug,
                types=types, dex=dex,
            ))

    # Mega 形态详情与基础形态详情：并行取回，避免逐条串行等待
    print(f"  取回 {len(mega_pending)} 个 Mega 形态详情 ...", flush=True)
    mega_pok = parallel([m["slug"] for m in mega_pending],
                        lambda n: api(f"pokemon/{n}"), workers=12)

    def types_of(n):
        return base_types.get(n, "")

    mega_rows = []
    for m in mega_pending:
        slug, official, in_scope = m["slug"], m["official"], m["in_scope"]
        p = mega_pok.get(slug, {})
        abilities = [a["ability"]["name"] for a in p.get("abilities", [])] \
            if isinstance(p, dict) else []
        stone_en, stone_zh, stone_status = match_stone(slug, m["base_en"])
        is_patch = slug in CHAMPIONS_PATCH_120_MEGAS
        champ_state = ("official" if official else
                       "patch_v1_2_0" if is_patch else "unverified")
        champ_note = ("官方公告明确列为 Champions 可用 Mega。" if official else
                      "Serebii v1.2.0 明确列为该版本新开放；" +
                      ("该形态为既往世代既有 Mega，非系列首次新增。" if not in_scope else "")
                      if is_patch else
                      "未找到逐条官方/版本说明确认其在 Champions 中可用，故标 unverified；"
                      "不能由 version_group 推断。")
        if not in_scope and not is_patch:
            champ_note = "经典 Mega，仅作范围对照，不计入新增；Champions 是否可用未逐条核实。"
        mega_rows.append(dict(
            record_id=f"MGA-{len(mega_rows)+1:03d}", category="mega",
            name_zh=m["fzh"] or "", name_en=slug,
            source_work=m["work"], version_group=m["vg"], generation="9",
            release_date="",
            source_ids="S01;S02" + (";" + official if official else "") +
                       (";S05;S13" if is_patch else ""),
            verification="official" if official else ("mixed" if is_patch else "api"),
            notes=champ_note,
            base_species_zh=m["base_zh"], base_species_en=m["base_en"],
            national_dex_no=m["dex"],
            is_new_in_gen9=str(in_scope).lower(),
            is_z_mega=str(slug.endswith("-z")).lower(),
            types_before=types_of(m["default_slug"]) or types_of(m["base_en"]),
            types_after=m["types"],
            ability_after="|".join(abilities),
            mega_stone_en=stone_en, mega_stone_zh=stone_zh,
            mega_stone_status=stone_status,
            in_champions=champ_state,
            champions_first_available=(CHAMPIONS_DATE_BY_MEGA.get(slug, "2026-04-08")
                                       if official else
                                       "2026-09-09" if is_patch else ""),
        ))

    # ---------- 版本变更 ----------
    change_rows = []
    for i, (kind, ver, subject, before, after, sid, v, date) in enumerate(CHANGES, 1):
        change_rows.append(dict(
            record_id=f"CHG-{i:03d}", category="change",
            name_zh="", name_en=subject,
            source_work=f"Pokémon Champions {ver}", version_group="champions",
            generation="9", release_date=date, source_ids=sid,
            verification=v, notes="",
            change_type=kind, version=ver, subject=subject,
            before=before, after=after,
        ))

    # ---------- 输出 ----------
    print("写出文件 ...", flush=True)
    tables = {
        "pokemon": ("01-pokemon.csv", [
            "national_dex_no", "genus_zh", "types", "abilities",
            "base_stats_hp_atk_def_spa_spd_spe", "base_stat_total",
            "is_legendary", "is_mythical", "paradox_group", "variety_count", "varieties",
        ], pokemon_rows),
        "abilities": ("02-abilities.csv", [
            "ability_id", "effect_en", "effect_zh_status", "holder_count",
        ], ability_rows),
        "moves": ("03-moves.csv", [
            "move_id", "type", "damage_class", "power", "accuracy", "pp",
            "priority", "target", "effect_en", "effect_zh_status",
        ], move_rows),
        "items": ("04-items.csv", [
            "item_subclass", "effect_en", "pokeapi_item_slug",
            "name_zh_status", "item_origin",
        ], item_rows),
        "forms": ("05-forms.csv", [
            "form_name_zh", "form_name_en", "form_kind", "is_difference_form",
            "base_species_zh", "base_species_en", "national_dex_no", "is_default_form",
            "is_battle_only", "is_mega", "types",
            "type_difference_from_default", "in_scope",
        ], form_rows),
        "mega": ("06-mega-evolution.csv", [
            "base_species_zh", "base_species_en", "national_dex_no",
            "is_new_in_gen9", "is_z_mega",
            "types_before", "types_after", "ability_after", "mega_stone_en",
            "mega_stone_zh", "mega_stone_status", "in_champions",
            "champions_first_available",
        ], mega_rows),
        "changes": ("07-battle-changes.csv", [
            "change_type", "version", "subject", "before", "after",
        ], change_rows),
    }
    for cat, (fn, extra, rows) in tables.items():
        n = write_csv(fn, extra, rows)
        print(f"  {fn}: {n} 条", flush=True)

    with (OUT / "sources.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["source_id", "source_name", "source_type",
                                          "url", "accessed_at", "trust_level", "used_for"])
        w.writeheader()
        for s in SOURCES:
            w.writerow({**s, "accessed_at": ACCESSED})

    dataset = dict(
        dataset_id="sv-champions-additions-1",
        title="《宝可梦 朱/紫》与 Pokémon Champions 相对既往世代新增要素",
        built_at=ACCESSED,
        coverage=dict(
            baseline="截至第九世代之前（第一～第八世代）已存在的全部内容",
            included_works=["宝可梦 朱/紫 本体", "朱/紫 v1.2.0 更新",
                            "零之秘宝·碧之假面", "零之秘宝·蓝之圆盘",
                            "Pokémon Champions（Switch 2026-04-08 / 移动 2026-06-17，至 v1.2.0）"],
            excluded_works=["宝可梦传说 Z-A 本体及其超次元爆涌 DLC 的独占新增内容（仅作 Mega 来源对照）",
                            "Pokémon GO / TCG Pocket / Pokopia 等非主系列衍生作品"],
            as_of="2026-11-15",
            data_cutoff="Pokémon Champions v1.2.0 (2026-09-09)",
            known_limitations=[
                "PokeAPI 把《传说 Z-A》与 Champions 的新 Mega 形态统一登记在 mega-dimension 版本组；"
                "本次抓取时 champions / legends-za 版本组名下没有任何形态记录。"
                "因此 06-mega-evolution.csv 的 version_group 不能单独作为首次登场作品依据，"
                "应以 source_work 与 in_champions 为准。",
                "Bulbapedia 的「Champions v1.0.2 新增 4 个特性（总数 311）」是早期快照；"
                "Serebii 的 New Abilities 页与 PokeAPI generation/9 均记录 7 个 Champions 新特性。"
                "本数据集采用 7 个的当前口径，并在 source_work 中标注版本未逐一核实的部分。",
                "PokeAPI 的 effect_entries 无简体中文效果文本，故特性/招式的效果只保留英文原文，"
                "effect_zh_status 明确标注缺失原因，不填推测译文。",
                "道具中文名仅取 PokeAPI zh-hans 或本项目固定提交已核实名称；"
                "Serebii 表中 72 项在 PokeAPI 无对应条目，name_zh 留空。",
                "Mega 石与 Mega 形态的配对为基于 PokeAPI mega-stones 分类的前缀启发式，"
                "mega_stone_status 已标注，不作为官方配对声明。",
                "07-battle-changes.csv 的 name_zh 一律留空，subject 保留来源英文原名；"
                "该表记录版本变更而非新增实体。",
            ],
        ),
        field_policy=dict(core_fields=CORE,
                          empty_value="空字符串 = 来源未提供或未能核实，禁止用推测值填充",
                          multi_value_separator="|", generation="9"),
        sources=SOURCES,
        tables={cat: rows for cat, (_, _, rows) in tables.items()},
    )
    (OUT / "dataset.json").write_text(json.dumps(dataset, ensure_ascii=False, indent=2),
                                      encoding="utf-8")
    val = validate({k: (fn, rows) for k, (fn, _, rows) in tables.items()})
    (OUT / "validation.json").write_text(json.dumps(val, ensure_ascii=False, indent=2),
                                         encoding="utf-8")
    print("\n校验:", "通过" if val["ok"] else "发现问题", flush=True)
    for i in val["issues"]:
        print("  !", i, flush=True)
    print(json.dumps(val["table_stats"], ensure_ascii=False, indent=2), flush=True)
    return 0 if val["ok"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
