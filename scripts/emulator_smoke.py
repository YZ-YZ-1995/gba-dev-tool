"""Run a ROM in a local mGBA libretro core without touching its save file.

The optional emulator lives in artifacts/emulator, outside the editor runtime.
API: https://github.com/libretro/libretro-common/blob/master/include/libretro.h
This checks execution and rendered output; it does not certify battle mechanics.
"""

import argparse
import ctypes as c
import hashlib
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CORE = ROOT / "artifacts/emulator/mgba_libretro.dll"
BUTTONS = {"b": 0, "select": 2, "start": 3, "up": 4, "down": 5,
           "left": 6, "right": 7, "a": 8, "r": 11, "l": 10}


class GameInfo(c.Structure):
    _fields_ = [("path", c.c_char_p), ("data", c.c_void_p),
                ("size", c.c_size_t), ("meta", c.c_char_p)]


class SystemInfo(c.Structure):
    _fields_ = [("name", c.c_char_p), ("version", c.c_char_p),
                ("extensions", c.c_char_p), ("need_fullpath", c.c_bool),
                ("block_extract", c.c_bool)]


def rgb_frame(raw, width, height, pitch, pixel_format):
    """Respect core-provided row pitch and all three libretro pixel formats."""
    result = bytearray()
    size = 4 if pixel_format == 1 else 2
    for y in range(height):
        row = raw[y * pitch:y * pitch + width * size]
        for x in range(width):
            value = int.from_bytes(row[x * size:(x + 1) * size], "little")
            if pixel_format == 1:
                result.extend(((value >> 16) & 255, (value >> 8) & 255, value & 255))
            else:
                green_bits = 6 if pixel_format == 2 else 5
                red = (value >> (green_bits + 5)) & 31
                green = (value >> 5) & ((1 << green_bits) - 1)
                blue = value & 31
                result.extend((red * 255 // 31, green * 255 // ((1 << green_bits) - 1),
                               blue * 255 // 31))
    return bytes(result)


def run(rom_path, core_path=DEFAULT_CORE, frames=1800, presses=(), output=None):
    if not 1 <= frames <= 36000:
        raise ValueError("Frames must be between 1 and 36000")
    rom_path, core_path = Path(rom_path).resolve(strict=True), Path(core_path).resolve(strict=True)
    if not 192 <= rom_path.stat().st_size <= 32 * 1024 * 1024:
        raise ValueError("Expected a GBA ROM of at most 32 MiB")
    if output is not None:
        output = Path(output).resolve()
        if output.exists():
            raise ValueError("Choose a new emulator report directory")
        output.mkdir(parents=True)
    core = c.CDLL(str(core_path))
    environment_type = c.CFUNCTYPE(c.c_bool, c.c_uint, c.c_void_p)
    video_type = c.CFUNCTYPE(None, c.c_void_p, c.c_uint, c.c_uint, c.c_size_t)
    sample_type = c.CFUNCTYPE(None, c.c_int16, c.c_int16)
    batch_type = c.CFUNCTYPE(c.c_size_t, c.POINTER(c.c_int16), c.c_size_t)
    poll_type = c.CFUNCTYPE(None)
    input_type = c.CFUNCTYPE(c.c_int16, c.c_uint, c.c_uint, c.c_uint, c.c_uint)
    state = {"format": 0, "frame": 0, "video_frames": 0, "last": None, "shutdown": False,
             "last_hash": None, "last_change_frame": 0}
    directory = str(core_path.parent).encode("utf-8")
    hashes, samples = set(), {}

    @environment_type
    def environment(command, data):
        command &= 0xFFFF
        if command in (9, 30, 31):  # System, assets, and save directory.
            c.cast(data, c.POINTER(c.c_char_p))[0] = directory
            return True
        if command == 10:
            pixel_format = c.cast(data, c.POINTER(c.c_int))[0]
            if pixel_format not in (0, 1, 2):
                return False
            state["format"] = pixel_format
            return True
        if command == 17:
            c.cast(data, c.POINTER(c.c_bool))[0] = False
            return True
        if command == 7:
            state["shutdown"] = True
            return True
        if command in (1, 11, 12, 16, 18, 35):
            return True
        return False

    @video_type
    def video(data, width, height, pitch):
        if not data or data == c.c_void_p(-1).value:
            return
        if width != 240 or height != 160 or pitch < width * (4 if state["format"] == 1 else 2):
            state["bad_video"] = (width, height, pitch)
            return
        raw = c.string_at(data, pitch * height)
        state["video_frames"] += 1
        state["last"] = (raw, width, height, pitch, state["format"])
        digest = hashlib.sha256(raw).hexdigest()
        if digest != state["last_hash"]:
            state["last_hash"], state["last_change_frame"] = digest, state["frame"]
        hashes.add(digest)
        if state["frame"] in (119, 599, frames - 1) or state["frame"] % 1200 == 1199:
            samples[state["frame"] + 1] = state["last"]

    @sample_type
    def audio_sample(left, right):
        pass

    @batch_type
    def audio_batch(data, count):
        return count

    @poll_type
    def input_poll():
        pass

    @input_type
    def input_state(port, device, index, button):
        if port != 0 or device != 1 or index:
            return 0
        return int(any(start <= state["frame"] < start + length and button == key
                       for start, length, key in presses))

    for name, callback_type, callback in (
            ("environment", environment_type, environment),
            ("video_refresh", video_type, video), ("audio_sample", sample_type, audio_sample),
            ("audio_sample_batch", batch_type, audio_batch),
            ("input_poll", poll_type, input_poll), ("input_state", input_type, input_state)):
        setter = getattr(core, "retro_set_" + name)
        setter.argtypes, setter.restype = [callback_type], None
        setter(callback)
    core.retro_api_version.restype = c.c_uint
    if core.retro_api_version() != 1:
        raise RuntimeError("Unsupported libretro API version")
    info = SystemInfo()
    core.retro_get_system_info.argtypes = [c.POINTER(SystemInfo)]
    core.retro_get_system_info(c.byref(info))
    core.retro_load_game.argtypes, core.retro_load_game.restype = [c.POINTER(GameInfo)], c.c_bool
    core.retro_init()
    loaded = False
    try:
        payload = rom_path.read_bytes()
        buffer = c.create_string_buffer(payload)
        game = GameInfo(str(rom_path).encode("utf-8"), c.cast(buffer, c.c_void_p), len(payload), None)
        loaded = core.retro_load_game(c.byref(game))
        if not loaded:
            raise RuntimeError("mGBA refused the ROM")
        for frame in range(frames):
            state["frame"] = frame
            core.retro_run()
            if state["shutdown"]:
                raise RuntimeError(f"Core requested shutdown at frame {frame}")
        if state.get("bad_video") or state["last"] is None:
            raise RuntimeError("Core did not produce valid GBA video")
        if len(hashes) < 2:
            raise RuntimeError("No changing video output was observed")
        raw, width, height, pitch, pixel_format = state["last"]
        rgb = rgb_frame(raw, width, height, pitch, pixel_format)
        nonblack = sum(any(rgb[i:i + 3]) for i in range(0, len(rgb), 3))
        unchanged = frames - 1 - state["last_change_frame"]
        status = "review" if nonblack == 0 and unchanged >= 180 else "pass"
        result = {"rom": str(rom_path), "rom_sha256": hashlib.sha256(payload).hexdigest(),
                  "core": info.name.decode(), "core_version": info.version.decode(),
                  "core_sha256": hashlib.sha256(core_path.read_bytes()).hexdigest(),
                  "frames": frames, "video_frames": state["video_frames"],
                  "unique_video_frames": len(hashes), "pixel_format": state["format"],
                  "last_frame_nonblack_pixels": nonblack, "unchanged_frames": unchanged,
                  "status": status, "scope": "Execution and rendered video only; battle/save regression remains required",
                  "presses": list(presses)}
        if output is not None:
            from PIL import Image
            for frame, sample in samples.items():
                raw, width, height, pitch, pixel_format = sample
                Image.frombytes("RGB", (width, height), rgb_frame(raw, width, height, pitch, pixel_format)).save(
                    output / f"frame-{frame:05d}.png")
            (output / "report.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        return result
    finally:
        if loaded:
            core.retro_unload_game()
        core.retro_deinit()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rom")
    parser.add_argument("--core", default=str(DEFAULT_CORE))
    parser.add_argument("--frames", type=int, default=1800)
    parser.add_argument("--press", action="append", default=[], help="start_frame:duration:button")
    parser.add_argument("--output")
    args = parser.parse_args()
    presses = []
    for value in args.press:
        start, length, button = value.split(":")
        start, length = int(start), int(length)
        if start < 0 or length <= 0 or button not in BUTTONS:
            parser.error("Invalid button schedule")
        presses.append((start, length, BUTTONS[button]))
    report = run(args.rom, args.core, args.frames, presses, args.output)
    print(json.dumps(report, ensure_ascii=True, indent=2))
    return 0 if report["status"] == "pass" else 2


if __name__ == "__main__":
    raise SystemExit(main())
