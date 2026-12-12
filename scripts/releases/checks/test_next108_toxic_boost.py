"""Run the native power calculator for the M-D Toxic Boost cases."""

from test_native_tera_shell import fixture
from test_native_revival_blessing import call, put


def verify(image):
    cases = (
        ('poison', 137, 8, 33, False, 160),
        ('bad_poison', 137, 128, 33, False, 160),
        ('healthy', 137, 0, 33, False, 80),
        ('burn', 137, 16, 33, False, 80),
        ('special_move', 137, 8, 52, False, 80),
        ('suppressed', 137, 8, 33, True, 80),
        ('other_ability', 1, 8, 33, False, 80),
        ('flare_boost', 138, 16, 52, False, 120),
    )
    cpu = fixture(image)
    results = {}
    for name, ability, status, move, suppressed, expected in cases:
        put(cpu, 0x0203F000, ability, '<H')
        put(cpu, 0x02024084 + 0x4C, status)
        put(cpu, 0x02030002, 0x40 if suppressed else 0, '<B')
        put(cpu, 0x03007D00, 80)
        put(cpu, 0x03007D04, 0)
        actual = call(cpu, 0x09D5F09C, move, 0, 0, 1)
        assert actual == expected, (name, actual, expected)
        results[name] = actual
    return results
