"""Serve the ROM editor on a private loopback address using the project engine."""

from hashlib import file_digest, sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from os.path import relpath
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock, Thread
from time import strftime
from urllib.parse import parse_qs, urlencode, urlsplit
import webbrowser

from . import web_assets
from .item_icon import preview_item_icon
from .project import Project
from .rom import RomError
from .rom_profiles import ROOT, discover_delivery_by_sha256, discover_latest_delivery, fingerprint_diagnosis, profile_for
from .web_learnsets import learnset_data
from .web_metadata import Metadata
from .web_rom_map import load_rom_map


_STATIC = {
    **{f"/web_{name}.{ext}": (f"web_{name}.{ext}", f"text/{mime}; charset=utf-8")
       for name in ("studio", "scene", "character", "encounters", "team")
       for ext, mime in (("css", "css"), ("js", "javascript"))},
    "/web_icons.js": ("web_icons.js", "text/javascript; charset=utf-8"),
    "/web_icons.svg": ("web_icons.svg", "image/svg+xml"),
    "/": ("web_editor.html", "text/html; charset=utf-8"),
    "/web_editor.css": ("web_editor.css", "text/css; charset=utf-8"),
    "/web_editor.js": ("web_editor.js", "text/javascript; charset=utf-8"),
    "/web_map.css": ("web_map.css", "text/css; charset=utf-8"),
    "/web_map.js": ("web_map.js", "text/javascript; charset=utf-8"),
    "/web_record.css": ("web_record.css", "text/css; charset=utf-8"),
    "/web_learnsets.css": ("web_learnsets.css", "text/css; charset=utf-8"),
    "/web_record.js": ("web_record.js", "text/javascript; charset=utf-8"),
    "/web_learnsets.js": ("web_learnsets.js", "text/javascript; charset=utf-8"),
}
_LEARNSET_TABLES = ("level_up", "egg", "tm", "tutor")
_ART = ("front_sprite", "back_sprite", "icon")
_MAX_BODY = 1024 * 1024
_WORKSPACE = ROOT if (ROOT / "run.py").is_file() else Path.cwd()


def _path(value, *, base=None):
    value = value.strip().strip('"') if isinstance(value, str) else ""
    if not value:
        raise ValueError("请填写文件或工程目录的路径。")
    return (base if base is not None else _WORKSPACE) / Path(value).expanduser()


def _display_path(path):
    try:
        return Path(relpath(path, _WORKSPACE)).as_posix()
    except ValueError:
        return Path(path).as_posix()


