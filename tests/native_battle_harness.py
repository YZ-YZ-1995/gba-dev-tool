"""Execute native UE55 bytecode dispatch through its post-damage secondary step.

Only controller acknowledgements are modeled: before each native interpreter
step, completed presentation work clears gBattleControllerExecFlags. No battle
command, calculation or effect function is replaced. Graphics and move-end
cleanup are outside this fixture's scope.
"""

import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "artifacts/research_lib"))
try:
    import unicorn
    from unicorn import arm_const as ac
except ImportError:
    unicorn = None


def run_damage_script(data, move, *, ability=0, defender_ability=0, initial_stage=6,
                      protected=False, target_hp=200, missed=False, target_stages=None,
                      max_steps=2000, stop_after_secondary=True, user_hp=200,
                      user_stages=None, minimized=False, follow_move_end=False,
                      physical_damage=0, special_damage=0, user_types=(0, 0, 0), defender_types=(0, 0, 0),
                      weather=0, user_item=0, defender_item=0, user_status=0,
                      items_suppressed=False):
    cpu = unicorn.Uc(unicorn.UC_ARCH_ARM, unicorn.UC_MODE_THUMB)
    cpu.mem_map(0x08000000, 0x2000000)
    cpu.mem_write(0x08000000, bytes(data))
    cpu.mem_map(0x02000000, 0x40000)
    cpu.mem_map(0x03000000, 0x8000)

    def write(at, value, fmt="<I"):
        cpu.mem_write(at, struct.pack(fmt, value))

    def read(at, fmt="<I"):
        return struct.unpack(fmt, cpu.mem_read(at, struct.calcsize(fmt)))[0]

    for at, value in ((0x02024218, 0x02030000), (0x020244A8, 0x02031000),
                      (0x02031018, 0x02032000), (0x03005D8C, 0x02033000),
                      (0x0202449C, 0x02034000), (0x0203F014, 0x02035000),
                      (0x020244A0, 0x02036000), (0x02031008, 0x02037000)):
        write(at, value)
    write(0x0202406C, 2, "<B")
    write(0x02024077, 1, "<B")
    write(0x0202420C, 1, "<B")
    write(0x020241EA, move, "<H")
    write(0x02022FEC, 2)  # Valid link-battle rule avoids unrelated obedience checks.
    write(0x0203F000, ability, "<H")
    write(0x0203F002, defender_ability, "<H")
    for battler in (0, 1):
        base = 0x02024084 + battler * 88
        write(base, 25, "<H")
        for offset in (2, 4, 6, 8, 10):
            write(base + offset, 100, "<H")
        cpu.mem_write(base + 0x18, b"\x06" * 8)
        cpu.mem_write(base + 0x21, b"\0\0")
        write(base + 0x28, 200, "<H")
        write(base + 0x2A, 50, "<B")
        write(base + 0x2C, 200, "<H")
        write(base + 0x0C, move, "<H")
        write(base + 0x24, 20, "<B")
    cpu.mem_write(0x020240A5, bytes(user_types))
    cpu.mem_write(0x020240FD, bytes(defender_types))
    write(0x0202409F, initial_stage, "<B")
    if user_stages is not None:
        if len(user_stages) != 8 or any(type(v) is not int or not 0 <= v <= 12 for v in user_stages):
            raise ValueError("Native user-stage fixture requires eight stages in 0..12")
        cpu.mem_write(0x0202409C, bytes(user_stages))
    if target_stages is not None:
        if len(target_stages) != 8 or any(type(v) is not int or not 0 <= v <= 12 for v in target_stages):
            raise ValueError("Native target-stage fixture requires eight stages in 0..12")
        cpu.mem_write(0x020240F4, bytes(target_stages))
    write(0x02024104, target_hp, "<H")
    write(0x020240AC, user_hp, "<H")
    write(0x020243CC, weather, "<H")
    write(0x020240B2, user_item, "<H")
    write(0x0202410A, defender_item, "<H")
    write(0x020240D0, user_status)
    if items_suppressed:
        write(0x020300D4, 0x1C0, '<H')
    write(0x0202433C + 16, int(protected), "<B")
    if minimized:
        write(0x020242AC + 4 + 1, 0x01, "<B")
    if missed:
        write(0x020240A2, 0, "<B")  # Attacker accuracy stage -6.
        write(0x020240FB, 12, "<B")  # Target evasion stage +6.
    if physical_damage or special_damage:
        write(0x02024340, physical_damage)
        write(0x02024344, special_damage)
        write(0x02024348, 1, "<B")
        write(0x02024349, 1, "<B")
    for offset in range(2, 130, 2):
        write(0x0203F03C + offset, 65535, "<H")
    cpu.reg_write(ac.UC_ARM_REG_SP, 0x03007D00)
    cpu.reg_write(ac.UC_ARM_REG_R0, 0x020241EA)
    cpu.reg_write(ac.UC_ARM_REG_R4, 0x02024214)
    cpu.emu_start(0x0804E9C3, 0x0804E9DA, count=100)
    if cpu.reg_read(ac.UC_ARM_REG_PC) != 0x0804E9DA:
        raise AssertionError("Real native move-effect dispatch failed to finish")
    initial_script = read(0x02024214)
    steps, stage_events = [], []
    for index in range(max_steps):
        script = read(0x02024214)
        opcode = read(script, "<B")
        if opcode in ((0x3D, 0x3E, 0x3F) if follow_move_end else (0x49, 0x3D, 0x3E, 0x3F)):
            stop = "move_end"
            break
        before_hp = read(0x02024104, "<H")
        before_speed = read(0x0202409F, "<B")
        before_user = list(cpu.mem_read(0x0202409C, 8))
        before_target = list(cpu.mem_read(0x020240F4, 8))
        write(0x02024068, 0)  # Ack presentation work; all actual commands still run.
        cpu.reg_write(ac.UC_ARM_REG_SP, 0x03007D00)
        # Execute the real opcode-table lookup AND complete native command.
        cpu.emu_start(0x0803DE19, 0x0803DE2A, count=100000)
        if cpu.reg_read(ac.UC_ARM_REG_PC) != 0x0803DE2A:
            raise AssertionError(f"Native opcode {opcode:02X} failed to return")
        steps.append({"script": script, "opcode": opcode,
                      "hp_before": before_hp, "hp_after": read(0x02024104, "<H"),
                      "speed_before": before_speed, "speed_after": read(0x0202409F, "<B")})
        after_user = list(cpu.mem_read(0x0202409C, 8))
        after_target = list(cpu.mem_read(0x020240F4, 8))
        if before_user != after_user or before_target != after_target:
            stage_events.append({"step": index, "script": script, "opcode": opcode,
                                 "user_before": before_user, "user_after": after_user,
                                 "target_before": before_target, "target_after": after_target})
        if opcode == 0x15 and stop_after_secondary:
            stop = "secondary_processed"
            break
    else:
        raise AssertionError("Native script exceeded its bounded command/frame count")
    return {"types_user": list(cpu.mem_read(0x020240A5, 3)),
            "move": move, "initial_script": initial_script, "stop": stop, "steps": steps,
            "stage_events": stage_events,
            "hp": [read(0x020240AC, "<H"), read(0x02024104, "<H")],
            "stages_user": list(cpu.mem_read(0x0202409C, 8)),
            "stages_target": list(cpu.mem_read(0x020240F4, 8)),
            "sheer_force": bool(read(0x020300F5, "<B") & 8),
            "effect": read(0x020300DC, "<H"), "result_flags": read(0x0202427C, "<B"),
            "status2_target": read(0x02024084 + 88 + 0x50),
            "status_target": read(0x02024084 + 88 + 0x4C),
            "user_item": read(0x020240B2, "<H"),
            "controller_ack_only": True, "native_stubs": False}
