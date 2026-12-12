"""Verify every independent Mega route in the actual next103 ARM/Thumb engine."""

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import struct
import sys
from types import SimpleNamespace

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from release_tools import ARTIFACTS, write_json
from build_next102_permanent_mega import MEGA_TARGETS
from gba_tool import native_next103_mega_routes as routes
from gba_tool import native_trainer_integrity
from gba_tool.project import journal_entry
from gba_tool.rom import GBA_BASE, RomImage
from gba_tool.rom_profiles import VERIFIED_SHA256
from unicorn import UC_ARCH_ARM, UC_MODE_ARM, Uc
from unicorn.arm_const import (
    UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1,
    UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_SP,
)


ARTIFACT = ARTIFACTS / 'ue56-next103-development'
NATIVE_TARGET, NATIVE_SET, NATIVE_CLEANUP = 0x09D6AC90, 0x09D380A8, 0x09D61D6C
PLAYER, BATTLE_MONS = 0x020244EC, 0x02024084
END, STACK, SPECIES_BUFFER = 0x03000800, 0x03007F00, 0x020330F0
ARGUMENTS = UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3
TEMPORARY_FORMS = {252: 6, 942: 404, 943: 405}


class Battle:
    def __init__(self, payload):
        self.cpu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        for base, size in ((GBA_BASE, 0x02000000), (0x02000000, 0x40000), (0x03000000, 0x8000)):
            self.cpu.mem_map(base, size)
        self.cpu.mem_write(GBA_BASE, payload)

    def prepare(self, species, stone, tag=0):
        record = bytearray(100)
        record[19] = 2
        struct.pack_into('<2H', record, 32, species, stone)
        struct.pack_into('<H', record, 0x2A, tag)
        struct.pack_into('<H', record, 28, sum(struct.unpack_from('<24H', record, 32)) & 0xFFFF)
        self.cpu.mem_write(PLAYER, bytes(record))
        self.cpu.mem_write(BATTLE_MONS, struct.pack('<H', species))
        self.cpu.mem_write(BATTLE_MONS + 0x2E, struct.pack('<H', stone))
        self.cpu.mem_write(0x0202406C, b'\x02')
        self.cpu.mem_write(0x0202406E, bytes(4))

    def call(self, address, *args, end=END):
        self.cpu.reg_write(UC_ARM_REG_SP, STACK)
        self.cpu.reg_write(UC_ARM_REG_LR, END | 1)
        for register, value in zip(ARGUMENTS, (*args, 0, 0, 0, 0)):
            self.cpu.reg_write(register, value)
        self.cpu.emu_start(address | 1, end, count=200000)
        assert self.cpu.reg_read(UC_ARM_REG_PC) == end, hex(address)
        return self.cpu.reg_read(UC_ARM_REG_R0)

    def cleanup_species(self, species):
        self.prepare(species, 0)
        self.call(NATIVE_CLEANUP, 0)
        return struct.unpack('<H', self.cpu.mem_read(PLAYER + 32, 2))[0]


def _targets(battle, records):
    tested = []
    for species, base, stone, *_ in records:
        battle.prepare(base, stone)
        active = battle.call(NATIVE_TARGET, 0, routes.MEGA)
        preview = battle.call(NATIVE_TARGET, 4, routes.MEGA)
        assert (active, preview) == (species, species), (base, stone, active, preview)
        battle.prepare(base, 0)
        assert battle.call(NATIVE_TARGET, 0, routes.MEGA) == 0, (base, 'no stone')
        battle.prepare(species, stone)
        assert battle.call(NATIVE_TARGET, 0, routes.MEGA) == 0, (species, 'already Mega')
        tested.append({'source': base, 'stone': stone, 'active': active, 'party_preview': preview})
    return tested


def _weights(battle, records):
    native = struct.unpack_from('<I', routes.OLD_WEIGHT, 4)[0] & ~1
    expected_weights = {row[0]: row[6] for row in records}
    for species in (0, 1, 1319, *expected_weights, 1367, 0xFFFF):
        for battler in (0, 3, 4):
            place = BATTLE_MONS + 88 * (battler if battler < 4 else 0)
            battle.cpu.mem_write(place, struct.pack('<H', species))
            battle.cpu.reg_write(UC_ARM_REG_R4, 777)
            battle.cpu.reg_write(UC_ARM_REG_R5, battler)
            battle.call(GBA_BASE + routes.WEIGHT_GATE, 1, 2, 3, end=native)
            expected = expected_weights.get(species, 777) if battler < 4 else 777
            assert battle.cpu.reg_read(UC_ARM_REG_R4) == expected, (species, battler, expected)
            assert tuple(battle.cpu.reg_read(reg) for reg in ARGUMENTS[:3]) == (1, 2, 3)
    return expected_weights


