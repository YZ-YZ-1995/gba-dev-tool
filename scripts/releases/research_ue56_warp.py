"""Isolated mGBA native ScriptContext warp probe; never loads a user save or edits ROM."""

import ctypes as c

from pathlib import Path
import struct
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from emulator_smoke import DEFAULT_CORE, GameInfo, rgb_frame


class MemoryDescriptor(c.Structure):
    _fields_ = [("flags", c.c_uint64), ("ptr", c.c_void_p), ("offset", c.c_size_t),
                ("start", c.c_size_t), ("select", c.c_size_t), ("disconnect", c.c_size_t),
                ("len", c.c_size_t), ("addrspace", c.c_char_p)]


class MemoryMap(c.Structure):
    _fields_ = [("descriptors", c.POINTER(MemoryDescriptor)), ("count", c.c_uint)]

CONTEXT, SCRIPT, STATUS, ENABLE = 0x03000E40, 0x03000EA4, 0x03000E38, 0x03000F2C
MAP_HEADER = 0x02037318


class Session:
    def __init__(self, rom_path, directory):
        self.directory = directory
        self.core = c.CDLL(str(DEFAULT_CORE))
        self.callbacks, self.descriptors = [], []
        self.frame, self.keys, self.last, self.pixel_format = 0, set(), None, 0
        self.path = Path(rom_path).resolve(strict=True)
        self.payload = self.path.read_bytes()
        self.buffer = c.create_string_buffer(self.payload)
        self.directory_bytes = str(directory).encode("utf-8")

        def environment(cmd, data):
            cmd &= 0xFFFF
            if cmd in (9, 30, 31):
                c.cast(data, c.POINTER(c.c_char_p))[0] = self.directory_bytes
                return True
            if cmd == 10:
                self.pixel_format = c.cast(data, c.POINTER(c.c_int))[0]
                return self.pixel_format in (0, 1, 2)
            if cmd == 17:
                c.cast(data, c.POINTER(c.c_bool))[0] = False
                return True
            if cmd == 36:
                mapping = c.cast(data, c.POINTER(MemoryMap)).contents
                if not 1 <= mapping.count <= 32:
                    return False
                self.descriptors = [{key: getattr(row, key) for key in
                                     ("flags", "ptr", "offset", "start", "select", "disconnect", "len")}
                                    for row in mapping.descriptors[:mapping.count]]
                return True
            return cmd in (1, 11, 12, 16, 18, 35)

        def video(data, width, height, pitch):
            if data and data != c.c_void_p(-1).value:
                self.last = (c.string_at(data, pitch * height), width, height, pitch, self.pixel_format)

        types = [("environment", c.CFUNCTYPE(c.c_bool, c.c_uint, c.c_void_p), environment),
                 ("video_refresh", c.CFUNCTYPE(None, c.c_void_p, c.c_uint, c.c_uint, c.c_size_t), video),
                 ("audio_sample", c.CFUNCTYPE(None, c.c_int16, c.c_int16), lambda *_: None),
                 ("audio_sample_batch", c.CFUNCTYPE(c.c_size_t, c.c_void_p, c.c_size_t), lambda _, n: n),
                 ("input_poll", c.CFUNCTYPE(None), lambda: None),
                 ("input_state", c.CFUNCTYPE(c.c_int16, c.c_uint, c.c_uint, c.c_uint, c.c_uint),
                  lambda port, device, index, button: int(port == 0 and device == 1 and not index and button in self.keys))]
        for name, kind, fn in types:
            callback = kind(fn)
            self.callbacks.append(callback)
            setter = getattr(self.core, "retro_set_" + name)
            setter.argtypes = [kind]
            setter(callback)
        self.core.retro_get_memory_data.argtypes = [c.c_uint]
        self.core.retro_get_memory_data.restype = c.c_void_p
        self.core.retro_get_memory_size.argtypes = [c.c_uint]
        self.core.retro_get_memory_size.restype = c.c_size_t
        self.core.retro_serialize_size.restype = c.c_size_t
        for name in ("retro_serialize", "retro_unserialize"):
            fn = getattr(self.core, name)
            fn.argtypes, fn.restype = [c.c_void_p, c.c_size_t], c.c_bool
        self.core.retro_load_game.argtypes = [c.POINTER(GameInfo)]
        self.core.retro_load_game.restype = c.c_bool
        self.core.retro_get_memory_data.argtypes, self.core.retro_get_memory_data.restype = [c.c_uint], c.c_void_p
        self.core.retro_get_memory_size.argtypes, self.core.retro_get_memory_size.restype = [c.c_uint], c.c_size_t
        self.core.retro_init()
        game = GameInfo(str(self.path).encode("utf-8"), c.cast(self.buffer, c.c_void_p), len(self.payload), None)
        if not self.core.retro_load_game(c.byref(game)):
            raise RuntimeError("mGBA refused ROM")
        # This build publishes its memory descriptors during the first run frame.
        self.run(1)
        self.system_ptr = self.core.retro_get_memory_data(2)
        self.system_size = self.core.retro_get_memory_size(2)

    def locate(self, address, size):
        # This core reports SYSTEM_RAM size 0x8000 for its EWRAM pointer; trust the map lengths.
        for row in self.descriptors:
            if row["ptr"] and row["start"] <= address and address + size <= row["start"] + row["len"]:
                if ((row["start"], row["len"]) not in ((0x02000000, 0x40000), (0x03000000, 0x8000))
                        or row["offset"] != 0 or row["disconnect"] != 0 or row["select"] != 0xFF000000
                        or row["flags"] != 4 or size < 0):
                    continue
                return row["ptr"] + address - row["start"]
        raise RuntimeError(f"Core did not expose a reviewed RAM mapping for {address:#x}")

    def read(self, address, size):
        return c.string_at(self.locate(address, size), size)

    def write(self, address, raw):
        if not any(start <= address and address + len(raw) <= end for start, end in
                   ((CONTEXT, CONTEXT + 0x74), (STATUS, STATUS + 1), (ENABLE, ENABLE + 1))):
            raise RuntimeError("Probe writes are restricted to the reviewed idle script context")
        c.memmove(self.locate(address, len(raw)), raw, len(raw))

    def word(self, address):
        return struct.unpack("<I", self.read(address, 4))[0]

    def state(self):
        size = self.core.retro_serialize_size()
        buffer = c.create_string_buffer(size)
        if not self.core.retro_serialize(buffer, size):
            raise RuntimeError("mGBA could not serialize isolated state")
        return buffer.raw

    def restore(self, raw):
        buffer = c.create_string_buffer(raw)
        if not self.core.retro_unserialize(buffer, len(raw)):
            raise RuntimeError("mGBA could not restore isolated state")

    def run(self, count, keys=()):
        self.keys = set(keys)
        for _ in range(count):
            self.core.retro_run()
            self.frame += 1
        self.keys.clear()

    def screenshot(self, path):
        from PIL import Image
        if self.last:
            raw, w, h, pitch, fmt = self.last
            Image.frombytes("RGB", (w, h), rgb_frame(raw, w, h, pitch, fmt)).save(path)

    def status(self):
        return {"frame": self.frame, "context_mode": self.read(CONTEXT + 1, 1)[0],
                "script_status": self.read(STATUS, 1)[0], "context2_enabled": self.read(ENABLE, 1)[0],
                "script_cursor": hex(self.word(CONTEXT + 8)),
                "context_data": self.read(CONTEXT + 0x64, 16).hex(),
                "command_table": hex(self.word(CONTEXT + 0x5C)),
                "command_end": hex(self.word(CONTEXT + 0x60)),
                "map_header": self.read(MAP_HEADER, 28).hex(),
                "map_layout": hex(self.word(MAP_HEADER)), "map_events": hex(self.word(MAP_HEADER + 4)),
                "party_count_candidate": self.read(0x020244E9, 1)[0]}

    def inject_script(self, script):
        previous = self.status()
        if (not 1 <= len(script) <= 16 or script[-1] != 2 or previous["context_mode"] != 0
                or previous["script_status"] != 2 or previous["context2_enabled"] != 0
                or previous["script_cursor"] != "0x0" or previous["command_table"] != "0x81db67c"
                or previous["command_end"] != "0x81dba08"):
            raise RuntimeError("Cannot inject outside the verified idle ScriptContext state or data boundary")
        context = bytearray(0x74)
        context[1] = 1
        struct.pack_into("<I", context, 8, SCRIPT)
        struct.pack_into("<II", context, 0x5C, 0x081DB67C, 0x081DBA08)
        context[0x64:0x64 + len(script)] = script
        self.write(CONTEXT, bytes(context))
        self.write(STATUS, b"\0")
        self.write(ENABLE, b"\1")
        return previous

    def close(self):
        self.core.retro_unload_game()
        self.core.retro_deinit()
