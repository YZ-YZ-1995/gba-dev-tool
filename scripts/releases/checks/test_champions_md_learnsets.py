"""Exercise the released ROM's move reminder and legality routine for M-D."""

from collections import defaultdict
import struct

from gba_tool import champions_md_learnsets as rules
from gba_tool.rom import GBA_BASE, RomImage
from test_native_revival_blessing import call, put
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB


PARTY_MON, OUTPUT = 0x02000100, 0x02001000


def verify(image):
    rom = RomImage(image)
    bundle, cell, _, _ = rules._old_layout(rom)
    menu_entry, legal_entry = GBA_BASE + rom.pointer(bundle + cell), GBA_BASE + rules.LEGAL_FIELD - 4
    cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    for start, size in ((GBA_BASE, len(image)), (0x02000000, 0x40000), (0x03000000, 0x8000)):
        cpu.mem_map(start, size)
    cpu.mem_write(GBA_BASE, image)

    def offered(species, known=0):
        put(cpu, PARTY_MON + 0x20, species, '<H')
        cpu.mem_write(PARTY_MON + 0x2C, struct.pack('<4H', known, 0, 0, 0))
        count = call(cpu, menu_entry, PARTY_MON, OUTPUT, 0, count=500_000)
        assert count <= rules.MENU_CAPACITY, (species, count)
        return [move for move, in struct.iter_unpack('<H', cpu.mem_read(OUTPUT, count * 2))] if count else []

    expected = defaultdict(set)
    for species, move in rules.ADDITIONS:
        expected[species].add(move)
    new = rules.md_profiles()
    for row in new:
        expected[row['native_id']].update(move for move, _ in row['pairs'])
    largest = 0
    for species, moves in expected.items():
        actual = offered(species)
        assert moves <= set(actual) and len(set(actual)) == len(actual), (species, moves, actual)
        largest = max(largest, len(actual))
        for move in moves:
            assert call(cpu, legal_entry, PARTY_MON, move, 4, count=500_000) == 4, (species, move)
        first_new_move = min(moves)
        assert offered(species, first_new_move) == [move for move in actual if move != first_new_move]
    assert 1005 not in offered(963)
    return {'status': 'pass', 'recruit_pairs': sum(len(row['pairs']) for row in new),
            'recruit_species': len(new), 'inherited_pairs': len(rules.ADDITIONS),
            'largest_lesson_menu': largest, 'known_move_filtered': True}
