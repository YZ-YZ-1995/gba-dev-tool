"""Trace verified next108 field bytecode from native map event references."""

from collections import defaultdict
from hashlib import sha256
import struct

from audit_next108_map_names import SCRIPT_TYPES, map_catalog, pointer, verify_standard
from audit_next108_rom_map import overlaps, span, union
from gba_tool.adapters import _charmap
from gba_tool.native_champions_mega_pickup import UNUSED_ARRAYS


DISPATCH_START, DISPATCH_END = 0x1DB67C, 0x1DBA08
DISPATCH_SHA = "bb220bfeaa03ddd76aca61f8357a96a3353aec3d7fde3f93135241207f62c300"
STD_START, STD_END = 0x1DC2A0, 0x1DC2CC
SOURCE = "地图事件／进图指针；原生事件命令表 0x001DB67C 与处理函数读回"

# Lengths include the opcode. Derived from reads of ScriptContext+8 in the
# ROM handlers, including calls to ScriptReadHalfword and ScriptReadWord.
# A zero denotes variable or runtime-relative encoding not followed here.
WIDTHS = (
    1, 1, 1, 1, 5, 5, 6, 6, 2, 2, 3, 3, 1, 1, 2, 6,
    3, 6, 6, 6, 3, 9, 5, 5, 5, 5, 5, 3, 3, 6, 0, 0,
    0, 5, 5, 5, 5, 3, 5, 1, 3, 3, 3, 3, 5, 1, 1, 3,
    1, 3, 1, 4, 3, 1, 3, 2, 2, 8, 8, 8, 3, 8, 8, 8,
    8, 8, 5, 1, 5, 5, 5, 5, 3, 5, 5, 3, 3, 3, 3, 7,
    9, 3, 5, 3, 5, 3, 5, 7, 5, 5, 1, 4, 0, 1, 1, 1,
    3, 3, 3, 7, 3, 4, 1, 5, 1, 1, 1, 1, 1, 1, 3, 5,
    6, 6, 1, 5, 5, 5, 1, 2, 5, 0, 3, 5, 3, 4, 2, 4,
    4, 4, 4, 4, 4, 6, 5, 5, 5, 3, 4, 1, 1, 1, 1, 3,
    6, 6, 6, 4, 1, 4, 3, 2, 3, 3, 2, 5, 3, 4, 3, 3,
    1, 5, 9, 1, 3, 1, 2, 3, 6, 5, 9, 3, 5, 5, 1, 5,
    5, 8, 1, 3, 3, 3, 6, 1, 0, 0, 0, 0, 0, 0, 0, 0,
    3, 3, 3, 2, 8, 1, 4, 1, 1, 1, 1, 1, 1, 3, 3, 1,
    1, 8, 4, 3, 1, 3, 1, 8, 1, 1, 1, 5, 2, 4, 4, 5,
    8, 4, 6,
)
TERMINALS = {0x02, 0x03, 0x05, 0x08, 0x0C, 0x0D, 0x5E, 0x5F}
BRANCHES = {0x04: 1, 0x05: 1, 0x06: 2, 0x07: 2}
STD_BRANCHES = {0x08: 1, 0x09: 1, 0x0A: 2, 0x0B: 2}
TRAINER_POINTERS = (2, 3, 3, 1, 3, 2, 4, 3, 4, 2, 2, 2, 2)
TRAINER_CONTINUATIONS = (1, 2, 6, 8)


def map_entries(rom, header, key):
    events = pointer(rom, header + 4, 20, 4)
    if events is not None:
        for slot, stride, field in ((0, 24, 16), (2, 16, 12), (3, 12, 8)):
            count = rom[events + slot]
            start = pointer(rom, events + 4 + slot * 4, count * stride, 2)
            if start is None or (*key, slot) in UNUSED_ARRAYS:
                continue
            for row in range(start, start + count * stride, stride):
                if slot != 3 or rom[row + 5] <= 4:
                    yield pointer(rom, row + field, 1)

    start = pointer(rom, header + 8, 1)
    if start is None:
        return
    table_entries = []
    for row in range(start, min(start + 36, len(rom)), 5):
        tag = rom[row]
        if tag == 0:
            break
        target = pointer(rom, row + 1, 1)
        if tag not in SCRIPT_TYPES or target is None:
            return
        if tag in (2, 4):
            entries = []
            for cell in range(target, min(target + 8 * 128 + 2, len(rom) - 1), 8):
                variable = struct.unpack_from("<H", rom, cell)[0]
                if not variable:
                    table_entries.extend(entries)
                    break
                address = pointer(rom, cell + 4, 1)
                if not 0x4000 <= variable <= 0x80FF or address is None:
                    break
                entries.append(address)
        else:
            table_entries.append(target)
    else:
        return
    yield from table_entries