def _fingerprint(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def _read_project(path, progress):
    try:
        return Project.open(path, use_cache=True, progress=progress)
    except (KeyError, TypeError, AttributeError, RecursionError) as error:
        raise RomError(f"工程清单格式无效：{_display_path(path / 'project.json')}") from error


def _open_project(path=None, *, new_directory=None, latest=False, reuse_directory=False, progress=None):
    if latest:
        path = discover_latest_delivery()
        if path is None:
            path = ROOT / "workspace" / "default"
            if not (path / "project.json").is_file():
                raise RomError("找不到最新交付工程。请打开工程目录或选择已核实的基准 ROM。")
    path = Path(path).resolve(strict=True)
    if path.name == "project.json":
        path = path.parent
    if path.is_dir():
        return _read_project(path, progress)
    if path.suffix.lower() != ".gba":
        raise RomError("请选择工程目录、project.json 或 .gba 文件。")
    fingerprint = _fingerprint(path)
    if profile_for(fingerprint)["writable"]:
        if new_directory is None:
            raise RomError("这是已核实的基准 ROM。请同时指定用来新建工程的空目录。")
        if reuse_directory and (new_directory / "project.json").is_file():
            project = _read_project(new_directory, progress)
            if project.rom.sha256 != fingerprint:
                raise RomError("已有工程的基准与拖入的 ROM 不一致。")
            return project
        return Project.create(path, new_directory)
    reference = path if latest or (path.parent / "project" / "project.json").is_file() else discover_delivery_by_sha256(fingerprint)
    if reference is None:
        raise RomError("找不到与该 ROM 匹配的发布工程。\n" + fingerprint_diagnosis(fingerprint))
    report_path = reference.with_suffix(".gba.build.json")
    report = json.loads(report_path.read_bytes()) if report_path.is_file() else None
    if report is not None and (not isinstance(report, dict) or report.get("output_sha256") != fingerprint):
        raise RomError("ROM 与构建报告的校验指纹不一致。")
    project = _read_project(reference.parent / "project", progress)
    if report is not None and report.get("source_sha256") != project.rom.sha256:
        raise RomError("构建报告与工程基准不一致。")
    if not latest and sha256(project.rom.data).hexdigest() != fingerprint:
        raise RomError("ROM 与配套工程的当前内容不一致。可直接打开工程目录。")
    return project


class Workbench:
    def __init__(self):
        self.project = None
        self.metadata = None
        self.rom_map = load_rom_map()
        self.map_matches = False
        self.map_checkpoint = None
        self.learnset_cache = {}
        self.saved = ((), ())
        self.revision = 0
        self.loading = True
        self.message = "正在打开工程…"
        self.lock = Lock()

    def load(self, project):
        metadata = Metadata(project)
        self.project = project
        self.metadata = metadata
        self.refresh_map()
        self.learnset_cache.clear()
        self.saved = self.stamp()
        self.revision += 1
        self.message = f"已打开 {_display_path(project.directory)}"

    def stamp(self):
        return tuple(self.project.rom.history), tuple(self.project.rom.future)

    def refresh_map(self):
        if self.rom_map:
            self.map_matches = self.rom_map.matches(self.project)
            self.map_checkpoint = self.rom_map.checkpoint(self.project, self.map_matches)

    def state(self, **result):
        project = self.project
        return {
            "project": {"path": _display_path(project.directory), "name": project.directory.name if project.directory.name != "project"
                        else project.directory.parent.name, "dirty": self.stamp() != self.saved} if project else None,
            "tables": self.metadata.tables() if project else [],
            "romMap": self.rom_map.state(self.map_matches, self.map_checkpoint is not None) if self.rom_map else None,
            "undo": bool(project and project.rom.history), "redo": bool(project and project.rom.future),
            "loading": self.loading, "message": self.message, "revision": self.revision, **result,
        }

    def table(self, table, *, reference=False):
        if not self.project:
            raise RomError("请先打开工程。")
        if not isinstance(table, str) or (table not in self.project.adapter.tables
                                          and not (reference and self.metadata.is_reference(table))):
            raise RomError("当前工程没有该数据表。")
        return table

    def identifier(self, table, identifier):
        if type(identifier) is not int or identifier not in self.metadata.index(self.table(table)):
            raise RomError("找不到这个编号，请从当前数据表选择条目。")
        return identifier

    def detail(self, table, identifier):
        table = self.table(table, reference=True)
        if not self.metadata.is_reference(table):
            self.identifier(table, identifier)
        detail = self.metadata.detail(table, identifier)
        if table == "species" or table in _LEARNSET_TABLES:
            source = table if table in _LEARNSET_TABLES else None
            detail["learnsets"] = learnset_data(self.project.adapter, identifier, source, cache=self.learnset_cache)
        if self.rom_map:
            link = self.rom_map.record(table, identifier, self.map_matches, project=self.project,
                                       checkpoint=self.map_checkpoint)
            if link:
                detail["romMap"] = link
        return detail

    def require_map_rom(self, fingerprint, scope=None, table=None, identifier=None):
        if scope not in (None, "reference") or (scope and not fingerprint):
            raise RomError("ROM 地址图的引用模式或指纹无效。")
        if not fingerprint:
            return
        if self.rom_map and fingerprint == self.rom_map.sha256:
            if self.map_matches:
                return
            if (scope == "reference" and self.map_checkpoint is not None
                    and self.rom_map.stable_reference(self.project, self.map_checkpoint, table or "", identifier)):
                return
        if scope == "reference" and self.map_checkpoint is not None:
            raise RomError("当前工程的条目编号或位置未能与 next108 标准版核对。")
        raise RomError("当前工程与 ROM 地址图的标准版指纹不同。")

    def output(self, value, extension):
        if value:
            return _path(value, base=self.project.directory)
        name = f"修改器-{strftime('%Y%m%d-%H%M%S')}{extension}"
        return self.project.directory / name

    def action(self, arguments):
        if self.loading:
            raise RomError("正在打开工程，请稍候。")
        revision = arguments.get("revision")
        if type(revision) is not int or revision != self.revision:
            raise RomError("工程已在另一页面更新，请刷新后重试。")
        action = arguments.get("action")
        if action in ("latest", "open"):
            if self.project and self.stamp() != self.saved and arguments.get("discard") is not True:
                raise RomError("当前工程有未保存修改。请保存或确认放弃修改。")
            path = _path(arguments.get("path")) if action == "open" else None
            directory = _path(arguments["projectPath"]) if arguments.get("projectPath") else None
            self.load(_open_project(path, new_directory=directory, latest=action == "latest"))
            return self.state()
        project = self.project
        if not project:
            raise RomError("请先打开工程。")
        before = self.stamp()
        if action == "save":
            project.save()
            self.saved = self.stamp()
            message = "项目已保存。"
        elif action == "visual":
            message = web_assets.apply(self, arguments)
        elif action == "fork":
            if before != self.saved:
                raise RomError("请先保存当前工程，再创建副本。")
            output = project.fork(_path(arguments.get("path")))
            self.load(_read_project(output, None))
            return self.state()
        elif action == "build":
            output = self.output(arguments.get("path"), ".gba")
            if output.suffix.lower() != ".gba":
                raise RomError("构建文件名必须以 .gba 结尾。")
            try:
                output = project.build(output)
            finally:
                self.refresh(before)
            self.saved = self.stamp()
            path = _display_path(output)
            self.message = f"ROM 已构建至 {path}"
            return self.state(output=path)
        elif action == "validate":
            issues = project.validate()
            return self.state(issues=issues, message=f"校验完成，共 {len(issues)} 条问题。")
        elif action == "undo":
            message = f"已撤销 {project.rom.undo()}"
        elif action == "redo":
            message = f"已重做 {project.rom.redo()}"
        elif action in ("update", "copy", "import"):
            table = self.table(arguments.get("table"))
            message = self.edit(action, table, arguments)
        elif action == "patch_create":
            output = self.output(arguments.get("path"), ".bps")
            try:
                result = project.create_patch(output, format=output.suffix.lower().lstrip("."))
            finally:
                self.refresh(before)
            path = _display_path(result)
            self.message = f"补丁已生成至 {path}"
            return self.state(output=path)
        elif action == "patch_apply":
            project.apply_patch(_path(arguments.get("path")))
            message = "补丁已应用，可撤销。"
        elif action in ("resource_copy", "resource_import", "cry_copy"):
            identifier = self.identifier("species", arguments.get("id"))
            if action == "resource_import":
                with project.rom.transaction(f"导入资源 #{identifier}"):
                    project.resources.import_resource(identifier, arguments.get("kind"), _path(arguments.get("path")))
            else:
                source = self.identifier("species", arguments.get("source"))
                if action == "resource_copy":
                    project.resources.copy_resource(source, identifier, arguments.get("kind"))
                else:
                    project.cries.copy_cry(source, identifier)
            message = "已应用资源修改，可撤销。"
        else:
            raise RomError("未知操作。")
        self.refresh(before)
        self.message = message
        return self.state()

    def refresh(self, before):
        if self.stamp() != before:
            self.metadata = Metadata(self.project)
            self.refresh_map()
            self.learnset_cache.clear()
            self.revision += 1

    def edit(self, action, table, arguments):
        project = self.project
        if action == "import":
            with project.rom.transaction(f"导入 {table}"):
                count = project.import_table(table, _path(arguments.get("path")))
            return f"已导入 {count} 条记录，可撤销。"
        identifier = self.identifier(table, arguments.get("id"))
        if action == "copy":
            target = self.identifier(table, arguments.get("target"))
            project.copy_record(table, identifier, target)
            return f"已复制到编号 {target}，可撤销。"
        fields = arguments.get("fields", {})
        learnsets = arguments.get("learnsets", {})
        if not isinstance(fields, dict) or not isinstance(learnsets, dict):
            raise RomError("修改内容必须为字段对象。")
        if learnsets and table not in ("species", *_LEARNSET_TABLES):
            raise RomError("此表没有学习招式记录。")
        for source, patch in learnsets.items():
            if source not in _LEARNSET_TABLES or not isinstance(patch, dict):
                raise RomError("学习招式修改无效。")
            self.identifier(source, identifier)
        with project.rom.transaction(f"编辑 {table} #{identifier}"):
            if fields:
                project.adapter.update_record(table, identifier, fields)
            for source, patch in learnsets.items():
                project.adapter.update_record(source, identifier, patch)
        return "修改已应用，可撤销。"

    def download(self, route, query):
        project = self.project
        if route == "/api/asset" and query.get("kind") == "item_icon":
            identifier = self.identifier("items", int(query.get("id", "-1")))
            return preview_item_icon(project, identifier), "image/png", None
        with TemporaryDirectory(prefix="gba-editor-") as directory:
            if route == "/api/export":
                table = self.table(query.get("table"))
                extension = query.get("format", "json")
                if extension not in ("json", "csv"):
                    raise RomError("导出格式须为 JSON 或 CSV。")
                path = Path(directory) / f"{table}.{extension}"
                project.export_table(table, path)
                mime = "application/json" if extension == "json" else "text/csv; charset=utf-8"
            else:
                identifier = self.identifier("species", int(query.get("id", "-1")))
                kind = query.get("kind")
                download = query.get("download") == "1"
                if "form" in query and kind in _ART:
                    png = self.metadata.form_preview(identifier, int(query["form"]), kind, shiny=query.get("shiny") == "1")
                    return png, "image/png", f"{identifier}_{kind}.png" if download else None
                if kind == "cry":
                    path = Path(directory) / f"{identifier}_cry.wav"
                    project.cries.export_wav(identifier, path, reverse=query.get("reverse") == "1")
                    mime = "audio/wav"
                elif kind in _ART and not download:
                    return project.resources.preview_image(identifier, kind, shiny=query.get("shiny") == "1",
                                                           first_frame=query.get("first") == "1"), "image/png", None
                else:
                    if kind not in (*_ART, "normal_palette", "shiny_palette"):
                        raise RomError("未知的精灵资源种类。")
                    suffix = ".png" if kind in _ART else ".bin"
                    path = Path(directory) / f"{identifier}_{kind}{suffix}"
                    project.resources.export_resource(identifier, kind, path)
                    mime = "image/png" if kind in _ART else "application/octet-stream"
                if not download:
                    return path.read_bytes(), mime, None
            return path.read_bytes(), mime, path.name


class Handler(BaseHTTPRequestHandler):
    def send_content(self, value, mime, *, status=200, filename=None, encoding=None):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(value)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; "
                         "img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'")
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        if encoding:
            self.send_header("Content-Encoding", encoding)
            self.send_header("Vary", "Accept-Encoding")
        self.end_headers()
        self.wfile.write(value)

    def send_json(self, value, status=200):
        self.send_content(json.dumps(value, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8", status=status)

    def dispatch(self, *, post=False):
        # Check the port-bearing Host to exclude browser DNS rebinding. Writes also require same origin.
        host = f"127.0.0.1:{self.server.server_port}"
        if self.headers.get("Host") != host or post and self.headers.get("Origin") != f"http://{host}":
            self.send_json({"error": "仅允许从本机修改器页面访问。"}, 403)
            # On Windows, closing while the POST body is arriving can reset
            # the connection before the client receives the 403.
            if post:
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                    if 0 < length <= _MAX_BODY:
                        self.connection.settimeout(0.2)
                        self.rfile.read(length)
                except (ValueError, OSError):
                    pass
            return
        try:
            request = urlsplit(self.path)
            route = request.path
            if not post and route in _STATIC:
                name, mime = _STATIC[route]
                self.send_content(Path(__file__).with_name(name).read_bytes(), mime)
                return
            workbench = self.server.workbench
            if not post and route == "/rom-map.html":
                query = parse_qs(request.query, max_num_fields=12)
                params = {"view": "rom"}
                params.update((key, query[key][0]) for key in ("table", "id", "offset") if key in query)
                self.send_response(302)
                self.send_header("Location", "./?" + urlencode(params))
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if not post and route == "/api/rom-map":
                if not workbench.rom_map:
                    self.send_json({"error": "当前安装缺少 ROM 地址数据。"}, 404)
                    return
                encodings = self.headers.get("Accept-Encoding", "").lower().split(",")
                if any(encoding.strip() == "gzip" for encoding in encodings):
                    self.send_content(workbench.rom_map.compressed_report, "application/json; charset=utf-8",
                                      encoding="gzip")
                    return
                result = workbench.rom_map.report
            elif post and route == "/api/action":
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= _MAX_BODY or self.headers.get_content_type() != "application/json":
                    self.send_json({"error": "请求须为 JSON，大小上限为 1 MiB。"}, 400)
                    return
                data = json.loads(self.rfile.read(length))
                if not isinstance(data, dict):
                    raise RomError("请求须为 JSON 对象。")
                failure = None
                with workbench.lock:
                    before_revision = workbench.revision
                    try:
                        result = workbench.action(data)
                    except (ValueError, OSError, KeyError, TypeError, RecursionError) as error:
                        if before_revision == workbench.revision:
                            raise
                        failure = {"error": str(error), "state": workbench.state()}
                if failure is not None:
                    self.send_json(failure, status=400)
                    return
            elif not post and route in ("/api/state", "/api/visual", "/api/history", "/api/rows", "/api/record", "/api/export", "/api/asset"):
                query = {key: values[0] for key, values in parse_qs(request.query, max_num_fields=12).items()}
                with workbench.lock:
                    if route == "/api/state":
                        result = workbench.state()
                    elif route == "/api/visual":
                        if query.get("revision") != str(workbench.revision):
                            raise RomError("工程已更新，请刷新页面后重试。")
                        result = web_assets.read(workbench, query.get("kind"), query.get("key"))
                    elif route == "/api/history":
                        if not workbench.project:
                            raise RomError("请先打开工程。")
                        rom = workbench.project.rom
                        result = {"count": len(rom.history), "history": [
                            {"label": entry.label, "count": len(entry.changes),
                             "size": sum(len(c.after) for c in entry.changes),
                             "offset": entry.changes[0].offset if entry.changes else None}
                            for entry in reversed(rom.history[-50:])]}
                    elif route == "/api/rows":
                        table = workbench.table(query.get("table"), reference=True)
                        workbench.require_map_rom(query.get("rom"), query.get("scope"), table)
                        result = {"rows": workbench.metadata.rows(table)}
                    elif route == "/api/record":
                        table, identifier = query.get("table"), int(query.get("id", "-1"))
                        workbench.require_map_rom(query.get("rom"), query.get("scope"), table, identifier)
                        result = workbench.detail(table, identifier)
                    else:
                        value, mime, filename = workbench.download(route, query)
                if route in ("/api/export", "/api/asset"):
                    self.send_content(value, mime, filename=filename)
                    return
            else:
                self.send_json({"error": "页面或操作不存在。"}, 404)
                return
            self.send_json(result)
        except (ValueError, OSError, KeyError, TypeError, RecursionError) as error:
            if not isinstance(error, (ConnectionError, TimeoutError)):
                self.send_json({"error": str(error)}, 400)

    def do_GET(self):
        self.dispatch()

    def do_POST(self):
        self.dispatch(post=True)

    def log_message(self, *args):
        pass


class _WorkbenchServer(ThreadingHTTPServer):
    # A cold browser tab requests several editor and map assets in parallel.
    request_queue_size = 32


def main(project=None, *, rom=None, browser=True):
    workbench = Workbench()

    def progress(message):
        with workbench.lock:
            workbench.message = message

    def load_startup():
        try:
            source = _path(str(rom)).resolve() if rom else None
            directory = source.with_name(f"{source.stem}-project") if source else None
            path = _path(str(project)) if project else source
            loaded = _open_project(path, new_directory=directory, latest=project is None and rom is None,
                                   reuse_directory=bool(source), progress=progress)
            with workbench.lock:
                workbench.load(loaded)
        except (OSError, ValueError) as error:
            with workbench.lock:
                workbench.message = str(error)
        finally:
            with workbench.lock:
                workbench.loading = False

    with _WorkbenchServer(("127.0.0.1", 0), Handler) as server:
        server.workbench = workbench
        address = f"http://127.0.0.1:{server.server_port}/"
        print(f"修改器：{address}\n按 Ctrl+C 停止。", flush=True)
        Thread(target=load_startup, daemon=True).start()
        if browser:
            webbrowser.open(address)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
