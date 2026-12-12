"""Command line interface for the same project engine used by the GUI."""

import argparse
import hashlib
import json
from pathlib import Path
import sys

from .rom import RomError, RomImage
from .project import Project


def number(value):
    return int(value, 0)


def parser():
    p = argparse.ArgumentParser(
        description="究极绿宝石开发工具（支持已核实的究极绿宝石 5.5 基准）",
        epilog="源码目录中的审计、验证和装配工具见 python -B run.py tools --help。",
    )
    sub = p.add_subparsers(dest="command")
    for name, help_text in (("web", "启动本机浏览器修改器"), ("gui", "启动桌面修改器（需要 Tkinter）")):
        cmd = sub.add_parser(name, help=help_text)
        startup = cmd.add_mutually_exclusive_group()
        startup.add_argument("--project", help="打开指定工程目录")
        startup.add_argument("--latest", action="store_true", help="打开最新命名交付版的工程（默认）")
        startup.add_argument("--rom", help="打开指定的 GBA ROM")
        if name == "web":
            cmd.add_argument("--no-browser", action="store_true", help="只启动本机服务，不自动打开浏览器")
        else:
            cmd.add_argument("--tools", action="store_true", help="启动后打开修改器内的开发工具")
    cmd = sub.add_parser("inspect", help="只读识别 ROM（省略路径时自动发现工作区 gba 文件）")
    cmd.add_argument("rom", nargs="?")
    cmd = sub.add_parser("rom-profiles", help="只读列出已登记的 ROM 指纹与写入授权状态")
    cmd = sub.add_parser("create", help="创建项目和完整原始备份")
    cmd.add_argument("rom")
    cmd.add_argument("directory")
    cmd = sub.add_parser("fork", help="将已保存的工程分支到新的目录，保留事务和重做记录")
    cmd.add_argument("project")
    cmd.add_argument("directory")
    for name in ("tables", "validate", "undo", "redo"):
        cmd = sub.add_parser(name)
        cmd.add_argument("project")
    cmd = sub.add_parser("list")
    cmd.add_argument("project")
    cmd.add_argument("table")
    cmd.add_argument("--search", default="")
    cmd.add_argument("--limit", type=int, default=30)
    cmd = sub.add_parser("get")
    cmd.add_argument("project")
    cmd.add_argument("table")
    cmd.add_argument("id", type=number)
    cmd = sub.add_parser("set", help="用 JSON 对象修改指定字段")
    cmd.add_argument("project")
    cmd.add_argument("table")
    cmd.add_argument("id", type=number)
    cmd.add_argument("--data", required=True)
    cmd = sub.add_parser("add-species", help="新增独立物种 ID 1200，初始复用1号物种资源与图鉴；需要已确认空间")
    cmd.add_argument("project")
    cmd.add_argument("--data", required=True)
    cmd = sub.add_parser("copy-record", help="将当前表字段复制到已有编号；不新增 ID")
    cmd.add_argument("project")
    cmd.add_argument("table")
    cmd.add_argument("source", type=number)
    cmd.add_argument("target", type=number)
    cmd = sub.add_parser("add-item", help="新增独立道具 ID 800，复用已核实的181号道具效果；需要已确认空间")
    cmd.add_argument("project")
    cmd.add_argument("--template", type=number, default=181)
    cmd.add_argument("--data", required=True, help='JSON 对象，必须包含 name，可含 description、price、hold_param')
    cmd = sub.add_parser("add-move", help="新增独立技能 ID 938，复用已核实的拍击伤害效果；需要已确认空间")
    cmd.add_argument("project")
    cmd.add_argument("--template", type=number, default=1)
    cmd.add_argument("--data", required=True)
    cmd = sub.add_parser("add-ability", help="新增朱紫土食特性 ID 342，安装已核实的地面吸收战斗效果")
    cmd.add_argument("project")
    cmd.add_argument("--data", default="{}")
    cmd = sub.add_parser("sv-catalog", help="只读列出朱紫离线资料条目、数值和已核实映射")
    cmd.add_argument("--kind", choices=("summary", "species", "moves", "abilities", "items"), default="summary")
    cmd = sub.add_parser("sv-plan", help="查看朱紫参考数据与本ROM的字段、效果映射")
    cmd.add_argument("project")
    cmd.add_argument("table", choices=("species", "moves", "abilities", "items"))
    cmd.add_argument("key")
    cmd.add_argument("--evolution-target", type=number,
                     help="预览用：显式指定本 ROM 已存在的物种 ID 作为进化目标（不是朱紫进化形态）")
    cmd = sub.add_parser("sv-import", help="按明确映射导入支持的朱紫条目；不支持的效果拒绝写入")
    cmd.add_argument("project")
    cmd.add_argument("table", choices=("species", "moves", "abilities", "items"))
    cmd.add_argument("key")
    cmd.add_argument("--placeholder", action="store_true",
                     help="道具条目专用：明确接受只写入名称/说明/价格、携带效果复用原生道具181")
    cmd.add_argument("--evolution-target", type=number,
                     help="显式指定本 ROM 已存在的物种 ID 作为进化目标；不指定则进化表保持清空")
    cmd = sub.add_parser("sv-blueprint", help="把已核实的朱紫条目转换为统一新增内容配置")
    cmd.add_argument("project")
    cmd.add_argument("--data", required=True, help='JSON 对象，如 {"species":"sprigatito","move":"aqua_cutter"}')
    cmd.add_argument("--wild-carriers", help='道具获取方式 JSON 数组，如 [{"species":1,"slots":[800,0]}]')
    cmd.add_argument("--allow-item-placeholder", action="store_true", help="允许生成道具占位配置")
    cmd.add_argument("--evolution-target", type=number,
                     help="显式指定本 ROM 已存在的物种 ID，把资料中的等级进化写成完整引擎行")
    cmd.add_argument("--output", help="把配置写入 JSON 文件，便于 content-apply/content-verify 复用")
    cmd.add_argument("--apply", action="store_true", help="在同一事务内直接应用并保存配置")
    cmd = sub.add_parser("analyze", help="只读分析数据表引用与扩容约束")
    cmd.add_argument("project")
    cmd.add_argument("--output")
    cmd = sub.add_parser("free-candidates", help="列出候选空闲区，不自动授权写入")
    cmd.add_argument("project")
    cmd.add_argument("--min-size", type=number, default=256)
    cmd.add_argument("--limit", type=int, default=20)
    cmd = sub.add_parser("pointer-audit", help="检查指定位置的 ROM 指针及目标区域")
    cmd.add_argument("project")
    cmd.add_argument("offsets", type=number, nargs="+")
    for name in ("export", "import"):
        cmd = sub.add_parser(name)
        cmd.add_argument("project")
        cmd.add_argument("table")
        cmd.add_argument("path")
    cmd = sub.add_parser("build")
    cmd.add_argument("project")
    cmd.add_argument("output")
    cmd = sub.add_parser("patch-create")
    cmd.add_argument("project")
    cmd.add_argument("output")
    cmd.add_argument("--format", choices=("ips", "bps"), default="bps")
    cmd = sub.add_parser("patch-apply")
    cmd.add_argument("project")
    cmd.add_argument("patch")
    cmd = sub.add_parser("approve-free", help="仅在已核实无引擎引用时登记空闲区；FF 本身不能证明安全")
    cmd.add_argument("project")
    cmd.add_argument("start", type=number)
    cmd.add_argument("end", type=number)
    cmd.add_argument("--evidence", required=True)
    cmd = sub.add_parser("resources")
    cmd.add_argument("project")
    cmd.add_argument("species", type=number)
    for name in ("resource-export", "resource-import"):
        cmd = sub.add_parser(name)
        cmd.add_argument("project")
        cmd.add_argument("species", type=number)
        cmd.add_argument("kind")
        cmd.add_argument("path")
    cmd = sub.add_parser("resource-copy", help="复用同尺寸的既有精灵资源；保持目标条目标签")
    cmd.add_argument("project")
    cmd.add_argument("source", type=number)
    cmd.add_argument("target", type=number)
    cmd.add_argument("kind")
    cmd = sub.add_parser("cry", help="读取已核实的物种叫声映射和采样信息")
    cmd.add_argument("project")
    cmd.add_argument("species", type=number)
    cmd.add_argument("--reverse", action="store_true", help="离线查看旧反向表；不修复原 ROM 反向钩子")
    cmd = sub.add_parser("cry-export", help="将游戏叫声解码为 WAV")
    cmd.add_argument("project")
    cmd.add_argument("species", type=number)
    cmd.add_argument("path")
    cmd.add_argument("--reverse", action="store_true")
    cmd = sub.add_parser("cry-copy", help="从现有物种替换目标叫声；保护其他共享物种")
    cmd.add_argument("project")
    cmd.add_argument("source", type=number)
    cmd.add_argument("target", type=number)
    cmd = sub.add_parser("content-catalog", help="只读列出本 ROM 已核实的技能效果、进化条件、道具效果和获取路径")
    cmd.add_argument("project")
    cmd.add_argument("--kind", choices=("summary", "effects", "templates", "ability", "item", "evolution", "acquisition"),
                     default="summary")
    cmd.add_argument("--template", type=number, help="查询单个可唯一识别的原生技能效果模板")
    cmd.add_argument("--effect", type=number, help="查询某个原生技能 effect 编号的实测分组")
    cmd = sub.add_parser("capacity", help="查看/扩容 宝可梦、配招、特性、道具 的条目数量上限")
    cmd.add_argument("project")
    cmd.add_argument("--data", help='扩容计划 JSON，例如 {"species":4,"moves":4,"abilities":2,"items":6}')
    cmd.add_argument("--file", help="扩容计划 JSON 文件")
    cmd.add_argument("--apply", action="store_true", help="在单个事务内应用计划；不给定时只输出只读报告")
    cmd.add_argument("--verify", action="store_true", help="按 ROM 实际字节验证当前扩容结果")
    cmd.add_argument("--output", help="把报告写入 JSON 文件")
    for name, help_text in (("content-plan", "只读校验新增内容配置并给出空间/引用计划"),
                            ("content-apply", "在一个事务内新增并配置宝可梦、技能、特性、道具"),
                            ("content-verify", "按 ROM 实际字节验证新增内容的结构与配置")):
        cmd = sub.add_parser(name, help=help_text)
        cmd.add_argument("project")
        cmd.add_argument("--file", help="新增内容配置 JSON 文件")
        cmd.add_argument("--data", help="新增内容配置 JSON 字符串")
        if name == "content-verify":
            cmd.add_argument("--output", help="把完整验证报告写入 JSON 文件")
    cmd = sub.add_parser("gen9-catalog", help="只读查看第九世代资料包（朱紫 / 零之秘宝 / Champions）")
    cmd.add_argument("--kind", choices=("species", "moves", "abilities", "items"),
                     help="只看某一类")
    cmd.add_argument("--query", help="按名称、图鉴号、属性或符号搜索")
    cmd.add_argument("--work", choices=("base", "dlc1", "dlc2", "champions", "related"),
                     help="按作品筛选：本体 / 碧之假面 / 蓝之圆盘 / Champions")
    cmd.add_argument("--key", help="查看单条记录详情")
    cmd = sub.add_parser("gen9-aliases", help="生成旧世代特性的中英对照填空文件")
    cmd.add_argument("project")
    cmd.add_argument("path", help="输出 JSON 路径")
    for name, help_text in (("gen9-plan", "只读规划第九世代内容导入，并核算四类容量"),
                            ("gen9-apply", "在单事务内导入第九世代内容")):
        cmd = sub.add_parser(name, help=help_text)
        cmd.add_argument("project")
        cmd.add_argument("--selection", help="选择 JSON 文件")
        cmd.add_argument("--species", help="逗号分隔的物种 key 或全国图鉴号")
        cmd.add_argument("--moves", help="逗号分隔的招式 key")
        cmd.add_argument("--abilities", help="逗号分隔的特性 key")
        cmd.add_argument("--items", help="逗号分隔的道具 key")
        cmd.add_argument("--aliases", help="gen9-aliases 生成并填好的别名文件")
        cmd.add_argument("--output", help="把完整报告写入 JSON 文件")
        if name == "gen9-apply":
            cmd.add_argument("--skip-refused", action="store_true",
                             help="跳过无法写入的条目并继续，被跳过的条目仍会写入报告")
    return p


