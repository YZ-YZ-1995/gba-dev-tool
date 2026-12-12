"""Trace ARMv4T instruction boundaries from the next108 cartridge startup."""

import re
from hashlib import sha256
from struct import iter_unpack, unpack_from


SOURCE = "scripts/audit_next108_native_code.py · 卡带启动、命令分派与回调 · ARM7TDMI 指令格式"
NATIVE_START, NATIVE_END = 0x3A4, 0x1DB67C
CALLBACK_SETTERS = {
    # Store r0 as a main-loop or interrupt callback.
    0x540: "034948608720c0000918002008707047c0220003",
    0x6F0: "0149c86070470000c0220003",
    0x6FC: "0149086170470000c0220003",
    0x708: "0149486170470000c0220003",
    # CreateTask, task lookup by function and task callback replacement.
    0xA8FB0: "f0b5021c0906090e00260c4fb0008019c500ec192079002812d12260e171",
    0xA91E4: "10b5031c0022064c90008018c00001190879012806d10868984203d1012007e0005e0003",
    0xA921C: "00b5031c002205490879012808d10868984205d11006000e07e00000005e0003",
    0xC7F80: "10b5074c07490b681a7991008918c900091908600020187010bc01bc00470000005e0003089d0302",
}
SPECIALS = (0x1DBA64, 0x1DC2AC)
DISPATCH = (
    (0x1DB67C, 0x1DBA08, "bb220bfeaa03ddd76aca61f8357a96a3353aec3d7fde3f93135241207f62c300"),
    (*SPECIALS, "73e2972a51ecdc9ba9fe3c5ff5aeb709aba4d09d44e75616dbd7005aa6aee5ca"),
    (0x525E98, 0x525F58, "590bd66ee54c2f68b42d4a6ae47fa9a96baec668bef9d22d0b1b2799c4f7ec85"),
    (0x1D77120, 0x1D7750C, "5fcc9cc07840e54d3a013ba0164399b2d16dbd42fe1864eaec55b11ba5e0bc55"),
    (0x1D79E50, 0x1D7A1BC, "33a906504ac61f4d63f37e44d3432295a67f9a2f3395738d4122d4ba07dde295"),
)
ADDITIONAL_DISPATCH = (
    (0x1D37CB0, 0x1D37FC0, "d0ba168a89f633cc3287062fa87055d82c2054ab9ff392172a9cf01a055f9d64",
     0x130FDA, "0549424610680078800040180068b6f172f80de00000b07cd309",
     "战斗 AI 命令分发表", "按战斗 AI 脚本操作码取函数指针。", "pret/pokeemerald/src/battle_ai_script_commands.c"),
    (0x5CDD00, 0x5CDF20, "6e6bcd37f6e3a6d7db06131cbea8ae2bcaefcbf820cee6fb2f319bf123047b83",
     0x15642C, "04493068007880004018006890f14afe0ce0000000dd5c08",
     "华丽大赛 AI 命令分发表", "按华丽大赛 AI 脚本操作码取函数指针。", "pret/pokeemerald/src/contest_ai.c"),
    (0x60AA88, 0x60ACE4, "8ba1549529bbe24489be34360545aaed404902f948f951aa7f0ed11bf2d17cc0",
     0x17F580, "034a890d89180968c16170477412000388aa6008",
     "宝可梦精灵动画回调表", "按动画编号取函数指针，写入精灵对象的回调字段。", "pret/pokeemerald/src/pokemon_animation.c"),
)


def signed(value, bits):
    sign = 1 << (bits - 1)
    return (value ^ sign) - sign


def thumb_target(pointer):
    if pointer & 1 and 0x08000000 <= pointer < 0x0E000000:
        return pointer & 0x01FFFFFE
    return None


