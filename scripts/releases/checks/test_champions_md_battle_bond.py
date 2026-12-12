"""Run the released Battle Bond command and stat script on the native CPU."""

from gba_tool import champions_md_battle_bond as bond
from gba_tool.rom import GBA_BASE
from native_battle_harness import run_damage_script
from test_native_revival_blessing import NativeRevivalBlessingTests, get, mon, put
from test_official_moves import seed_native_ledger
from unicorn import arm_const as arm


def verify(image):
    result = bond.verify(image)
    fixture = NativeRevivalBlessingTests()
    fixture.payload = image

    def battle(actor=0, *, target=None, target_hp=0, actor_hp=101, bench=True, species=bond.SPECIES,
               ability=bond.ABILITY, transformed=False, stages=b'\x06' * 8):
        cpu = fixture.cpu(actor=actor, flags=9)
        target = actor ^ 1 if target is None else target
        put(cpu, bond.ACTOR + 1, target, '<B')
        user = bond.MONS + actor * 88
        put(cpu, user, species, '<H')
        put(cpu, user + 0x28, actor_hp, '<H')
        put(cpu, bond.MONS + target * 88 + 0x28, target_hp, '<H')
        put(cpu, 0x0203F000 + actor * 2, ability, '<H')
        put(cpu, user + 0x52, 0x20 if transformed else 0, '<B')
        cpu.mem_write(user + 0x18, stages)
        mon(cpu, 0, enemy=not actor)
        if bench:
            mon(cpu, 1, hp=101, enemy=not actor)
        return cpu

    def knock_out(cpu, actor=0):
        cursor = GBA_BASE + bond.KO_SCRIPT
        put(cpu, bond.SCRIPT_CURSOR, cursor)
        for _ in range(400):
            if get(cpu, bond.SCRIPT_CURSOR) == cursor + 3:
                return bytes(cpu.mem_read(bond.MONS + actor * 88 + 0x18, 8))
            put(cpu, 0x02024068, 0)
            cpu.reg_write(arm.UC_ARM_REG_SP, 0x03007D00)
            cpu.emu_start(0x0803DE19, 0x0803DE2A, count=100_000)
            assert cpu.reg_read(arm.UC_ARM_REG_PC) == 0x0803DE2A
        raise AssertionError('Battle Bond did not return to the native faint script')

    original = b'\x06' * 8
    boosted = bytes((6, 7, 6, 7, 7, 6, 6, 6))
    for actor in (0, 1):
        cpu = battle(actor)
        user = bond.MONS + actor * 88
        assert knock_out(cpu, actor) == boosted
        assert get(cpu, user, '<H') == bond.SPECIES
        mask = get(cpu, bond.GIMMICKS) + bond.PARTY_FLAGS
        assert get(cpu, mask, '<H') == (1 << (8 * actor))
        # Active stat stages reset on a switch. The original party flag persists.
        cpu.mem_write(user + 0x18, original)
        assert knock_out(cpu, actor) == original
        put(cpu, bond.PARTY_INDEXES + 2 * actor, 2, '<H')
        assert knock_out(cpu, actor) == boosted
        assert get(cpu, mask, '<H') == (5 << (8 * actor))

    for rejected in ({'target': 2}, {'target_hp': 1}, {'actor_hp': 0}, {'bench': False},
                     {'species': 963}, {'ability': 0}, {'transformed': True}):
        assert knock_out(battle(**rejected)) == original, rejected

    at_cap = bytes((6, 12, 6, 6, 6, 6, 6, 6))
    assert knock_out(battle(stages=at_cap)) == bytes((6, 12, 6, 7, 7, 6, 6, 6))

    def seed_parties(cpu):
        put(cpu, bond.MONS, bond.SPECIES, '<H')
        put(cpu, 0x02031004, 0x02037800)
        put(cpu, 0x0203100C, 0x02038000)
        mon(cpu, 0, enemy=True)
        mon(cpu, 1, hp=101, enemy=True)

    for target_hp, expected in ((5, boosted), (200, original)):
        with seed_native_ledger(seed_parties):
            run = run_damage_script(image, 33, ability=bond.ABILITY, target_hp=target_hp,
                                    stop_after_secondary=False, follow_move_end=True, max_steps=700)
        assert (run['hp'][1] == 0) == (target_hp == 5)
        assert bytes(run['stages_user']) == expected

    return {**result, 'native_cases': 'real hit and KO, both sides, once per party slot, capped stats, no form change, rejected nonqualifying knockouts'}
