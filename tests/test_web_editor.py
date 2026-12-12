from gzip import decompress
import http.client
import json
from pathlib import Path
from threading import Thread
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from gba_tool.rom import RomError, RomImage
from gba_tool.web_editor import Handler, ThreadingHTTPServer, Workbench, _path
from gba_tool.web_rom_map import RomMap


class RecordAdapter:
    tables = {"moves": {"fields": ["power"]}}

    def __init__(self, rom):
        self.rom = rom

    def record_index(self, table):
        return [self.get_record(table, 1)]

    def get_record(self, table, identifier):
        return {"id": identifier, "name": "拍击", "power": self.rom.read(192, 1)[0]}

    def update_record(self, table, identifier, fields):
        self.rom.write(192, bytes([fields["power"]]))


class WebEditorTests(unittest.TestCase):
    def test_workspace_relative_project_paths_and_project_relative_output(self):
        workspace = Path.cwd()
        directory = workspace / "workspace" / "测试工程"
        rom = RomImage(bytes(512))
        project = SimpleNamespace(directory=directory, rom=rom, adapter=RecordAdapter(rom))
        with patch("gba_tool.web_editor._WORKSPACE", workspace):
            workbench = Workbench()
            workbench.load(project)
            self.assertEqual(workbench.state()["project"]["path"], "workspace/测试工程")
            self.assertEqual(workbench.output("构建.gba", ".gba"), directory / "构建.gba")
            self.assertEqual(_path("workspace/测试工程"), directory)
            self.assertEqual(_path(str(workspace / "源文件.gba")), workspace / "源文件.gba")

    def test_record_transaction_and_same_origin_guard(self):
        rom = RomImage(bytes(512))
        rom.authorize(192, 193, "fixture")
        project = SimpleNamespace(directory=Path("test-project"), rom=rom, adapter=RecordAdapter(rom))
        workbench = Workbench()
        workbench.load(project)
        workbench.loading = False
        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            server.workbench = workbench
            worker = Thread(target=server.serve_forever)
            worker.start()
            self.addCleanup(worker.join, 5)
            try:
                connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)

                def request(path, payload=None, **headers):
                    if payload is None:
                        connection.request("GET", path, headers=headers)
                    else:
                        connection.request("POST", path, json.dumps(payload),
                                           {"Content-Type": "application/json", **headers})
                    response = connection.getresponse()
                    return response.status, json.loads(response.read())

                action = {"action": "update", "revision": workbench.revision, "table": "moves", "id": 1,
                          "fields": {"power": 40}}
                assets = {
                    "web_editor.css": "text/css", "web_record.css": "text/css",
                    "web_learnsets.css": "text/css", "web_map.css": "text/css",
                    "web_editor.js": "text/javascript", "web_map.js": "text/javascript",
                    "web_icons.js": "text/javascript", "web_icons.svg": "image/svg+xml",
                }
                for asset, mime in assets.items():
                    connection.request("GET", f"/{asset}")
                    response = connection.getresponse()
                    self.assertEqual(response.status, 200, asset)
                    self.assertIn(mime, response.getheader("Content-Type"))
                    self.assertTrue(response.read(), asset)
                status, report = request("/api/rom-map")
                self.assertEqual(status, 200)
                self.assertEqual(report["rom"]["sha256"], workbench.state()["romMap"]["sha256"])
                self.assertIn("species", report["editor"]["tables"])
                connection.request("GET", "/api/rom-map", headers={"Accept-Encoding": "gzip, deflate, br"})
                response = connection.getresponse()
                self.assertEqual(response.status, 200)
                self.assertEqual(response.getheader("Content-Encoding"), "gzip")
                self.assertEqual(json.loads(decompress(response.read())), report)
                connection.request("GET", "/rom-map.html?table=moves&id=0&offset=0x01D30228&view=editor")
                response = connection.getresponse()
                self.assertEqual(response.status, 302)
                self.assertEqual(response.getheader("Location"), "./?view=rom&table=moves&id=0&offset=0x01D30228")
                self.assertEqual(response.read(), b"")
                origin = f"http://127.0.0.1:{server.server_port}"
                self.assertEqual(request("/api/rows?table=moves", Host="example.invalid")[0], 403)
                self.assertEqual(request("/api/action", action, Origin="https://example.invalid")[0], 403)
                self.assertEqual(rom.read(192, 1), b"\0")
                status, result = request("/api/rows?table=moves")
                self.assertEqual(status, 200)
                self.assertEqual(result["rows"][0]["name"], "拍击")
                self.assertEqual(request("/api/rows?table=moves&rom=" + "a" * 64)[0], 400)
                self.assertEqual(request("/api/record?table=moves&id=1&rom=" + "a" * 64)[0], 400)
                status, result = request("/api/action", action, Origin=origin)
                self.assertEqual(status, 200)
                self.assertTrue(result["project"]["dirty"])
                self.assertEqual(rom.read(192, 1), bytes([40]))
                self.assertEqual(request("/api/action", action, Origin=origin)[0], 400)
                self.assertEqual(request("/api/action", {"action": "latest", "revision": result["revision"]}, Origin=origin)[0], 400)
                status, result = request("/api/action", {"action": "undo", "revision": result["revision"]}, Origin=origin)
                self.assertEqual(status, 200)
                self.assertEqual(rom.read(192, 1), b"\0")
                self.assertEqual(request("/api/action", {"action": "redo", "revision": result["revision"]}, Origin=origin)[0], 200)
                self.assertEqual(rom.read(192, 1), bytes([40]))

                def failing_build(_output):
                    rom.write(192, b"\x41")
                    raise RomError("测试构建中断")

                project.build = failing_build
                _, before = request("/api/state")
                code, error = request("/api/action", {"action": "build", "revision": before["revision"]}, Origin=origin)
                self.assertEqual(code, 400)
                self.assertEqual(error["error"], "测试构建中断")
                self.assertEqual(error["state"]["revision"], before["revision"] + 1)
                self.assertTrue(error["state"]["project"]["dirty"])

                fingerprint = "b" * 64
                archived = {"start": 192, "end": 193, "label": "招式战斗数值", "stride": 1, "firstId": 1}
                with workbench.lock:
                    workbench.rom_map = RomMap({"editor": {"sha256": fingerprint, "projectPath": "reference",
                                                          "tables": {"moves": [archived]}}})
                    workbench.map_checkpoint = rom.data
                    project.adapter._table = lambda _table, ident: ({"stride": 1}, 191 + ident)
                self.assertEqual(request(f"/api/rows?table=moves&rom={fingerprint}")[0], 400)
                self.assertEqual(request("/api/rows?table=moves&scope=reference")[0], 400)
                route = f"/api/record?table=moves&scope=reference&rom={fingerprint}"
                self.assertEqual(request(route + "&id=2")[0], 400)
                code, detail = request(route + "&id=1")
                self.assertEqual(code, 200)
                self.assertEqual(detail["romMap"]["locations"][0]["scope"], "reference")
                self.assertEqual(detail["romMap"]["currentLocations"][0]["start"], 192)
            finally:
                server.shutdown()