def _gen9_selection(args):
    """Build a selection dict from --selection and/or the comma lists."""
    selection = {}
    if args.selection:
        path = Path(args.selection)
        if path.stat().st_size > 1024 * 1024:
            raise RomError("gen9 selection file exceeds 1 MiB")
        selection = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(selection, dict):
            raise RomError("gen9 selection must be a JSON object")
    for section in ("species", "moves", "abilities", "items"):
        value = getattr(args, section, None)
        if not value:
            continue
        entries = []
        for token in [part.strip() for part in value.split(",") if part.strip()]:
            entries.append(int(token) if token.isdigit() else token)
        selection[section] = entries
    if not selection:
        raise RomError("gen9: give --selection or at least one of --species/--moves/--abilities/--items")
    return selection


def execute(args):
    command = args.command
    if command == "web":
        from .web_editor import main
        main(project=args.project, rom=args.rom, browser=not args.no_browser)
        return None
    if command in (None, "gui"):
        try:
            from .gui import main
        except ImportError as error:
            raise RomError(
                "无法启动图形界面：当前 Python 缺少 Tkinter。\n"
                f"解释器：{sys.executable}\n"
                f"原因：{error}\n"
                "请改用带 Tkinter 的 Python 3.11 及以上版本（例如系统安装版或 Anaconda），"
                "或双击「启动工具.bat」使用浏览器版。\n"
                "命令行功能不受影响，可继续使用 python -B run.py <子命令>。"
            ) from error
        project = getattr(args, "project", None)
        rom = getattr(args, "rom", None)
        main(project, latest=project is None and rom is None, rom=rom, tools=getattr(args, "tools", False))
        return None
    if command == "inspect":
        from .rom_profiles import discover_rom, inspect_rom
        path = Path(args.rom) if args.rom else discover_rom()
        if path is None:
            raise RomError("工作区未找到 .gba 文件；请显式指定 ROM 路径")
        return inspect_rom(RomImage.from_file(path), path)
    if command == "rom-profiles":
        from .rom_profiles import (AUDIT_SCRIPT, BASELINE_BACKUP, PROFILES,
                                  discover_rom, profile_for)
        discovered = discover_rom()
        found = None
        if discovered is not None:
            found = {"path": str(discovered),
                     "sha256": hashlib.sha256(discovered.read_bytes()).hexdigest()}
            found["profile"] = profile_for(found["sha256"])["profile"]
        return {"profiles": PROFILES, "discovered": found,
                "writable_project_baseline": str(BASELINE_BACKUP),
                "audit_script": AUDIT_SCRIPT,
                "note": "只读 profile 不能作为 create 的来源；默认工程读取 base.gba。"}
    if command == "create":
        from .rom_profiles import profile_for
        fingerprint = hashlib.sha256(Path(args.rom).read_bytes()).hexdigest()
        entry = profile_for(fingerprint)
        if not entry["writable"]:
            from .rom_profiles import fingerprint_diagnosis
            raise RomError("create 需要已验证的写入基准。\n" + fingerprint_diagnosis(fingerprint))
        project = Project.create(args.rom, args.directory)
        return {"project": str(project.directory), "adapter": project.adapter.name, "backup": str(project.directory / "base.gba")}
    if command == "sv-catalog":
        from .reference_data import reference_catalog
        catalog = reference_catalog()
        return catalog if args.kind == "summary" else catalog["tables"][args.kind]
    if command == "gen9-catalog":
        from . import gen9
        if args.key:
            return gen9.describe(kind=args.kind or "species", key=args.key)
        if args.query or args.work or args.kind:
            return gen9.search(query=args.query, kind=args.kind, work=args.work)
        return gen9.summary()
    project = Project.open(args.project)
    if command == "fork":
        destination = project.fork(args.directory)
        return {"project": str(destination), "source_project": str(project.directory),
                "backup": str(destination / "base.gba")}
    if command == "gen9-aliases":
        from . import gen9
        return gen9.alias_template(project, args.path)
    if command in ("gen9-plan", "gen9-apply"):
        from . import gen9
        aliases = gen9.load_aliases(args.aliases) if args.aliases else None
        selection = _gen9_selection(args)
        if command == "gen9-plan":
            result = gen9.plan(project, selection, aliases=aliases)
        else:
            result = gen9.apply(project, selection, aliases=aliases,
                                skip_refused=getattr(args, "skip_refused", False))
            result["verification"] = gen9.verify(project, result)
            project.save()
        if args.output:
            from .project import atomic_write, _json_bytes
            output = Path(args.output).resolve()
            if output in {project.source_path, project.directory / "base.gba", project.directory / "project.json"}:
                raise ValueError("Report output cannot overwrite the ROM, backup or project journal")
            atomic_write(output, _json_bytes(result), replace=True)
            return {"output": str(output), "ok": result.get("ok"),
                    "verification": result.get("verification", {}).get("summary")}
        return result
    if command == "capacity":
        from . import capacity
        if (args.file is not None and args.data is not None) or (args.apply and not (args.file or args.data)):
            raise RomError("capacity: --apply requires exactly one of --data or --file")
        if args.file is not None:
            path = Path(args.file)
            if path.stat().st_size > 1024 * 1024:
                raise RomError("capacity: plan file exceeds 1 MiB")
            args.data = path.read_text(encoding="utf-8-sig")
        if args.verify:
            result = capacity.verify(project)
        elif args.apply:
            result = capacity.apply(project, args.data)
            project.save()
        else:
            result = capacity.report(project)
            if args.data:
                errors, state, _ = capacity.validate_plan(args.data, project.rom)
                result["plan"] = capacity.normalize_plan(args.data)
                result["plan_errors"] = errors
                result["plan_current"] = state
        if args.output:
            from .project import atomic_write, _json_bytes
            output = Path(args.output).resolve()
            if output in {project.source_path, project.directory / "base.gba", project.directory / "project.json"}:
                raise ValueError("Report output cannot overwrite the ROM, backup or project journal")
            atomic_write(output, _json_bytes(result), replace=True)
            return {"output": str(output), "status": result.get("status", "report"),
                    "summary": result.get("summary")}
        return result
    if command == "tables":
        return {name: len(project.adapter.records(name)) for name in project.adapter.tables}
    if command == "list":
        if args.limit < 0:
            raise ValueError("limit must be nonnegative")
        records = project.adapter.records(args.table)
        return [r for r in records if args.search.casefold() in json.dumps(r, ensure_ascii=False).casefold()][:args.limit]
    if command == "get":
        return project.adapter.get_record(args.table, args.id)
    if command == "set":
        fields = json.loads(args.data)
        if not isinstance(fields, dict) or "id" in fields:
            raise ValueError("--data must be a JSON object of editable fields, without id")
        project.adapter.update_record(args.table, args.id, fields)
        project.save()
        return project.adapter.get_record(args.table, args.id)
    if command == "copy-record":
        result = project.copy_record(args.table, args.source, args.target)
        project.save()
        return result
    if command == "add-item":
        result = project.add_item(args.template, json.loads(args.data))
        project.save()
        return result
    if command == "add-move":
        result = project.add_move(args.template, json.loads(args.data))
        project.save()
        return result
    if command == "add-species":
        result = project.add_species(json.loads(args.data))
        project.save()
        return result
    if command == "add-ability":
        result = project.add_ability(json.loads(args.data))
        project.save()
        return result
    if command in ("sv-plan", "sv-import"):
        from .reference_data import prepare_reference, import_reference
        target = getattr(args, "evolution_target", None)
        if command == "sv-plan":
            return prepare_reference(project.adapter, args.table, args.key, evolution_target=target)
        result = import_reference(project, args.table, args.key, placeholder=args.placeholder,
                                  evolution_target=target)
        project.save()
        return result
    if command == "sv-blueprint":
        from . import content_config
        from .reference_data import reference_blueprint
        selection = json.loads(args.data)
        carriers = json.loads(args.wild_carriers) if args.wild_carriers else None
        blueprint = reference_blueprint(project, selection, wild_carriers=carriers,
                                        allow_item_placeholder=args.allow_item_placeholder,
                                        evolution_target=args.evolution_target)
        response = {"format": blueprint["format"], "sections": [key for key in blueprint if key != "format"]}
        if args.output:
            from .project import atomic_write, _json_bytes
            output = Path(args.output).resolve()
            if output in {project.source_path, project.directory / "base.gba", project.directory / "project.json"}:
                raise ValueError("Blueprint output cannot overwrite the ROM, backup or project journal")
            atomic_write(output, _json_bytes(blueprint), replace=True)
            response["output"] = str(output)
        if args.apply:
            response["applied"] = content_config.apply(project, blueprint)
            project.save()
            checked = content_config.verify(project, blueprint)
            failed = [check["name"] for check in checked["checks"] if check["status"] == "fail"]
            response["verification"] = {"status": checked["status"], "summary": checked["summary"],
                                        "failed_checks": failed}
        else:
            response["blueprint"] = blueprint
        return response
    if command == "analyze":
        from .analysis import analyze_expansion
        result = analyze_expansion(project.rom, project.adapter)
        if args.output:
            from .project import atomic_write, _json_bytes
            output = atomic_write(project._destination(args.output), _json_bytes(result))
            return {"output": str(output)}
        return result
    if command == "free-candidates":
        if args.limit < 0:
            raise ValueError("limit must be nonnegative")
        return project.free_candidates(args.min_size)[:args.limit]
    if command == "pointer-audit":
        from .analysis import audit_pointer_targets
        return audit_pointer_targets(project.rom, args.offsets)
    if command.startswith("content-"):
        from . import content_config
        from .native_catalog import catalog_report, effect_templates
        if command == "content-catalog":
            report = catalog_report(project.rom.source)
            if args.template is not None:
                templates = effect_templates(project.rom.source)
                entry = templates.get(args.template)
                if entry is None:
                    raise ValueError(f"Template {args.template} is not uniquely identifiable")
                name = project.adapter.get_record("moves", args.template)["name"] if 1 <= args.template < project.adapter.move_count else ""
                return {"template_id": args.template, "native_move_name": name, **entry}
            if args.effect is not None:
                return {"effect": args.effect, "group": report["move"]["effects"].get(str(args.effect)),
                        "note": report["move"]["template_note"]}
            if args.kind == "summary":
                return {"source_sha256": project.rom.sha256,
                        "native_effect_count": report["move"]["native_effect_count"],
                        "identifiable_effect_templates": report["move"]["identifiable_effect_templates"],
                        "ability_effects": list(report["ability"]["effects"]),
                        "ability_effects_not_implemented": report["ability"]["not_implemented"],
                        "verified_item_templates": report["item"]["verified_templates"],
                        "native_item_hold_effect_count": report["item"]["native_hold_effect_count"],
                        "evolution_methods_observed": sorted(int(k) for k in report["evolution"]["native_methods"]),
                        "acquisition_paths": {k: v["implemented"] for k, v in report["acquisition"]["paths"].items()},
                        "species_with_native_held_items": report["acquisition"]["wild_carried_item"]["species_with_held_items"]}
            key = {"effects": ("move", "effects"), "templates": ("move", None),
                   "ability": ("ability", None), "item": ("item", None),
                   "evolution": ("evolution", None), "acquisition": ("acquisition", None)}[args.kind]
            if args.kind == "templates":
                templates = effect_templates(project.rom.source)
                return {"count": len(templates), "template_ids": sorted(templates)}
            return report[key[0]] if key[1] is None else report[key[0]][key[1]]
        if command == "content-verify":
            blueprint = content_config.load_blueprint(path=args.file, data=args.data) if (args.file or args.data) else None
            result = content_config.verify(project, blueprint)
            if args.output:
                from .project import atomic_write, _json_bytes
                output = Path(args.output).resolve()
                if output in {project.source_path, project.directory / "base.gba", project.directory / "project.json"}:
                    raise ValueError("Report output cannot overwrite the ROM, backup or project journal")
                atomic_write(output, _json_bytes(result), replace=True)
                return {"output": str(output), "status": result["status"], "summary": result["summary"]}
            return result
        blueprint = content_config.load_blueprint(path=args.file, data=args.data)
        if command == "content-plan":
            return content_config.plan(project, blueprint)
        result = content_config.apply(project, blueprint)
        project.save()
        return result
    if command == "validate":
        return project.validate()
    if command in ("undo", "redo"):
        label = getattr(project.rom, command)()
        project.save()
        return {command: label}
    if command == "build":
        return {"output": str(project.build(args.output))}
    if command == "export":
        return {"output": str(project.export_table(args.table, args.path))}
    if command == "import":
        count = project.import_table(args.table, args.path)
        project.save()
        return {"imported": count}
    if command == "patch-create":
        return {"output": str(project.create_patch(args.output, args.format))}
    if command == "patch-apply":
        project.apply_patch(args.patch)
        project.save()
        return {"applied": args.patch}
    if command == "approve-free":
        project.approve_free(args.start, args.end, args.evidence)
        project.save()
        return {"approved": [args.start, args.end], "evidence": args.evidence}
    if command == "resources":
        return project.resources.list_resources(args.species)
    if command == "resource-export":
        result = project.resources.export_resource(args.species, args.kind, args.path)
        return result if isinstance(result, dict) else {"output": str(args.path)}
    if command == "resource-import":
        project.resources.import_resource(args.species, args.kind, args.path)
        project.save()
        return {"imported": args.path}
    if command == "resource-copy":
        result = project.resources.copy_resource(args.source, args.target, args.kind)
        project.save()
        return result
    if command == "cry":
        return project.cries.read(args.species, args.reverse)
    if command == "cry-export":
        return project.cries.export_wav(args.species, args.path, args.reverse)
    if command == "cry-copy":
        result = project.cries.copy_cry(args.source, args.target)
        project.save()
        return result
    raise ValueError(f"Unknown command: {command}")


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    args = parser().parse_args(argv)
    try:
        result = execute(args)
        if result is not None:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        if args.command == "validate" and any(item["severity"] == "error" for item in result):
            return 2
        if args.command in ("content-plan", "content-verify") and result["status"] in ("blocked", "fail"):
            return 2
        if isinstance(result, dict) and result.get("verification", {}).get("status") == "fail":
            return 2
        return 0
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"错误: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
