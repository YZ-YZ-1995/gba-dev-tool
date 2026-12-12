"""Read-only, fingerprint-locked evidence for UE55 move ID expansion.

Capstone/Unicorn are optional research tools; ordinary audit uses stdlib.
"""

import argparse
import hashlib
import json
from pathlib import Path
import re
import struct
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from gba_tool.rom_profiles import verified_rom_path
SHA256 = "54fcca2edaeb359867d7bd3fc5bd88687e84ea069488be1b0a011bb3eefae6cc"
TABLES = {
    "move_stats": (0x1D863B9, 938, 12),
    "move_names": (0x1D3022C, 938, 13),
    "move_description_pointers": (0x1D2AD00, 937, 4),
    "move_animation_pointers": (0x1D0AB00, 1030, 4),
}
EVIDENCE = [
    (0xA3A10, "00b5011c0904090c", "DoMoveAnim preserves move argument as u16"),
    (0xA3A28, "0648012200f00cf8", "Loads animation table; calls 0xA3A48 with isMoveAnim=1"),
    (0xA3A44, "00abd009", "Native move-animation table address"),
    (0xA3A78, "404680008246", "Battle path computes u16 move_id*4"),
    (0xA3AEC, "404680008246", "Contest path computes u16 move_id*4"),
    (0xA3B56, "0098504400680d490860", "Loads selected animation pointer and stores script pointer"),
    (0x1D0BB18, "08", "Shared default animation script: end command"),
    (0x38830, "20884200121892000548", "Move*12 loads PP-field interior base via 0x38850"),
    (0x38992, "20884200121892001748", "Move*12 loads PP-field interior base via 0x389F8"),
    (0x69172, "30884200121892000348", "Move*12 loads PP-field interior base via 0x69188"),
    (0x69214, "00884200121892000448", "Move*12 loads PP-field interior base via 0x69230"),
    (0x6B7EE, "00884200121892000d48", "Move*12 loads PP-field interior base via 0x6B82C"),
    (0x1D53D48, "1848f1f70ffb0130", "Random selected move is random_helper(937)+1"),
    (0x1D53DAC, "a9030000", "Random move range is 937, independent of concrete move 937 uses"),
    (0x1D38094, "164b1847", "Random helper tail-call to unsigned remainder implementation"),
    (0x1D380F0, "e17b2e08", "Unsigned remainder Thumb address"),
    (0x1D5F0EA, "93494f2b00d1b7e0cbe0", "Ability 79 loads slicing list and enters native membership branch"),
    (0x1D5F338, "9643d709", "Unique Sharpness slicing list base"),
    (0x1D5F29E, "c0246401", "Sharpness membership chooses 0x1800 (1.5 times 0x1000)"),
    (0x1D5DCDE, "337a5b0602d501342406240e", "Move flags bit 0x40 increases critical-hit stage by one"),
    (0x1D5F064, "0c2343430b4ad018037a10b50c00db0701d400200ce0", "Move flags bit zero gates native contact helper"),
]


def pointer_words(data):
    for match in re.finditer(b"[\x08\x09]", data):
        at = match.start() - 3
        if at >= 0:
            value = struct.unpack_from("<I", data, at)[0]
            if 0x08000000 <= value < 0x0A000000:
                yield at, value - 0x08000000


def literal_users(data):
    users = {}
    for at in range(0, len(data) - 2, 2):
        halfword = struct.unpack_from("<H", data, at)[0]
        if halfword & 0xF800 == 0x4800:
            literal = ((at + 4) & ~3) + (halfword & 255) * 4
            if literal + 4 <= len(data):
                users.setdefault(literal, []).append(at)
    return users


def audit(data):
    for at, expected, _ in EVIDENCE:
        assert data[at:at + len(bytes.fromhex(expected))] == bytes.fromhex(expected), hex(at)
    for move_id in range(938, 1030):
        assert struct.unpack_from("<I", data, 0x1D0AB00 + move_id * 4)[0] == 0x09D0BB18
    for at in (0x38850, 0x389F8, 0x69188, 0x69230, 0x6B82C):
        assert struct.unpack_from("<I", data, at)[0] == 0x09D863BD
    users = literal_users(data)
    result = {}
    words = list(pointer_words(data))
    for name, (start, count, stride) in TABLES.items():
        end = start + count * stride
        refs = [
            {"offset": f"0x{at:X}", "target": f"0x{target:X}",
             "delta": target - start,
             "possible_thumb_literal_users": [f"0x{x:X}" for x in users.get(at, [])]}
            for at, target in words if start <= target < end
        ]
        result[name] = {"start": f"0x{start:X}", "count": count, "stride": stride,
                        "end": f"0x{end:X}", "tail_bytes": data[end:end + 48].hex(),
                        "base_references": sum(ref["delta"] == 0 for ref in refs),
                        "interior_references": sum(ref["delta"] != 0 for ref in refs),
                        "references": refs}
    assert result["move_stats"]["base_references"] == 271
    assert result["move_names"]["base_references"] == 57
    return {"source_sha256": SHA256, "read_only": True, "tables": result,
            "native_evidence": [{"offset": f"0x{at:X}", "bytes": raw, "meaning": meaning}
                                for at, raw, meaning in EVIDENCE],
            "safe_global_move_addition_confirmed": False,
            "limitations": ["Byte matches include data; Thumb candidates need native control-flow verification.",
                            "Computed bases and engine count consumers need independent tracing.",
                            "No ownership or write permission follows from an FF or zero tail."]}


