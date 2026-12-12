from types import SimpleNamespace

import pytest

from gba_tool import icon_space_compaction as compact
from gba_tool.rom import GBA_BASE, RomError, RomImage


def _fixture(monkeypatch):
    data = bytearray(b'\xff' * 0x3000)
    data[0x1000:0x1010] = b'live-payload-001'
    data[0x1020:0x1023] = b'\0\0\xff'
    data[0x500:0x504] = (GBA_BASE + 0x1000).to_bytes(4, 'little')
    rom = RomImage(data)
    rom.authorize(0x500, 0x508, 'test pointers')
    rom.recycled_ranges = [(0x1000, 0x2000)]
    rom.allocations = [(0x1000, 0x1010), (0x1020, 0x1023)]
    monkeypatch.setattr(compact, 'VERIFIED_SHA256', rom.sha256)
    monkeypatch.setattr(compact, 'HOLE', (0x1000, 0x1200))
    monkeypatch.setattr(compact, 'EMPTY', (0x1020,))
    monkeypatch.setattr(compact, 'OWNERS', ((0x1000, b'live-payload-001'.hex(), (0x500,)),))
    return SimpleNamespace(rom=rom)


def test_compaction_preserves_live_data_and_undo(monkeypatch):
    project = _fixture(monkeypatch)
    rom = project.rom
    before, allocations = rom.data, rom.allocations.copy()
    compact.apply(project)
    assert rom.read(0x1000, 512) == b'\xff' * 512
    assert rom.read(rom.pointer(0x500), 16) == b'live-payload-001'
    rom.undo()
    assert rom.data == before
    assert rom.allocations == allocations


def test_compaction_refuses_unreviewed_mirror_reference(monkeypatch):
    project = _fixture(monkeypatch)
    project.rom.write(0x504, (0x0A001021).to_bytes(4, 'little'))
    before = project.rom.data
    with pytest.raises(RomError, match='Unreviewed pointer'):
        compact.apply(project)
    assert project.rom.data == before


def test_reference_scan_keeps_unaligned_matches_in_all_rom_mirrors():
    data = bytearray(100)
    values = []
    for high in range(8, 14):
        for low in (0x080041, 0x070043):
            value = (high << 24) + low
            site = 1 + 7 * len(values)
            data[site:site + 4] = value.to_bytes(4, 'little')
            values.append((site, value))
    spans = [(base + low, base + low + 1) for base in (0, 0x1000000) for low in (0x070043, 0x080041)]
    assert list(compact._references(data, spans)) == values
    all_pointers = [(site, int.from_bytes(data[site:site + 4], 'little'))
                    for high in range(8, 14) for site in range(len(data) - 3) if data[site + 3] == high]
    assert list(compact._references(data, [(0, 0x2000000)])) == all_pointers