def _tatsugiri_tags(battle, records):
    mega, base, stone, *_ = next(row for row in records if row[1] == 1272)
    tags = (0, 0x71C1, 0x71C2)
    for tag in tags:
        battle.prepare(base, stone, tag)
        for species in (mega, base):
            battle.cpu.mem_write(SPECIES_BUFFER, struct.pack('<H', species))
            battle.call(NATIVE_SET, PLAYER, 0x0B, SPECIES_BUFFER)
            assert battle.cpu.mem_read(PLAYER + 32, 2) == struct.pack('<H', species)
            assert battle.cpu.mem_read(PLAYER + 0x2A, 2) == struct.pack('<H', tag)
    return tags


def _reversions(battle, expected):
    restored = {}
    for species, target in expected.items():
        actual = battle.cleanup_species(species)
        assert actual == target, (species, actual, target)
        restored[species] = actual
    return restored


def _regular_results(payload, allocations):
    rom = RomImage(payload)
    rom.allocations = allocations
    state = routes.route_state(rom)
    assert state is not None and len(state['records']) == routes.FORM_COUNT
    battle = Battle(payload)
    expected = {row[0]: row[1] for row in state['records']}
    return {'mega_targets': _targets(battle, state['records']),
            'weights': _weights(battle, state['records']),
            'standard_reversions': _reversions(battle, expected | TEMPORARY_FORMS),
            'tatsugiri_tags_preserved': _tatsugiri_tags(battle, state['records'])}


def _trainer_checks(manifest, images):
    source = manifest.with_name('base.gba').read_bytes()
    assert sha256(source).hexdigest() == VERIFIED_SHA256
    checks = {}
    for name, payload in images.items():
        rom = SimpleNamespace(source=source, data=payload, sha256=VERIFIED_SHA256)
        stored, = struct.unpack_from('<I', payload, native_trainer_integrity.EXPECTED)
        assert stored == native_trainer_integrity.checksum(rom), name
        checks[name] = {'rom_sha256': sha256(payload).hexdigest(), 'checksum': stored}
    return checks


def verify(image, manifest, *, permanent=None, modifier=None):
    payload = image.read_bytes()
    digest = sha256(payload).hexdigest()
    metadata = json.loads(manifest.read_bytes())
    assert metadata['working_sha256'] == digest
    head = journal_entry(metadata, metadata['history'][-1])
    allocations = [tuple(span) for span in head['allocations_after']]
    standard = _regular_results(payload, allocations)
    report = {'status': 'pass', 'rom_sha256': digest, **standard}
    if permanent is not None:
        permanent_data = permanent.read_bytes()
        added = {row['active'] for row in standard['mega_targets']}
        targets = {species: species for species in sorted(MEGA_TARGETS | added)}
        report['permanent'] = {
            'rom_sha256': sha256(permanent_data).hexdigest(),
            'preserved': _reversions(Battle(permanent_data), targets | TEMPORARY_FORMS),
        }
    if modifier is not None:
        modifier_data = modifier.read_bytes()
        assert _regular_results(modifier_data, allocations) == standard
        report['modifier'] = {'rom_sha256': sha256(modifier_data).hexdigest(),
                              'targets_weights_reversions_and_tags_match_standard': True}
        images = {'standard': payload, 'modifier': modifier_data}
        if permanent is not None:
            images['permanent'] = permanent_data
        report['trainer_integrity'] = _trainer_checks(manifest, images)
    return report


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('rom', type=Path)
    parser.add_argument('--manifest', type=Path, default=ARTIFACT / 'project/project.json')
    parser.add_argument('--permanent', type=Path)
    parser.add_argument('--modifier', type=Path)
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    report = verify(args.rom, args.manifest, permanent=args.permanent, modifier=args.modifier)
    if args.report:
        write_json(args.report, report)
    print(f"{len(report['mega_targets'])} native Mega targets verified in {report['rom_sha256']}")
