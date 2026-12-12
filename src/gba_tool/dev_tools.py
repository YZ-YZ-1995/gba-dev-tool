"""Shared development commands and the editor's supported input fields."""

from dataclasses import dataclass
from pathlib import Path
import re
import sys


ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
TOOLS = {
    "审计": {
        "audit-capacity": ("audit_capacity.py", "核对基准 ROM 的条目容量和分配空间"),
        "audit-expansion": ("audit_expansion.py", "复核原生计数、指针和扩容证据"),
        "audit-content": ("audit_content_catalog.py", "统计现有招式、进化和道具效果"),
        "audit-variant": ("audit_rom_variant.py", "核对候选 ROM 与基准布局的差异"),
    },
    "验证": {
        "verify-rom": ("verify_local_rom.py", "在临时工程检验编辑、重放和补丁"),
        "verify-additions": ("verify_additions.py", "在临时工程检验四类新增内容"),
    },
    "原生工具与模拟器": {
        "native-helpers": ("build_native_helpers.py", "编译并核对 Thumb 辅助程序"),
        "emulator-smoke": ("emulator_smoke.py", "检查 ROM 启动和画面输出"),
    },
    "装配导入": {
        "import-encounters": ("import_assembled_encounters.py", "预检或导入野生遇敌配置"),
        "import-evolutions": ("import_assembled_evolutions.py", "预检或导入进化配置"),
    },
}
TOOL_LABELS = {
    "audit-capacity": "ROM 容量审计",
    "audit-expansion": "原生扩容审计",
    "audit-content": "内容目录审计",
    "audit-variant": "ROM 变体对比",
    "verify-rom": "编辑与补丁验证",
    "verify-additions": "新增内容验证",
    "native-helpers": "Thumb 辅助程序",
    "emulator-smoke": "模拟器启动检查",
    "import-encounters": "装配遇敌",
    "import-evolutions": "装配进化",
}


@dataclass(frozen=True)
class Field:
    key: str
    option: str | None
    label: str
    kind: str
    required: bool = False
    default: str | None = None


BASELINE = Field("baseline", "--rom", "基准 ROM", "rom", True, "baseline")
BASELINE_POSITIONAL = Field("baseline", None, "基准 ROM", "rom", True, "baseline")
ROM = Field("rom", None, "候选 ROM", "rom", True, "rom")
REPORT = Field("report", "--json", "新报告文件", "output_json")
PROJECT = Field("project", "--project", "来源项目", "project", True, "project")
PLAN = Field("report", "--output-plan", "新预检报告", "output_json", True)
OUTPUT_PROJECT = Field("output_project", "--output-project", "应用到新项目", "output_dir")
OUTPUT_ROM = Field("output_rom", "--rom", "新开发 ROM", "output_rom")
FIELDS = {
    "audit-capacity": (BASELINE, REPORT),
    "audit-expansion": (BASELINE_POSITIONAL, REPORT),
    "audit-content": (BASELINE, Field("report", "--json", "新报告文件", "output_json", True)),
    "audit-variant": (ROM, Field("baseline", "--baseline", "核对基准", "rom", True, "baseline"), REPORT),
    "verify-rom": (BASELINE_POSITIONAL, Field("report", "--report", "新报告文件", "output_json", True)),
    "verify-additions": (BASELINE, Field("report", "--output", "新报告文件", "output_json", True)),
    "native-helpers": (Field("output_dir", "--output", "新辅助程序输出目录", "output_dir"),),
    "emulator-smoke": (
        ROM, Field("core", "--core", "mGBA Libretro 核心", "core", True, "core"),
        Field("frames", "--frames", "运行帧数（默认 1800）", "frames"),
        Field("presses", "--press", "按键序列（如 0:2:start,60:1:a）", "presses"),
        Field("output_dir", "--output", "新截图目录", "output_dir"),
    ),
    "import-encounters": (
        PROJECT, Field("learning_report", "--learning-report", "学习招式报告", "json", True),
        Field("evolution_report", "--evolution-report", "进化报告", "json", True),
        Field("art_report", "--art-report", "图像报告", "json"),
        Field("working_sha256", "--expected-working-sha256", "工作 ROM SHA-256", "sha256", True, "working_sha256"),
        PLAN, OUTPUT_PROJECT, OUTPUT_ROM,
    ),
    "import-evolutions": (
        PROJECT, Field("applied_report", "--applied-report", "已应用内容报告", "json", True),
        Field("working_sha256", "--expected-working-sha256", "工作 ROM SHA-256", "sha256", False, "working_sha256"),
        PLAN, OUTPUT_PROJECT,
        Field("updated_report", "--updated-report", "新应用报告（应用时必填）", "output_json"), OUTPUT_ROM,
    ),
}
PRESS = re.compile(r"([0-9]+):([0-9]+):(a|b|l|r|select|start|up|down|left|right)")


