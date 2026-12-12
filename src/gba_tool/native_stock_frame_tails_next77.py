"""Recover bounded stock padding beside native overworld frames."""

import struct

from .compressed_map_rows import _references
from .native_shorter_lz_tail import MANIFEST, NativeShorterLzTailRecovery, _manifest, _sha
from .rom import GBA_BASE, RomError


DATA = MANIFEST.with_name('native_stock_frame_tails_next77.json')
DATA_SHA256 = 'f59adce89695e907836f9ff92885d7ce5246a6eab64cf9061a9c195b68d0b479'
GRAPHICS_TABLE = 0x505620
FRAME_SIZE = 0x100
GRAPHICS = {145: (0x50ADDC, 0xA0F060), 149: (0x50AE6C, 0xA0F0A8)}
WINDOWS = (
    (0xA1886C, 0xA1895C, ('frame', 145, 0), ('frame', 145, 1)),
    (0xA18A6C, 0xA18B5C, ('frame', 145, 1), ('frame', 145, 2)),
    (0xA18E70, 0xA18F5C, ('frame', 145, 3), ('frame', 145, 4)),
    (0xA1906C, 0xA1915C, ('frame', 145, 4), ('frame', 145, 5)),
    (0xA19270, 0xA1935C, ('frame', 145, 5), ('frame', 145, 6)),
    (0xA1966C, 0xA1975C, ('frame', 145, 7), ('frame', 145, 8)),
    (0xA19C70, 0xA19D5C, ('land', 36, 21), ('frame', 149, 2)),
    (0xA19E6C, 0xA19F60, ('frame', 149, 2), ('water', 35, 57)),
)
FRAME_READERS = (
    (0x742C, 0x74EC), (0x7640, 0x7A00), (0x8E694, 0x8E6DC),
    (0x2EC6C4, 0x2EC6D4), (0x2E7084, 0x2E7088),
    (0x508B70, 0x508CD0), (0x509100, 0x509150), (0x509514, 0x50951C),
)
ENCOUNTER_READERS = (
    (0xB4AC8, 0xB4BD8), (0xB4C74, 0xB4D74), (0xB4F4C, 0xB5024),
    (0xB5990, 0xB5AB0), (0x1D45470, 0x1D45564),
)


def _frame(source, ident, index):
    meta, table = GRAPHICS[ident]
    cell = GRAPHICS_TABLE + ident * 4
    row = table + index * 8
    pointer, size = struct.unpack_from('<II', source, row)
    at = pointer - GBA_BASE
    if (
        struct.unpack_from('<I', source, cell)[0] != GBA_BASE + meta
        or struct.unpack_from('<3H', source, meta + 6) != (FRAME_SIZE, 16, 32)
        or struct.unpack_from('<I', source, meta + 24)[0] != GBA_BASE + 0x509100
        or struct.unpack_from('<I', source, meta + 28)[0] != GBA_BASE + table
        or size != FRAME_SIZE or at % 4 or not 0 <= at < len(source) - FRAME_SIZE
    ):
        raise RomError('Native overworld frame descriptor differs')
    return at, at + FRAME_SIZE, ((cell, cell + 4), (meta, meta + 36), (row, row + 8))


def _encounter(source, kind, group, index):
    from .wild_encounters import HEADERS, HEADER_STRIDE

    # The ability-based type filter can read 12 slots even for water tables.
    header, info, payload, field = (
        (0xE18AAC, 0xA19C48, 0xA19C18, 4) if kind == 'land'
        else (0xE18F0C, 0xA19F7C, 0xA19F68, 8)
    )
    if (
        (header - HEADERS) % HEADER_STRIDE or source[header:header + 4] != bytes((group, index, 0, 0))
        or struct.unpack_from('<I', source, header + field)[0] != GBA_BASE + info
        or struct.unpack_from('<I', source, info + 4)[0] != GBA_BASE + payload
    ):
        raise RomError('Native encounter boundary differs')
    end = max(payload + 12 * 4, info + 8)
    return payload, end, ((header, header + HEADER_STRIDE), *ENCOUNTER_READERS)


def guard_spans(source, window):
    start, end, left, right = window
    neighbors = [_frame(source, a, b) if kind == 'frame' else _encounter(source, kind, a, b)
                 for kind, a, b in (left, right)]
    if not neighbors[0][1] <= start < end <= neighbors[1][0] or any(source[start:end]):
        raise RomError('Stock padding is outside the typed asset boundaries')
    spans = set(FRAME_READERS + ((start - 8, start), (end, end + 8)))
    for a, b, roots in neighbors:
        spans.add((a, b))
        spans.update(roots)
    if any(a < end and start < b for a, b in spans):
        raise RomError('Stock frame padding overlaps its native guards')
    return sorted(spans)


class _StockFrameTailRecovery(NativeShorterLzTailRecovery):
    manifest_format = 'native-overworld-frame-padding-1'
    recovery_label = 'Recover stock overworld frame padding'

    @classmethod
    def manifest(cls):
        document = _manifest(DATA, DATA_SHA256)
        return {
            'format': document['format'], 'source_sha256': document['source_sha256'], 'references': [],
            **document['windows'][f'{cls.start:06x}'],
        }

    def _check_original_asset(self, source, manifest):
        expected = guard_spans(source, self.window)
        if [(row['start'], row['end']) for row in manifest['dependencies']] != expected:
            raise RomError('Stock frame padding typed guard list differs')

    def _references(self, data):
        return set(_references(data, [dict(start=self.start - 8, end=self.end + 8)]))

    def _dependencies(self, rows=None):
        from .native_next103_species import grown_layout
        rom = self.rom
        layout = grown_layout(rom)
        rows = self.manifest()['dependencies'] if rows is None else rows
        if layout is None:
            super()._dependencies(rows)
            return
        # One encounter-type reader shares this otherwise unchanged fence.
        # Normalize only the verified active species pointer inside it.
        cell = 0xB5A20
        for row in rows:
            start, end = row['start'], row['end']
            if not start <= cell < cell + 4 <= end:
                super()._dependencies([row])
                continue
            payload = bytearray(rom.read(start, end - start))
            if rom.pointer(cell) != layout['species']:
                raise RomError('Stock frame fence species-table pointer differs')
            struct.pack_into('<I', payload, cell - start, GBA_BASE + 0x1110C00)
            if _sha(payload) != row['sha256']:
                raise RomError('Stock animation loader or neighboring stream changed')


NEXT77_FRAME_TAILS = tuple(
    type(f'NativeStockFrameTail{window[0]:06X}Recovery', (_StockFrameTailRecovery,),
         {'start': window[0], 'end': window[1], 'window': window})
    for window in WINDOWS
)

# Keep generated recovery classes importable by qualified name in startup snapshots.
globals().update((owner.__name__, owner) for owner in NEXT77_FRAME_TAILS)
