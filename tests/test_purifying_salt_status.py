"""Verify all native status checks and existing ability behavior."""
import unittest
from gba_tool import purifying_salt_status as salt
from gba_tool.rom_profiles import verified_rom_path
from native_battle_harness import unicorn
import test_native_gen9_moves as native_moves
if unicorn is not None:
    from unicorn import arm_const as ac

@unittest.skipUnless(unicorn is not None and verified_rom_path() is not None, 'Unicorn and source ROM required')
class PurifyingSaltStatusTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = verified_rom_path().read_bytes()
        patched = bytearray(cls.source)
        target = 0x1F80000
        patched[target:target + len(salt.code())] = salt.code()
        patched[salt.HOOK:salt.HOOK + 8] = salt.hook(target)
        cls.modified = bytes(patched)

    def status(self, at, ability, original=False, suppressed=False):
        runner = native_moves.NativeFlowerTrickTests()
        runner.source, runner.modified = self.source, self.modified
        cpu, write = runner.cpu(original=original)
        write(0x0203F014, 0x02035000)
        write(0x0203F000, ability, '<H')
        if suppressed:
            write(0x02030002, 0x40, '<B')
        for reg in (ac.UC_ARM_REG_R0, ac.UC_ARM_REG_R1, ac.UC_ARM_REG_R2):
            cpu.reg_write(reg, 0)
        runner.execute(cpu, at)
        return cpu.reg_read(ac.UC_ARM_REG_R0)

    def test_five_statuses_and_legacy_abilities(self):
        for at in (0x1D4B920, 0x1D4BA14, 0x1D4BB24, 0x1D4BBD4, 0x1D4BC88):
            with self.subTest(at=hex(at)):
                self.assertEqual(self.status(at, 0), 0)
                self.assertEqual(self.status(at, 347), 4)
                self.assertEqual(self.status(at, 347, suppressed=True), self.status(at, 0))
                for old in (0, 7, 15, 17, 40, 41, 91, 102, 154, 197, 199, 213, 238):
                    self.assertEqual(self.status(at, old), self.status(at, old, original=True), old)

@unittest.skipUnless(unicorn is not None and verified_rom_path() is not None, 'Unicorn and source ROM required')
class PurifyingSaltDamageTests(unittest.TestCase):
    def test_native_type_dispatch_and_existing_abilities(self):
        from unittest.mock import patch
        from gba_tool import aura_guard
        from gba_tool.rocky_payload import _bl
        from native_battle_harness import run_damage_script
        source = verified_rom_path().read_bytes()
        baseline = bytearray(source)
        aura, near, extension = 0x1F80000, 0x1F80400, 0x1000000
        payload = aura_guard.code()
        baseline[aura:aura + len(payload)] = payload
        baseline[aura_guard.HOOK:aura_guard.HOOK + 8] = aura_guard.hook(aura)
        patched = bytearray(baseline)
        from gba_tool.thermal_exchange import veneer
        extra = salt.damage_entry(aura)
        patched[extension:extension + len(extra)] = extra
        patched[near:near + 12] = veneer(0x08000000 + extension)
        patched[aura:aura + 4] = _bl(0x08000000 + aura, 0x08000000 + near)
        factory = unicorn.Uc
        def damage(data, ability, move_type, attacker_ability=0):
            def cpu(*args):
                instance = factory(*args)
                def override(uc, address, _size, _context):
                    if address == 0x09D5F384:
                        uc.reg_write(ac.UC_ARM_REG_R5, move_type)
                instance.hook_add(unicorn.UC_HOOK_CODE, override)
                return instance
            with patch.object(unicorn, 'Uc', cpu):
                return 200 - run_damage_script(data, 1, ability=attacker_ability,
                                               defender_ability=ability)['hp'][1]
        for move_type in (0, 7, 10, 12):
            for ability in (0, 85, 87, 199, 218, 244, 246, 387):
                self.assertEqual(damage(patched, ability, move_type), damage(baseline, ability, move_type),
                                 (ability, move_type))
            if move_type == 7:
                self.assertLess(damage(patched, 347, move_type), damage(baseline, 0, move_type))
            else:
                self.assertEqual(damage(patched, 347, move_type), damage(baseline, 0, move_type))
            self.assertEqual(damage(patched, 347, move_type, 104), damage(baseline, 0, move_type, 104))