def disassemble(data, start, size):
    sys.path.insert(0, str(ROOT / "artifacts" / "research_lib"))
    try:
        from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
    except ImportError as exc:
        raise SystemExit("Optional Capstone research tool unavailable") from exc
    engine = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    for ins in engine.disasm(data[start:start + size], start):
        print(f"{ins.address:08X}: {ins.bytes.hex():10} {ins.mnemonic:8} {ins.op_str}")


def native_self_check(data):
    """Execute original Thumb routines in isolated emulated RAM, never a ROM file."""
    sys.path.insert(0, str(ROOT / "artifacts" / "research_lib"))
    try:
        from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB
        from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R3, UC_ARM_REG_R4, UC_ARM_REG_R6, UC_ARM_REG_SP, UC_ARM_REG_LR
    except ImportError as exc:
        raise SystemExit("Optional Unicorn research tool unavailable") from exc
    machine = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    machine.mem_map(0x08000000, len(data))
    machine.mem_write(0x08000000, data)
    machine.mem_map(0x02000000, 0x40000)
    machine.mem_map(0x03000000, 0x8000)

    def run(offset, numerator, divisor):
        machine.reg_write(UC_ARM_REG_R0, numerator)
        machine.reg_write(UC_ARM_REG_R1, divisor)
        machine.reg_write(UC_ARM_REG_R4, 0x12345678)
        machine.reg_write(UC_ARM_REG_SP, 0x0203FFF0)
        machine.reg_write(UC_ARM_REG_LR, 0x02000001)
        machine.emu_start(0x08000000 + offset + 1, 0x02000000, count=2000)
        assert machine.reg_read(UC_ARM_REG_R4) == 0x12345678
        assert machine.reg_read(UC_ARM_REG_SP) == 0x0203FFF0
        return machine.reg_read(UC_ARM_REG_R0)

    for number in range(65536):
        assert run(0x2E7BE0, number, 937) == number % 937, number
    for divisor in (1, 938, 1029, 65535):
        for number in (0, 1, 936, 937, 938, 939, 65534, 65535):
            assert run(0x2E7BE0, number, divisor) == number % divisor
    for divisor in (937, 938):
        for number in (0, 936, 937, 938, 65535):
            machine.mem_write(0x0203F03C, bytes(132))
            machine.mem_write(0x0203F03E, struct.pack("<H", number))
            assert run(0x1D4536C, divisor, 0) == number % divisor
    slicing = (15, 75, 163, 210, 314, 332, 348, 400, 403, 404, 427, 440, 533, 534, 548, 632, 764, 909, 923)
    assert data[0x1D74396:0x1D743BE] == struct.pack("<20H", *slicing, 65535)

    def sharpness(move):
        machine.reg_write(UC_ARM_REG_R3, 79)
        machine.reg_write(UC_ARM_REG_R6, move)
        machine.reg_write(UC_ARM_REG_SP, 0x0203FFF0)
        machine.emu_start(0x09D5F0EB, 0x09D5F2A2, count=2000)
        return machine.reg_read(UC_ARM_REG_R4)

    for move in slicing:
        assert sharpness(move) == 0x1800
    for move in (1, 938):
        assert sharpness(move) == 0x1000
    machine.mem_write(0x02020000, struct.pack("<21H", *slicing, 938, 65535))
    machine.mem_write(0x09D5F338, struct.pack("<I", 0x02020000))
    for move in (*slicing, 938):
        assert sharpness(move) == 0x1800
    assert sharpness(1) == 0x1000
    for flags, expected in ((0x33, 0), (0x73, 1), (0x72, 1)):
        machine.mem_write(0x02010000, bytes(8) + bytes([flags]) + bytes(3))
        machine.reg_write(UC_ARM_REG_R6, 0x02010000)
        machine.reg_write(UC_ARM_REG_R4, 0)
        machine.emu_start(0x09D5DCDF, 0x09D5DCEA, count=100)
        assert machine.reg_read(UC_ARM_REG_R4) == expected
    machine.mem_write(0x02010000 + 938 * 12, bytes((0, 70, 11, 100, 20, 0, 0, 0, 0x72, 0, 0, 9)))
    machine.mem_write(0x09D5F098, struct.pack("<I", 0x02010000))
    assert run(0x1D5F064, 938, 0) == 0
    return {"original_thumb_modulo_checks": 65568, "original_random_helper_checks": 10,
            "native_sharpness_multiplier_checks": 42, "native_critical_stage_checks": 3,
            "native_aqua_cutter_noncontact_checks": 1,
            "result": "passed", "gameplay_emulation": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", nargs="?", type=Path)
    parser.add_argument("--disassemble", nargs=2, type=lambda x: int(x, 0), metavar=("OFFSET", "SIZE"))
    parser.add_argument("--self-check-native", action="store_true")
    args = parser.parse_args()
    source = args.path or verified_rom_path()
    if source is None:
        raise SystemExit("Pass the original UE55 ROM path")
    data = source.read_bytes()
    if len(data) != 0x2000000 or hashlib.sha256(data).hexdigest() != SHA256:
        raise SystemExit("Exact original UE55 ROM fingerprint required")
    if args.self_check_native:
        audit(data)
        print(json.dumps(native_self_check(data), indent=2))
    elif args.disassemble:
        start, size = args.disassemble
        if not 0 <= start < start + size <= len(data):
            raise SystemExit("Disassembly range must lie within ROM")
        disassemble(data, start, size)
    else:
        print(json.dumps(audit(data), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
