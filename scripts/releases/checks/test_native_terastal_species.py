"""Run next90's Terastallization species callbacks on the existing UE56 engine."""

from struct import unpack_from

from gba_tool import native_terastal_species as species
from gba_tool.native_tera_shift import ABILITIES, CALCULATE, EXPERIENCE_CALCULATORS, MONS, SHELL, SHIFT, SPECIES
from gba_tool.rom import GBA_BASE
from test_native_revival_blessing import call, get, mon, put
from test_native_tera_shell import RAM_BATTLE, fixture
from test_native_tera_shift_level import exp, get_stats


def verify(image, addresses, compatibility=None):
    cpu = fixture(image)
    put(cpu, 0x0202406E, 0, '<H')
    for target, assigned, expected in ((25, 0, 0), (25, 25, 25), (SPECIES, 13, 0), (SPECIES, 25, 25)):
        mon(cpu, 0, target, hp=100, maximum=100)
        assert call(cpu, addresses['resolve'], 0, assigned) == expected

    for mask, (encoded, stat) in species.MASK_TYPES.items():
        mon(cpu, 0, species.masks.SPECIES, hp=100, maximum=100)
        put(cpu, MONS, species.masks.SPECIES, '<H')
        put(cpu, MONS + 0x2E, mask or 0, '<H')
        for wrong in (0, 1, 25):
            assert call(cpu, addresses['resolve'], 0, wrong) == 0
        assert call(cpu, addresses['resolve'], 0, encoded) == encoded
        for phase in (0, 1):
            put(cpu, ABILITIES, 4, '<H')
            cpu.mem_write(MONS + 0x18, bytes([6] * 8))
            for _ in range(2):
                call(cpu, addresses['apply'], 0, encoded, phase)
            assert get(cpu, ABILITIES, '<H') == species.EMBODY_ASPECT
            stages = bytearray([6] * 8)
            stages[stat] = 7
            assert cpu.mem_read(MONS + 0x18, 8) == stages

    record = mon(cpu, 0, SPECIES, hp=0, maximum=0)
    exp(cpu, record, 30)
    call(cpu, CALCULATE, record)
    put(cpu, MONS, SPECIES, '<H')
    put(cpu, MONS + 0x28, get(cpu, record + 86, '<H'), '<H')
    put(cpu, MONS + 0x2C, get(cpu, record + 88, '<H'), '<H')
    put(cpu, ABILITIES, SHELL, '<H')
    original = get_stats(cpu, record)
    for phase in (0, 1):
        put(cpu, species.WEATHER, 0x40, '<H')
        put(cpu, RAM_BATTLE + 0xD4, 0x81FFFEA5)
        call(cpu, addresses['apply'], 0, species.STELLAR, phase)
        assert get(cpu, ABILITIES, '<H') == species.TERAFORM_ZERO
        stats = get_stats(cpu, record)
        assert stats[2] > original[2]
        assert get(cpu, MONS + 0x28, '<H') == stats[1]
        assert get(cpu, MONS + 0x2C, '<H') == stats[2]
        assert [get(cpu, MONS + at, '<H') for at in range(2, 12, 2)] == stats[3:]
        assert get(cpu, species.WEATHER, '<H') == (0x40 if phase else 0)
        assert get(cpu, RAM_BATTLE + 0xD4) == (0x81FFFEA5 if phase else 0x800000A5)
        put(cpu, ABILITIES, SHIFT, '<H')

    call(cpu, addresses['apply'], 0, species.STELLAR, 1)
    if compatibility:
        put(cpu, RAM_BATTLE + 0xD4, 0)
        assert call(cpu, 0x09D5E318, 0) == 770
        put(cpu, MONS + 0x2E, 557, '<H')
        assert call(cpu, 0x09D5E318, 0) == 385
        put(cpu, MONS + 0x2E, 0, '<H')
        base_row = unpack_from('<I', image, 0x1BC)[0] + SPECIES * 28
        duplicate = record + 100
        for level, site in enumerate(EXPERIENCE_CALCULATORS, 31):
            exp(cpu, record, level)
            cpu.mem_write(duplicate, bytes(cpu.mem_read(record, 100)))
            saved_row = bytes(cpu.mem_read(base_row, len(species.STELLAR_STATS)))
            cpu.mem_write(base_row, species.STELLAR_STATS)
            call(cpu, CALCULATE, duplicate)
            cpu.mem_write(base_row, saved_row)
            call(cpu, GBA_BASE + site, record, end=GBA_BASE + site + 4)
            assert get_stats(cpu, record) == get_stats(cpu, duplicate)

    return {'ogerpon_mask_cases': 4, 'terapagos_activation_and_reentry': True,
            'terapagos_level_and_weight': bool(compatibility)}