def interval_mask(total, intervals):
    mask = bytearray(total)
    for start, end in intervals:
        low, high = max(0, start // 2), min(total, (end + 1) // 2)
        if low < high:
            mask[low:high] = b"\x01" * (high - low)
    return mask


def checked_table(rom, start, end, digest):
    table = rom[start:end]
    if sha256(table).hexdigest() != digest:
        raise ValueError(f"next108 原生命令分发表指纹不符：0x{start:08X}")
    return [word for (word,) in iter_unpack("<I", table)]


def directory_row(start, end, label, source, note):
    return {"start": start, "end": end, "kind": "data", "label": label, "source": source, "note": note}


def movement_dispatch(rom, targets):
    start, end = 0x50DC50, 0x50DEC8
    if (rom[0x93890:0x938AA] != bytes.fromhex("0b4a207f800080183223ca5e0068920012181268201c53f217fc")
            or unpack_from("<I", rom, 0x938C0)[0] != 0x0850DC50
            or unpack_from("<I", rom, 0x938F0)[0] != 0x0850DC50):
        raise ValueError("next108 地图人物动作分派锚点不符")
    words = checked_table(rom, start, end, "b250047ba6e9f689195137814f9705a64a7c67c32bc1aa154d9b9500e8dca202")
    source = "next108 双层动作分派 0x00093890、0x000938CA · pret/pokeemerald/src/event_object_movement.c"
    yield directory_row(start, end, "地图人物动作步骤目录", source, "158 种动作各指向一张步骤指针表。")
    starts = sorted(word - 0x08000000 for word in words)
    bounds = sorted([*starts, 0x50E5DC, 0x50E87C])
    for low, high in zip(bounds, bounds[1:]):
        if low == 0x50E5DC:
            continue
        # shortcut: where adjacent tables leave an ambiguous gap, verify only the first step.
        steps = [thumb_target(word) for (word,) in iter_unpack("<I", rom[low:min(high, low + 32)])]
        if not 0 < high - low <= 32 or any(target is None for target in steps):
            steps, high = steps[:1], low + 4
        if not steps or any(target is None or not 0x3A4 <= target < len(rom) for target in steps):
            raise ValueError(f"next108 地图人物动作步骤不符：0x{low:08X}")
        targets.update(steps)
        yield directory_row(low, high, "地图人物动作步骤指针", source, "动作分派按当前步骤取原生 Thumb 函数。")


def branch_target(pc, first, second):
    return pc + 4 + 2 * signed(((first & 0x7FF) << 11) | (second & 0x7FF), 22)


def weather_dispatch(rom, roots):
    """Check all four weather callback slots and the distinct table immediately after them."""
    # All five readers pass a function pointer in r0 to the same BX r0 thunk.
    readers = (
        (0xAB0C6, "0c482101091808683bf2ffff", 0xAB0F8, 0x0854C150),
        (0xAB174, "0b49da23db00d018007800010831401800683bf2a3ff", 0xAB1A4, 0x0854C150),
        (0xAB1CC, "144881463078000149460c31401800683bf278ff", 0xAB220, 0x0854C150),
        (0xAB22C, "0b48317809010430091808683bf24aff", 0xAB25C, 0x0854C150),
        (0xAB23C, "08490948094a801800788000401800683bf240ff", 0xAB260, 0x0854C240),
    )
    if (rom[0x2E70D0:0x2E70D2] != b"\x00\x47" or
            any(not rom.startswith(bytes.fromhex(signature), pc) or unpack_from("<I", rom, at)[0] != pointer
                for pc, signature, at, pointer in readers)):
        raise ValueError("next108 天气回调读取点不符")
    for word in checked_table(rom, 0x54C150, 0x54C250,
                              "791df212c40ab68d1650c262473e3639d746fbc6ce23c65959c246f854053b5c"):
        target = thumb_target(word)
        if target is None or not 0xAB26C <= target <= 0xAEB2C:
            raise ValueError("next108 天气回调入口不符")
        roots.add(target)
    yield directory_row(0x54C150, 0x54C240, "地图天气效果回调表",
                        "原生读取 0x000AB0C6、0x000AB22C、0x000AB174、0x000AB1CC",
                        "按天气编号索引 15 行，每行 16 B。四个 Thumb 指针分别用于初始化、逐帧更新、立即启动和退出。")
    yield directory_row(0x54C240, 0x54C250, "天气调色板状态回调表", "原生读取 0x000AB23C",
                        "天气任务按状态字节索引四个 Thumb 指针，后两个槽位共用入口。")


def controller_dispatch(rom, roots):
    """The nine controller loops share a 0..56 bounds check and call through BX r0."""
    readers = (0x57524, 0x5F1A0, 0x643D0, 0x14AEEC, 0x1593A8, 0x168414, 0x186528, 0x189988, 0x1BAE30)
    digest = sha256()
    for pc in readers:
        first, second = unpack_from("<HH", rom, pc + 14)
        if (rom[pc - 8:pc + 14] != bytes.fromhex("0948590209180878382811d807480978890009180868")
                or first & 0xF800 != 0xF000 or second < 0xF800
                or branch_target(pc + 14, first, second) != 0x2E70D0
                or rom[pc + 32:pc + 36] != bytes.fromhex("64300202")):
            raise ValueError(f"next108 对战控制器分派读取点不符：0x{pc:08X}")
        start = unpack_from("<I", rom, pc + 36)[0] - 0x08000000
        end = start + 57 * 4
        data = rom[start:end]
        digest.update(data)
        for word, in iter_unpack("<I", data):
            target = thumb_target(word)
            if target is None or not NATIVE_START <= target < len(rom) - 1:
                raise ValueError(f"next108 对战控制器命令入口不符：0x{word:08X}")
            roots.add(target)
        yield directory_row(start, end, "对战控制器命令分发表", f"原生读取 0x{pc:08X}、BX R0 跳板 0x002E70D0",
                            "从 0x02023064 起按对战位置读取命令首字节。编号 0 至 56 各对应一个 Thumb 函数指针。")
    if digest.hexdigest() != "abc521976e4b11e816854de8554689b39fd9409be3af7dae28eca1768ac4185d":
        raise ValueError("next108 对战控制器命令分发表指纹不符")


def indexed_dispatch(rom, roots):
    """Two indexed dispatchers with non-pointer slots that split ordinary pointer runs."""
    if (rom[0x22C04:0x22C28] != bytes.fromhex("192d00d90025002c02d0012c16d01ae0002d07d00848a90009180a68301c391cc4f258fa")
            or unpack_from("<I", rom, 0x22C3C)[0] != 0x082F43CC
            or rom[0x2E70D8:0x2E70DA] != b"\x10\x47"):
        raise ValueError("next108 编号回调读取点不符")
    slots = checked_table(rom, 0x2F43CC, 0x2F4434, "32feb8bb590d5afc8778704641e93b30a1bdd2b237b056d95dfab617d88e2c01")
    if (rom[0x292E8:0x29308] != bytes.fromhex("094d2f1de10048190078b04203d1c819006801f017fa601c0006040e092cf1d9")
            or unpack_from("<I", rom, 0x29310)[0] != 0x082FB40C
            or rom[0x29326:0x2932E] != bytes.fromhex("01f019fabdf2d1fe")
            or rom[0x2A744:0x2A74A] != bytes.fromhex("044a89180860")
            or rom[0x2A758:0x2A770] != bytes.fromhex("28300000024800680249401800687047f82c020228300000")):
        raise ValueError("next108 状态回调读取点不符")
    pairs = checked_table(rom, 0x2FB40C, 0x2FB45C, "b6abe8a1e1ce5f5af755a6c28a93767d3ae216775401e59c22a21cd2a277b271")
    if slots[0] or pairs[::2] != list(range(10)):
        raise ValueError("next108 回调编号不符")
    for word in slots[1:] + pairs[1::2]:
        target = thumb_target(word)
        if target is None or not 0x22C58 <= target < 0x2A72C:
            raise ValueError("next108 编号回调入口不符")
        roots.add(target)
    yield directory_row(0x2F43CC, 0x2F4434, "编号回调指针表", "原生读取 0x00022C04、BX R2 跳板 0x002E70D8",
                        "编号 0 对应空指针。编号 1 至 25 按 4 字节索引，读取 Thumb 回调并调用。")
    yield directory_row(0x2FB40C, 0x2FB45C, "状态编号与回调配对表", "原生读取 0x000292E8、0x00029326",
                        "十行，每行 8 B。按编号 0 至 9 查找，将行内 +4 的函数指针写入状态结构 +0x3028，随后取回并调用。")


def callback_entry(rom, pointer, blocked, *, allow_leaf=False):
    """Require a word-aligned Thumb entry, not just an odd address in the code bank."""
    target = pointer - 0x08000001
    limit = min(len(rom), NATIVE_END)
    if target & 3 or not NATIVE_START <= target < limit - 1 or blocked[target // 2]:
        return None
    if unpack_from("<H", rom, target)[0] in (0xB500, 0xB510, 0xB530, 0xB570, 0xB5F0):
        return target
    # Only within pointer arrays: a short straight-line leaf ending in BX lr.
    if allow_leaf:
        for pc in range(target, min(target + 96, limit - 1), 2):
            if blocked[pc // 2]:
                break
            insn = unpack_from("<H", rom, pc)[0]
            if insn == 0x4770:
                return target
            if not (0 < insn < 0x4400 or 0x4800 <= insn < 0xB000):
                break
    return None


def callback_roots(rom, excluded, roots):
    """Recover independent callback roots even when their callers use indirect dispatch."""
    blocked = interval_mask(len(rom) // 2, excluded)
    limit = min(len(rom), NATIVE_END)
    tables = set()
    for pc in range(NATIVE_START, limit - 7, 2):
        if not 0x48 <= rom[pc + 1] <= 0x4F or blocked[pc // 2]:
            continue
        reg = rom[pc + 1] & 7
        literal = ((pc + 4) & ~3) + rom[pc] * 4
        if not pc + 4 <= literal <= limit - 4 or any(blocked[literal // 2:literal // 2 + 2]):
            continue
        value = unpack_from("<I", rom, literal)[0]
        if value & 3 == 0 and 0x08000000 + NATIVE_END <= value <= 0x08000000 + len(rom) - 12:
            tables.add(value - 0x08000000)
        target = callback_entry(rom, value, blocked)
        if target is None:
            continue
        # LDR rn,=callback; STR rn,[rm,#0 or #28] in task/sprite updates.
        store = unpack_from("<H", rom, pc + 2)[0]
        if store & 0xFFC0 in (0x6000, 0x61C0) and store & 7 == reg and store >> 3 & 7 != reg:
            end = pc + 4
        elif reg == 0:
            call = pc + (4 if store & 0xFF00 == 0x2100 else 2)
            first, second = unpack_from("<HH", rom, call)
            if (first & 0xF800 != 0xF000 or second < 0xF800
                    or branch_target(call, first, second) not in CALLBACK_SETTERS):
                continue
            end = call + 4
        else:
            continue
        if end <= literal and not any(blocked[pc // 2:end // 2]):
            roots.add(target)

    for start in sorted(tables):
        targets = set()
        end = start
        while end <= len(rom) - 4 and not any(blocked[end // 2:end // 2 + 2]):
            target = callback_entry(rom, unpack_from("<I", rom, end)[0], blocked, allow_leaf=True)
            if target is None:
                break
            targets.add(target)
            end += 4
        if len(targets) >= 3:
            roots.update(targets)
            yield directory_row(start, end, "连续 Thumb 函数指针", SOURCE,
                                "PC 相对加载指向至少三个不同的 Thumb 入口。逐项核对保存 LR 的函数序言或以 BX LR 返回的短例程。")


def switch_table(rom, pc, visited, blocked):
    """Recognize a guarded Thumb switch ending in MOV pc,r0, never a raw pointer run."""
    if pc < 12 or not all(visited[pc // 2 - 6:pc // 2]):
        return None
    guard, branch, shift, load, add, read = unpack_from("<6H", rom, pc - 12)
    # A long default branch is BLS over B (one halfword) or BL (two halfwords).
    if guard == 0xD900 and branch & 0xF800 == 0xE000:
        compare_at = pc - 14
        default = pc - 6 + 2 * signed(branch & 0x7FF, 11)
    elif (pc >= 16 and guard & 0xF800 == 0xF000 and branch >= 0xF800
          and unpack_from("<H", rom, pc - 14)[0] == 0xD901):
        compare_at = pc - 16
        default = branch_target(pc - 12, guard, branch)
    elif branch & 0xFF00 == 0xD800:
        compare_at = pc - 12
        default = pc - 6 + 2 * signed(branch & 255, 8)
    else:
        return None
    if compare_at < 0 or not all(visited[compare_at // 2:pc // 2 - 6]):
        return None
    cmp = unpack_from("<H", rom, compare_at)[0]
    if cmp & 0xF800 == 0x2800:
        index, maximum = (cmp >> 8) & 7, cmp & 255
    elif compare_at >= 4 and all(visited[compare_at // 2 - 2:compare_at // 2]):
        # Large switches use a literal (LDR r1; MOV r7,r0; CMP r5,r1) or
        # a doubled immediate (MOVS r0,#n; LSLS r0,r0,#1; CMP r1,r0).
        first, second = unpack_from("<HH", rom, compare_at - 4)
        if cmp == 0x428D and first & 0xFF00 == 0x4900 and second == 0x1C07:
            limit_at = (compare_at & ~3) + (first & 255) * 4
            if limit_at + 4 > len(rom):
                return None
            index, maximum = 5, unpack_from("<I", rom, limit_at)[0]
        elif cmp == 0x4281 and first & 0xFF00 == 0x2000 and second == 0x0040:
            index, maximum = 1, (first & 255) * 2
        else:
            return None
    else:
        return None
    # CMP rn,#max / ... / LSLS r0,rn,#2 / LDR r1,=table / ADDS r0,r0,r1 / LDR r0,[r0].
    if (maximum > 511 or shift != 0x80 | (index << 3)
            or load & 0xFF00 != 0x4900 or add != 0x1840 or read != 0x6800):
        return None
    literal = ((pc - 2) & ~3) + (load & 255) * 4
    if literal + 4 > len(rom):
        return None
    start = unpack_from("<I", rom, literal)[0] - 0x08000000
    end = start + (maximum + 1) * 4
    if (start % 4 or not literal + 4 <= start <= pc + 64 or end > len(rom)
            or not 0 <= default < len(rom) - 1 or pc - 8 <= default < end
            or any(blocked[start // 2:end // 2]) or any(visited[start // 2:end // 2])):
        return None
    # MOV pc preserves Thumb state. Table entries are even local branch destinations.
    targets = [word - 0x08000000 for word, in iter_unpack("<I", rom[start:end])]
    if any(t & 1 or not end <= t < min(len(rom) - 1, pc + 8192) or blocked[t // 2] for t in targets):
        return None
    return start, end, targets


def trace_thumb(rom, roots, excluded=(), *, callback_setters=(), follow_native_pointers=False):
    """Return reachable Thumb halfwords and actual PC-relative loads."""
    total = len(rom) // 2
    blocked = interval_mask(total, excluded)
    roots = tuple(roots)

    while True:
        visited = bytearray(total)
        literals = set()
        switches = set()
        branches = list(roots)
        while branches:
            pc = branches.pop()
            previous_load = None
            while (0 <= pc < total * 2 and pc % 2 == 0
                   and not blocked[pc // 2] and not visited[pc // 2]):
                insn = unpack_from("<H", rom, pc)[0]
                next_pc = pc + 2
                finish = False
                load = None
                if insn < 0x4400:
                    pass
                elif insn < 0x4700:
                    if not (insn & 0xC0):
                        break
                    finish = (insn & 0x87) == 0x87 and (insn & 0x300) != 0x100
                    if insn == 0x4687 and (table := switch_table(rom, pc, visited, blocked)):
                        start, end, targets = table
                        switches.add((start, end))
                        branches.extend(targets)
                elif insn < 0x4800:
                    if insn & 0x87:
                        break
                    if previous_load is not None and (insn >> 3 & 15) == previous_load[0]:
                        if (target := thumb_target(previous_load[1])) is not None:
                            branches.append(target)
                    finish = True
                elif insn < 0x5000:
                    literal = ((pc + 4) & ~3) + (insn & 255) * 4
                    if literal + 4 <= len(rom):
                        literals.add(literal)
                        load = insn >> 8 & 7, unpack_from("<I", rom, literal)[0]
                        # Follow address-taken functions in reachable code even when the
                        # callback is passed through a register before it is stored.
                        if (follow_native_pointers and not any(blocked[literal // 2:literal // 2 + 2])
                                and (callback := callback_entry(rom, load[1], blocked)) is not None):
                            branches.append(callback)
                elif insn < 0xB100:
                    pass
                elif (insn & 0xF600) == 0xB400:  # PUSH/POP, bit 8 selects LR/PC.
                    if not (insn & 0x1FF):
                        break
                    finish = (insn & 0x0900) == 0x0900
                elif 0xC000 <= insn < 0xD000:  # STMIA/LDMIA.
                    if not (insn & 255):
                        break
                elif 0xD000 <= insn < 0xDE00:
                    branches.append(pc + 4 + 2 * signed(insn & 255, 8))
                elif 0xDF00 <= insn <= 0xDF2A:
                    finish = insn in (0xDF00, 0xDF26)  # BIOS resets do not return.
                elif 0xE000 <= insn < 0xE800:
                    branches.append(pc + 4 + 2 * signed(insn & 0x7FF, 11))
                    finish = True
                elif 0xF000 <= insn < 0xF800 and pc + 4 <= len(rom) and not blocked[pc // 2 + 1]:
                    second = unpack_from("<H", rom, pc + 2)[0]
                    if second < 0xF800:
                        break
                    target = branch_target(pc, insn, second)
                    if not 0 <= target < len(rom):
                        break
                    branches.append(target)
                    if target in callback_setters and previous_load is not None and previous_load[0] == 0:
                        if (callback := thumb_target(previous_load[1])) is not None:
                            branches.append(callback)
                    visited[pc // 2 + 1] = 1
                    next_pc = pc + 4
                else:
                    break
                visited[pc // 2] = 1
                if finish:
                    break
                # CreateTask often sets priority in r1 between loading r0 and calling the setter.
                if insn & 0xFF00 == 0x2100 and previous_load and previous_load[0] == 0:
                    load = previous_load
                pc, previous_load = next_pc, load

        colliding = {at for at in literals if any(visited[at // 2:at // 2 + 2])}
        if not colliding:
            if any(any(visited[a // 2:b // 2]) for a, b in switches):
                raise ValueError("Thumb 跳转表与指令范围重叠")
            return visited, literals, switches
        for at in colliding:
            blocked[at // 2:at // 2 + 2] = b"\x01\x01"


def native_code_spans(rom, *, excluded=(), documented=(), animation_callbacks=()):
    """Yield ranges traced from startup and verified native function directories."""
    if (rom[:4] != b"\x7f\0\0\xea"
            or rom[0x228:0x234] != bytes.fromhex("14109fe50fe0a0e111ff2fe1")
            or unpack_from("<I", rom, 0x244)[0] != 0x080003A5):
        raise ValueError("next108 ARM 启动切换到 Thumb 的锚点不符")
    if (rom[0x42E:0x438] != bytes.fromhex("014b18470000f1dfcf08")
            or rom[0xCFDFF0:0xCFE028] != bytes.fromhex(
                "03480078f02805d1df2001df00df00003001000400f068f9"
                "04480078044b002803d1398d01200840024b9f4630350003550400083d040008")
            or any(not rom.startswith(bytes.fromhex(signature), at) for at, signature in CALLBACK_SETTERS.items())):
        raise ValueError("next108 启动续接分支或回调设置锚点不符")
    if (rom[0x99300:0x99308] != bytes.fromhex("0449800b40180068")
            or unpack_from("<I", rom, 0x99314)[0] != 0x081DBA64
            or unpack_from("<I", rom, 0x99348)[0] != 0x081DBA64):
        raise ValueError("next108 地图 special 函数指针表锚点不符")

    roots = {0x3A4, 0x43C, 0x454, *animation_callbacks}
    directories = list(movement_dispatch(rom, roots))
    directories.extend(weather_dispatch(rom, roots))
    directories.extend(controller_dispatch(rom, roots))
    directories.extend(indexed_dispatch(rom, roots))
    tables = list(DISPATCH)
    for start, end, digest, read, signature, label, note, reference in ADDITIONAL_DISPATCH:
        evidence = bytes.fromhex(signature)
        if rom[read:read + len(evidence)] != evidence:
            raise ValueError(f"next108 原生命令读取点不符：0x{read:08X}")
        tables.append((start, end, digest))
        source = f"next108 原生读取 0x{read:08X} · {reference}"
        directories.append(directory_row(start, end, label, source, f"{(end - start) // 4} 个 4 B 槽位。{note}"))
    for start, end, digest in tables:
        for word in checked_table(rom, start, end, digest):
            target = thumb_target(word)
            if target is None or not 0x3A4 <= target < len(rom):
                raise ValueError(f"next108 原生命令入口无效：0x{word:08X}")
            roots.add(target)

    start, end = SPECIALS
    yield {"start": start, "end": end, "kind": "data", "label": "地图脚本特殊函数指针表",
           "source": "next108 地图脚本 special / specialvar · 读取点 0x00099300 与 0x0009932A",
           "note": "530 个 4 B 原生 Thumb 函数指针。", "family": "scripts"}
    dispatch_extents = tuple((start, end) for start, end, _ in tables) + tuple(
        (row["start"], row["end"]) for row in directories)
    excluded = (*excluded, *dispatch_extents)
    callbacks = list(callback_roots(rom, excluded, roots))
    yield from directories
    yield from callbacks
    excluded = (*excluded, *((row["start"], row["end"]) for row in callbacks))
    visited, literals, switches = trace_thumb(rom, sorted(roots), excluded, callback_setters=CALLBACK_SETTERS,
                                             follow_native_pointers=True)
    documented = interval_mask(len(visited), (*documented, *excluded))
    for start, end in sorted(switches):
        if not any(documented[start // 2:end // 2]):
            yield directory_row(start, end, "Thumb 条件跳转表", SOURCE,
                                "比较指令限定索引上界，按 4 字节读取目标地址并写入 PC。")
    for match in re.finditer(rb"\x01+", visited):
        for unexplained in re.finditer(rb"\x00+", documented[match.start():match.end()]):
            start, end = match.start() + unexplained.start(), match.start() + unexplained.end()
            yield {"start": start * 2, "end": end * 2, "kind": "code", "label": "原生 Thumb 指令",
                   "source": SOURCE, "note": "从启动、命令分派或回调入口沿静态控制流追踪，含有界跳转表分支。"}
    for at in sorted(literals):
        if not any(documented[at // 2:at // 2 + 2]):
            yield {"start": at, "end": at + 4, "kind": "data", "label": "Thumb 字面量",
                   "source": SOURCE, "note": "可达 Thumb 指令从该地址读取 32 位常量。"}