@unittest.skipUnless(unicorn is not None and verified_rom_path() is not None, 'Unicorn and source ROM required')
class PurifyingSaltSleepTests(unittest.TestCase):
    def test_rest_and_yawn_reuse_native_insomnia(self):
        from unittest.mock import patch
        from gba_tool.rocky_payload import _bl
        from native_battle_harness import run_damage_script
        data = bytearray(verified_rom_path().read_bytes())
        from gba_tool.thermal_exchange import veneer
        near, at = 0x1F80000, 0x1000000
        payload = salt.sleep_entry()
        data[at:at+len(payload)] = payload
        data[near:near+12] = veneer(0x08000000 + at)
        for hook in salt.SLEEP_HOOKS:
            data[hook:hook+4] = _bl(0x08000000 + hook, 0x08000000 + near)
        factory = unicorn.Uc
        def run(move, ability, defender_ability=0):
            cpus, checks = [], []
            def cpu(*args):
                instance = factory(*args); cpus.append(instance)
                def observe(uc, address, _size, _context):
                    if address == 0x0804E9C2 and move == 156:
                        uc.mem_write(0x0202420C, b'\x00')
                    if address == 0x09D551DC:
                        checks.append(uc.reg_read(ac.UC_ARM_REG_R0))
                instance.hook_add(unicorn.UC_HOOK_CODE, observe)
                return instance
            with patch.object(unicorn, 'Uc', cpu):
                result = run_damage_script(data, move, ability=ability, defender_ability=defender_ability,
                                           user_hp=100, follow_move_end=True)
            status = int.from_bytes(cpus[-1].mem_read(0x020240D0, 4), 'little')
            return result['hp'][0], status, checks
        self.assertEqual(run(156, 0)[:2], (200, 3))
        self.assertEqual(run(156, 347)[:2], run(156, 15)[:2])
        self.assertEqual(run(156, 347)[:2], (100, 0))
        self.assertEqual(run(156, 0, 347)[:2], (200, 3))
        self.assertEqual(run(281, 0, 347)[2], run(281, 0, 15)[2])
        self.assertEqual(run(281, 0, 347)[2], [0, 1])
        self.assertEqual(run(281, 0)[2], [0, 0])

@unittest.skipUnless(verified_rom_path() is not None, 'Verified ROM required')
class PurifyingSaltInstallTests(unittest.TestCase):
    def test_joint_install_validation_and_undo(self):
        import tempfile
        from gba_tool import aura_guard, capacity
        from gba_tool.project import Project
        with tempfile.TemporaryDirectory() as directory:
            project = Project.create(verified_rom_path(), directory)
            project.approve_free(0x1F80000, 0x2000000, 'TEST-ONLY space')
            capacity.apply(project, {'abilities': 46})
            project.adapter.update_record('abilities', 347, {'name': '洁净之盐'})
            project.adapter.update_record('abilities', 387, {'name': '波导防护'})
            aura_guard.install(project)
            salt.install(project)
            salt.sleep_install(project)
            before = project.rom.data
            salt.damage_install(project)
            after = project.rom.data
            self.assertEqual(salt.validate(project), [])
            self.assertEqual(salt.sleep_validate(project), [])
            self.assertEqual(salt.damage_validate(project), [])
            self.assertEqual(aura_guard.validate(project), [])
            project.rom.undo()
            self.assertEqual(project.rom.data, before)
            project.rom.redo()
            self.assertEqual(project.rom.data, after)