def command(rom, at, standard_entries):
    if at is None or not DISPATCH_END <= at < len(rom):
        return None
    opcode = rom[at]
    if opcode >= len(WIDTHS):
        return None
    branches = []
    size = WIDTHS[opcode]
    if opcode == 0x5C and at + 2 <= len(rom):
        mode = rom[at + 1]
        if mode >= len(TRAINER_POINTERS):
            return None
        size = 6 + 4 * TRAINER_POINTERS[mode]
        arguments = [pointer(rom, cell, 1) for cell in range(at + 6, at + size, 4)]
        if any(value is None for value in arguments):
            return None
        if mode in TRAINER_CONTINUATIONS:
            branches.append(arguments[-1])
    if not size or at + size > len(rom):
        return None
    if opcode in (0x06, 0x07, 0x0A, 0x0B) and rom[at + 1] > 5:
        return None
    if opcode in BRANCHES:
        branches.append(pointer(rom, at + BRANCHES[opcode], 1))
    if opcode in STD_BRANCHES:
        index = rom[at + STD_BRANCHES[opcode]]
        if index >= len(standard_entries):
            return None
        branches.append(standard_entries[index])
    end = at + size
    if opcode not in TERMINALS:
        branches.append(end)
    return end, branches


def verified_commands(rom, entries, standard_entries):
    pending = sorted(entries)
    commands, reject = {}, set()
    callers = defaultdict(set)
    while pending:
        at = pending.pop()
        if at in commands or at in reject:
            continue
        parsed = command(rom, at, standard_entries)
        if parsed is None:
            reject.add(at)
            continue
        commands[at] = parsed
        for target in parsed[1]:
            callers[target].add(at)
        pending.extend(parsed[1])

    previous_at = previous_end = 0
    for at, (end, _) in sorted(commands.items()):
        if at < previous_end:
            reject.update((previous_at, at))
        if end > previous_end:
            previous_at, previous_end = at, end

    pending = list(reject)
    while pending:
        at = pending.pop()
        for caller in callers[at] - reject:
            reject.add(caller)
            pending.append(caller)
    verified = {}
    pending = sorted(entries - reject)
    while pending:
        at = pending.pop()
        if at not in verified:
            verified[at], successors = commands[at]
            pending.extend(successors)
    return verified


def text_end(rom, start):
    """Read an FF-terminated message, including substitutions and colour changes."""
    glyphs = _charmap()[0]
    limit = min(start + 4096, len(rom))
    at = start
    while at < limit:
        code = rom[at]
        if code == 0xFF:
            return at + 1 if rom[start:at].strip(b"\x00") else None
        if code == 0xFD and at + 1 < limit and 1 <= rom[at + 1] <= 5:
            at += 2
        elif code == 0xFC and at + 2 < limit and rom[at + 1] in (1, 2, 3) and rom[at + 2] < 16:
            at += 3
        elif rom[at:at + 2] == b"\xf9\xd3":
            at += 2
        else:
            for width in (5, 2, 1):
                if at + width <= limit and rom[at:at + width] in glyphs:
                    at += width
                    break
            else:
                return None
    return None


def text_spans(rom, verified, code_ranges):
    locations = set()
    for start, end in verified.items():
        opcode = rom[start]
        if opcode == 0x5C:
            limit = end - 4 if rom[start + 1] in TRAINER_CONTINUATIONS else end
            cells = range(start + 6, limit, 4)
        elif opcode in (0x67, 0x9B, 0xDB, 0xDF):
            cells = (start + 1,)
        elif (opcode == 0x0F and rom[start + 1] == 0 and end in verified
              and rom[end] == 0x09 and 2 <= rom[end + 1] <= 6):
            cells = (start + 2,)
        else:
            continue
        locations.update(pointer(rom, cell, 1) for cell in cells)

    inside_code = overlaps(code_ranges)
    for start in sorted(locations - {None}):
        end = text_end(rom, start)
        if end is None:
            continue
        row = span(start, end, "data", "地图事件对话文本", SOURCE,
                   "地图脚本的对话或战斗文本指针，按游戏字表、控制码及 FF 终止读回。")
        if not inside_code(row):
            yield dict(row, family="text")


def field_script_spans(rom):
    verify_standard(rom)
    if (len(WIDTHS) * 4 != DISPATCH_END - DISPATCH_START
            or sha256(rom[DISPATCH_START:DISPATCH_END]).hexdigest() != DISPATCH_SHA
            or pointer(rom, 0x99530, 4, 4) != STD_START
            or pointer(rom, 0x99534, 4, 4) != STD_END):
        raise ValueError("原生地图事件脚本命令表不符")
    standard_entries = [pointer(rom, cell, 1) for cell in range(STD_START, STD_END, 4)]
    if any(entry is None for entry in standard_entries):
        raise ValueError("原生公共事件脚本指针不符")
    owners = defaultdict(set)
    maps, _ = map_catalog(rom)
    for key, (_, header, _, _) in maps.items():
        for target in map_entries(rom, header, key):
            if target is not None:
                owners[target].add(key)

    verified = verified_commands(rom, set(owners).union(standard_entries), standard_entries)
    yield dict(span(DISPATCH_START, DISPATCH_END, "data", "地图事件脚本命令分发表", SOURCE), family="scripts")
    yield dict(span(STD_START, STD_END, "data", "公共事件脚本指针表", SOURCE), family="scripts")
    code_ranges = union(verified.items())
    for start, end in code_ranges:
        note = "从标准版地图事件、地图脚本或公共脚本指针追踪，核对操作码、参数长度和控制流。"
        yield dict(span(start, end, "code", "地图事件脚本字节码", SOURCE, note), family="scripts")
    yield from text_spans(rom, verified, code_ranges)
    for at, keys in sorted(owners.items()):
        if at in verified:
            records = [{"group": group, "id": index, "name": maps[group, index][3]} for group, index in sorted(keys)]
            yield dict(span(at, verified[at], "code", "地图事件脚本入口", SOURCE), family="maps", maps=records)
