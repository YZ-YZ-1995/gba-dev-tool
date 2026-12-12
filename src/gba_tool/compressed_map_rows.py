"""Reuse native BIOS row decoding to preserve maps while recovering their tails."""
import hashlib
import json
from pathlib import Path
import struct
from bisect import bisect_right

from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .resources import lz77_decompress
from .word_scan import suffix_sites

MANIFEST_SHA = '646256c6a18c15ea0fc0416b4a055cc6b904e8b2234c793a43360f263fb3136d'
MAGIC = 0x314D5A4C


def _data():
    folder = Path(__file__).parent / 'data'
    encoded = (folder / 'compressed_map_rows.json').read_bytes()
    blob = (folder / 'compressed_map_rows.bin').read_bytes()
    if hashlib.sha256(encoded).hexdigest() != MANIFEST_SHA:
        raise RomError('Compressed map manifest changed')
    manifest = json.loads(encoded)
    if manifest['source_sha256'] != VERIFIED_SHA256 or hashlib.sha256(blob).hexdigest() != manifest['blob_sha256']:
        raise RomError('Compressed map source or binary changed')
    return manifest, blob


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256:
        raise RomError('Compressed maps require the verified source')
    manifest, _ = _data()
    for start, end in ([(b['start'], b['end']) for b in manifest['blocks']]
                       + [(h['offset'], h['offset'] + 8) for h in manifest['hooks']]):
        if not rom._writable(start, end):
            rom.authorize(start, end, 'UE55 native row-compressed map owner')


def _references(data, blocks):
    spans = sorted((b['start'], b['end']) for b in blocks)
    starts = [a for a, b in spans]
    prefixes = {prefix for mirror in (0x08000000, 0x0a000000, 0x0c000000)
                for start, end in spans
                for prefix in range((mirror + start) >> 16, ((mirror + end - 1) >> 16) + 1)}
    for prefix in prefixes:
        for site in suffix_sites(data, prefix):
            value = int.from_bytes(data[site:site + 4], 'little')
            target = (value - GBA_BASE) & 0x1ffffff
            owner = bisect_right(starts, target) - 1
            if site + 4 <= len(data) and owner >= 0 and target < spans[owner][1]:
                yield site, value


def _installed_scalar_references(rom, adapter, blocks):
    """Recognize only exact relocated rows and the verified two-code boundary."""
    from types import SimpleNamespace
    from . import teaching_extra, teaching_legacy, evolution_items, armor_tail
    from .native_next103_species import grown_layout
    from .reference_data import UE55_TYPES
    from .gen9 import load_pack
    project = SimpleNamespace(rom=rom, adapter=adapter)
    result = {}
    grown = grown_layout(rom) if adapter is not None and adapter.species_count > 1320 else None
    if adapter is not None and ((adapter.species_count == 1320
                                 and adapter.species_offset('species') == teaching_legacy.SPECIES)
                                or grown is not None):
        if teaching_extra.validate(project):
            raise RomError('Compressed map scalar provenance requires validated legacy teaching')
        bases = (teaching_legacy.SPECIES,) if grown is None else (teaching_legacy.SPECIES, grown['species'])
        for base in bases:
            for ident in (331, 754):
                at = base + ident * 28
                original = rom.source[0xF186E0 + ident * 28:0xF186E0 + (ident + 1) * 28]
                expected = bytearray(original)
                expected[27] = rom.read(at + 27, 1)[0]  # The complete teaching validator locks this index.
                if rom.read(at, 28) != expected:
                    raise RomError('Compressed map copied species row scalar bytes differ')
                result.update((at + site, value) for site, value in _references(bytes(expected), blocks))
        # Flamigo's scalar type/catch/experience fields resemble an AF64xx address.
        ident = 1267
        expected = bytes.fromhex('52734a5a4b40020164af0800000000007f1432030404424100032200')
        pinned = next(row for row in load_pack()['species'] if row['national_dex'] == 973)
        actual = adapter.get_record('species', ident)
        types = [UE55_TYPES[name] for name in pinned['type_names']]
        if (actual['name'].strip() != pinned['name']
                or any(actual[key] != value for key, value in pinned['fields'].items())
                or actual['types'] != types):
            raise RomError('Compressed map added species scalar identity differs')
        for base in bases:
            at = base + ident * 28
            if rom.read(at, 28) != expected:
                raise RomError('Compressed map added species scalar bytes differ')
            result.update((at + site, value) for site, value in _references(expected, blocks))
    query = rom.read(armor_tail.QUERY, 4)
    if query != armor_tail.QUERY_BEFORE:
        at = armor_tail._bl_target(GBA_BASE + armor_tail.QUERY, query) - GBA_BASE
        prefix = evolution_items.CODE[1]
        first = at - len(prefix)
        code = armor_tail.code(GBA_BASE + at)
        if rom.read(first, len(prefix)) != prefix:
            from . import legacy_evolution_items
            # Cross-evolution extends this thunk with one verified BL and an exact wrapper.
            if not legacy_evolution_items.active(rom) or legacy_evolution_items._locations(rom)[1] != first:
                raise RomError('Compressed map legacy evolution thunk provenance differs')
            prefix = rom.read(first, len(prefix))
        if ((first, at) not in rom.allocations or (at, at + len(code)) not in rom.allocations
                or rom.read(first, len(prefix)) != prefix or rom.read(at, len(code)) != code
                or not evolution_items._installed(rom)
                or rom.read(armor_tail.RECORD, 4) != armor_tail._bl(GBA_BASE + armor_tail.RECORD, GBA_BASE + at + 40)
                or any(rom.read(site, 4) != armor_tail._bl(GBA_BASE + site, GBA_BASE + at)
                       for site, _ in armor_tail.EXTRA_QUERIES)):
            raise RomError('Compressed map evolution/Armor Tail code-boundary provenance differs')
        result.update((first + site, value) for site, value in _references(prefix + code, blocks))
    return result


