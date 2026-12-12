"""Native givemon/additem, then actual grass encounters in an isolated mGBA state."""

import sys

from research_ue56_warp import ROOT


def native_fields(payload, raw, include_moves=False):
    """Read the copied mon through this ROM's actual GetMonData, without touching mGBA RAM."""
    sys.path.insert(0, str(ROOT / "artifacts/research_lib"))
    from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB
    from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC
    cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    cpu.mem_map(0x08000000, len(payload))
    cpu.mem_write(0x08000000, payload)
    cpu.mem_map(0x02000000, 0x40000)
    cpu.mem_map(0x03000000, 0x8000)
    cpu.mem_write(0x020244EC, raw)
    result = {}
    fields = [("species", 11), ("level", 0x38), ("hp", 0x39), ("max_hp", 0x3A)]
    if include_moves:
        fields += [(f"move{i + 1}", 13 + i) for i in range(4)]
        fields += [(f"pp{i + 1}", 17 + i) for i in range(4)]
    for name, field in fields:
        for reg, value in ((UC_ARM_REG_R0, 0x020244EC), (UC_ARM_REG_R1, field), (UC_ARM_REG_R2, 0),
                           (UC_ARM_REG_SP, 0x03007D00), (UC_ARM_REG_LR, 0x03007E01)):
            cpu.reg_write(reg, value)
        cpu.emu_start(0x0806A519, 0x03007E00, count=100000)
        if cpu.reg_read(UC_ARM_REG_PC) != 0x03007E00:
            raise RuntimeError("Native GetMonData probe did not return")
        result[name] = cpu.reg_read(UC_ARM_REG_R0)
    if include_moves:
        result["moves"] = [result.pop(f"move{i + 1}") for i in range(4)]
        result["pp"] = [result.pop(f"pp{i + 1}") for i in range(4)]
    return result