def _path_value(field, value, cwd):
    path = cwd / Path(value).expanduser()
    if not field.kind.startswith("output_"):
        if field.kind == "project":
            if not all((path / name).is_file() for name in ("base.gba", "project.json")):
                raise ValueError(f"{field.label}需要包含 base.gba 和 project.json。")
        elif not path.is_file():
            raise ValueError(f"{field.label}文件不存在。")
        return path.resolve()

    if path.exists() or path.is_symlink():
        raise ValueError(f"{field.label}已存在，请选择新路径。")
    if field.kind == "output_json" and path.suffix.lower() != ".json":
        raise ValueError(f"{field.label}需要使用 .json 扩展名。")
    if field.kind == "output_rom":
        if path.suffix.lower() != ".gba":
            raise ValueError(f"{field.label}需要使用 .gba 扩展名。")
        build_report = path.with_suffix(path.suffix + ".build.json")
        if build_report.exists() or build_report.is_symlink():
            raise ValueError(f"{field.label}的构建报告已存在，请选择新路径。")
    if any(parent.exists() and not parent.is_dir() for parent in path.parents):
        raise ValueError(f"{field.label}的上级路径需要是文件夹。")
    return path.resolve()


def tool_arguments(tool, values, *, cwd=ROOT):
    """Map form values to the existing CLI and require new destinations."""
    options, paths, outputs = [], {}, {}
    for field in FIELDS[tool]:
        raw_value = values.get(field.key)
        value = "" if raw_value is None else str(raw_value).strip()
        if not value:
            if field.required:
                raise ValueError(f"请填写{field.label}。")
            continue
        if field.kind == "presses":
            for event in value.split(","):
                event = event.strip()
                match = PRESS.fullmatch(event)
                if not match or int(match[2]) == 0:
                    raise ValueError("按键序列需要使用 起始帧:持续帧数:按键，持续帧数至少为 1。")
                options.extend((field.option, event))
            continue
        if field.kind == "frames":
            if not value.isascii() or not value.isdecimal() or not 1 <= int(value) <= 36000:
                raise ValueError("运行帧数需要是 1 至 36000 的整数。")
        elif field.kind == "sha256":
            if not re.fullmatch(r"[0-9a-fA-F]{64}", value):
                raise ValueError("工作 ROM SHA-256 需要包含 64 位十六进制字符。")
            value = value.lower()
        else:
            path = _path_value(field, value, Path(cwd))
            paths[field.key] = path
            if field.kind.startswith("output_"):
                outputs[field.key] = path
            value = str(path)
        if field.option:
            options.append(field.option)
        options.append(value)

    if len(set(outputs.values())) != len(outputs):
        raise ValueError("每种输出需要使用不同的路径。")
    if project := paths.get("project"):
        if any(path.is_relative_to(project) for path in outputs.values()):
            raise ValueError("输出需要放在来源项目文件夹之外。")
    target = outputs.get("output_project")
    if target and any(path.is_relative_to(target) for key, path in outputs.items() if key != "output_project"):
        raise ValueError("报告和 ROM 需要放在新项目文件夹之外。")
    if not target and (outputs.get("output_rom") or outputs.get("updated_report")):
        raise ValueError("导出开发 ROM 或应用报告时，需要指定新项目文件夹。")
    if tool == "import-evolutions" and target:
        if "updated_report" not in outputs or "--expected-working-sha256" not in options:
            raise ValueError("应用进化需要工作 ROM SHA-256 和新应用报告。")
        options.append("--apply")
    return options


def tool_command(tool, options):
    filename = next((tools[tool][0] for tools in TOOLS.values() if tool in tools), None)
    if filename is None:
        raise ValueError(f"未知工具 {tool!r}。")
    script = SCRIPTS / filename
    if not script.is_file():
        raise FileNotFoundError(f"找不到开发工具脚本 {script}。请从完整项目目录运行。")
    return [sys.executable, "-B", "-X", "utf8", str(script), *options]