class CompressedMapRowsRecovery:
    def __init__(self, rom, adapter, resources, authorize_owned):
        if rom.sha256 != VERIFIED_SHA256 or resources.rom is not rom:
            raise RomError('Compressed maps require the verified source')
        self.rom, self.adapter, self.resources = rom, adapter, resources
        self._authorize = authorize_owned
        self.manifest, self.blob = _data()
        self._plan = None

    def _payload(self, block):
        at = block['blob_offset']
        return self.blob[at:at + block['payload_bytes']]

    def prepare(self):
        if self._plan is not None:
            return self._plan
        source = self.rom.source
        spans = self.resources._source_intervals()
        owners = []
        for block in self.manifest['blocks']:
            start, end = block['start'], block['end']
            if (start % 4 or not start < block['free_start'] < end
                    or hashlib.sha256(source[start:end]).hexdigest() != block['sha256']
                    or any(a < end and start < b for a, b in spans)):
                raise RomError('Compressed map source ownership differs')
            w, h = block['width'], block['height']
            if not (0 < w <= 80 and h > 0 and w * h * 2 == end - start):
                raise RomError('Compressed map dimensions differ')
            payload = self._payload(block)
            if struct.unpack_from('<IIHH', payload) != (MAGIC, end - start, w, h):
                raise RomError('Compressed map row header differs')
            for row in range(h):
                pointer = struct.unpack_from('<I', payload, 12 + row * 4)[0] - GBA_BASE
                if not start + 12 + h * 4 <= pointer < block['free_start'] or pointer % 4:
                    raise RomError('Compressed map row pointer leaves its payload')
                decoded = lz77_decompress(payload[pointer - start:])
                if decoded != source[start + row * w * 2:start + (row + 1) * w * 2]:
                    raise RomError('Compressed map row differs from the original')
            for _, _, header, layout, width, height, data in block['owners']:
                layout_id = struct.unpack_from('<H', source, header + 18)[0]
                if (width != w or height != h or data != start
                        or struct.unpack_from('<II', source, layout) != (w, h)
                        or struct.unpack_from('<I', source, layout + 12)[0] != GBA_BASE + start
                        or struct.unpack_from('<I', source, 0xCFD124 + (layout_id - 1) * 4)[0] != GBA_BASE + layout):
                    raise RomError('Compressed map native layout differs')
                connections = struct.unpack_from('<I', source, header + 12)[0] - GBA_BASE
                if connections >= 0 and struct.unpack_from('<I', source, connections)[0] != 0:
                    raise RomError('Compressed map acquired a native connection')
            for reference in block['references']:
                site = reference['site']
                if struct.unpack_from('<I', source, site)[0] != reference['value']:
                    raise RomError('Compressed map reviewed source reference differs')
                if reference['classification'] in ('unclassified', 'live_footprint_structured_pointer'):
                    raise RomError('Compressed map contains an unreviewed source alias')
            owners.append((start, end))
        for hook in self.manifest['hooks']:
            at = hook['offset']
            if source[at:at + 8] != bytes.fromhex(hook['old_hex']):
                raise RomError('Compressed map native hook source differs')
            owners.append((at, at + 8))
        self._plan = {'owners': owners, 'bytes': self.manifest['free_bytes']}
        return self._plan

    @property
    def active(self):
        return (any(self.rom.read(h['offset'], 8) != bytes.fromhex(h['old_hex']) for h in self.manifest['hooks'])
                or any(a < b['end'] and b['free_start'] < z
                       for b in self.manifest['blocks'] for a, z in self.rom.recycled_ranges))

    def apply(self):
        plan, rom = self.prepare(), self.rom
        if self.active:
            issues = self.validate()
            if issues:
                raise RomError(issues[0]['message'])
            return plan
        for block in self.manifest['blocks']:
            start, end = block['start'], block['end']
            if (rom.read(start, end - start) != rom.source[start:end]
                    or any(a < end and start < b for a, b in rom.allocations + rom.recycled_ranges)):
                raise RomError('Compressed map was edited or allocated')
        original_refs = {(r['site'], r['value']) for b in self.manifest['blocks'] for r in b['references']}
        if set(_references(rom.source, self.manifest['blocks'])) != original_refs:
            raise RomError('Compressed map source mirror-reference closure differs')
        installed_refs = _installed_scalar_references(rom, self.adapter, self.manifest['blocks'])
        for site, value in _references(rom.data, self.manifest['blocks']):
            dead = any(a <= site and site + 4 <= b for a, b in rom.recycled_ranges) and not any(
                a < site + 4 and site < b for a, b in rom.allocations)
            if (site, value) not in original_refs and installed_refs.get(site) != value and not dead:
                raise RomError(f'Compressed map has an unreviewed live reference at {site:X}')
        with rom.transaction(f'Compress {len(self.manifest["blocks"])} native maps by row and recover their tails'):
            for start, end in plan['owners']:
                self._authorize(start, end)
            for block in self.manifest['blocks']:
                rom.write(block['start'], self._payload(block))
                rom.recycle(block['free_start'], block['end'])
            for hook in self.manifest['hooks']:
                rom.write(hook['offset'], bytes.fromhex(hook['new_hex']))
            issues = self.validate()
            if issues:
                raise RomError(issues[0]['message'])
        return plan

    def validate(self):
        if not self.active:
            return []
        try:
            self.prepare()
            rom = self.rom
            for block in self.manifest['blocks']:
                start, tail, end = block['start'], block['free_start'], block['end']
                if (rom.read(start, tail - start) != self._payload(block)
                        or not any(a <= tail and end <= b for a, b in rom.recycled_ranges)
                        or any(a < tail and start < b for a, b in rom.allocations)):
                    raise RomError('Compressed map payload or recovered-tail registration differs')
                for _, _, header, layout, width, height, _ in block['owners']:
                    if (struct.unpack('<II', rom.read(layout, 8)) != (width, height)
                            or rom.pointer(layout + 12) != start
                            or rom.read(header + 18, 2) != rom.source[header + 18:header + 20]):
                        raise RomError('Compressed map live layout differs')
            for hook in self.manifest['hooks']:
                if rom.read(hook['offset'], 8) != bytes.fromhex(hook['new_hex']):
                    raise RomError('Compressed map native hook differs')
        except (RomError, ValueError, struct.error) as error:
            return [{'severity': 'error', 'message': 'Compressed map rows: ' + str(error)}]
        return []
