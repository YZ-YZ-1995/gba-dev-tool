"""Extend the existing evolution-stone route for two Gen 9 cross evolutions."""

import hashlib
import struct
from pathlib import Path

from . import evolution_items as native, gen9
from .rocky_payload import _bl, _bl_target
from .rom import RomError
from .rom_profiles import VERIFIED_SHA256

ITEMS = {841: '蜜汁苹果', 859: '复合金属'}
SPECIES = {1141: '啃果虫', 1305: '裹蜜虫', 1186: '铝钢龙', 1312: '铝钢桥龙'}
PATCH_OFFSETS = (18, 16)
# Return the comparison flags for the old 842 check or the two added IDs.
WRAPPER = struct.pack('<10H3I', 0x4B04, 0x4299, 0xD004, 0x4B04, 0x4299,
                      0xD001, 0x4B03, 0x4299, 0x4770, 0x46C0, 841, 859, 842)


def _locations(rom):
    from .mochi import old_hook
    return [(old_hook(rom, at) or struct.unpack('<I', rom.read(at + 4, 4))[0]) - 0x08000001
            for at, _, _ in native.HOOKS]


def active(rom):
    """Require exact original thunks, apart from the two verified wrapper calls."""
    for at, original, offset in zip(_locations(rom), native.CODE, PATCH_OFFSETS):
        if (at, at + len(original)) not in rom.allocations:
            return False
        current = rom.read(at, len(original))
        if current[:offset] != original[:offset] or current[offset + 4:] != original[offset + 4:]:
            return False
        try:
            wrapper = _bl_target(at + offset, current[offset:offset + 4])
            from .kubfu_scrolls import wrapper_active
            if ((wrapper, wrapper + len(WRAPPER)) not in rom.allocations
                    or (rom.read(wrapper, len(WRAPPER)) != WRAPPER and not wrapper_active(rom, wrapper))):
                return False
        except (RomError, struct.error, ValueError):
            return False
    return True


def _allocate_near(rom, at):
    for start, end, _ in rom.free_ranges + [(a, b, 255) for a, b in rom.recycled_ranges]:
        cursor = (max(start, at + 4 - (1 << 22)) + 3) & ~3
        limit = min(end, at + 4 + (1 << 22))
        for a, b in sorted(rom.allocations) + [(limit, limit)]:
            if b <= cursor:
                continue
            if cursor + len(WRAPPER) <= min(a, limit):
                return rom.allocate(len(WRAPPER), 4, at=cursor)
            cursor = (max(cursor, b) + 3) & ~3
    raise RomError('No verified space in range of evolution item dispatch')


def validate(project):
    if not active(project.rom):
        return [{'severity': 'error', 'message': 'Legacy evolution item dispatch differs'}]
    try:
        for item in ITEMS:
            if not native.is_evolution_item(project.rom, project.adapter, item):
                raise RomError('Cross-evolution item callback differs')
        for species, name in SPECIES.items():
            if project.adapter.get_record('species', species)['name'].strip() != name:
                raise RomError('Cross-evolution species identity differs')
        for species, item, target in ((1141, 841, 1305), (1186, 859, 1312)):
            row = {'method': 7, 'qualifier': 0, 'parameter': item, 'target': target, 'auxiliary': 0}
            rows = project.adapter.get_record('evolutions', species)['evolutions']
            if rows.count(row) != 1:
                raise RomError('Cross-evolution row differs')
        return []
    except (RomError, KeyError, IndexError, ValueError) as exc:
        return [{'severity': 'error', 'message': 'Cross-evolution items: ' + str(exc)}]


def install(project, expected_sha256):
    rom, adapter = project.rom, project.adapter
    if rom.sha256 != VERIFIED_SHA256 or hashlib.sha256(rom.data).hexdigest() != expected_sha256:
        raise RomError('Cross-evolution source fingerprint differs')
    if not native._installed(rom) or active(rom):
        raise RomError('The original three-item evolution extension must be installed exactly once')
    header = (Path(__file__).resolve().parents[2] /
              'references/ue56-upstream/src/data/pokemon/species_info/gen_8_families.h').read_bytes()
    pack = gen9.load_pack()
    expected_header = pack['provenance']['supplemental_reference_files']['src/data/pokemon/species_info/gen_8_families.h']
    if (hashlib.sha256(header).hexdigest() != expected_header
            or b'{EVO_ITEM, ITEM_SYRUPY_APPLE, SPECIES_DIPPLIN}' not in header
            or b'{EVO_ITEM, ITEM_METAL_ALLOY, SPECIES_ARCHALUDON}' not in header):
        raise RomError('Pinned cross-evolution source differs')
    for key, ident in (('dipplin', 1305), ('archaludon', 1312)):
        expected = next(row['fields'] for row in pack['species'] if row['key'] == key)
        actual = adapter.get_record('species', ident)
        if any(actual[field] != value for field, value in expected.items()):
            raise RomError('Cross-evolution target stats differ: ' + key)
    if any(struct.unpack_from('<H', rom.source, 0xF50370 + 2 * (ident - 1))[0] != dex
           for ident, dex in ((1141, 840), (1186, 884))):
        raise RomError('Original cross-evolution species dex identity differs')
    for ident, name in SPECIES.items():
        if adapter.get_record('species', ident)['name'].strip() != name:
            raise RomError('Cross-evolution species identity differs')
    for ident, name in ITEMS.items():
        row = adapter.get_record('items', ident)
        if (row['name'].strip() != name or row['hold_effect'] != 0 or row['hold_param'] != 0
                or row['item_type'] != rom.source[0xFC2C7C + 181 * 44 + 27]):
            raise RomError('Cross-evolution item differs from its inert placeholder')
    existing = {}
    for species, expected in ((1141, ((89, 1142), (88, 1143))), (1186, ())):
        rows = adapter.get_record('evolutions', species)['evolutions']
        nonempty = [r for r in rows if any(r.values())]
        if nonempty != [{'method': 7, 'qualifier': 0, 'parameter': item, 'target': target, 'auxiliary': 0}
                        for item, target in expected]:
            raise RomError('Existing old-species evolution rows differ')
        existing[species] = nonempty
    with rom.transaction('Reuse existing stone route for two cross evolutions'):
        for at, offset in zip(_locations(rom), PATCH_OFFSETS):
            wrapper = _allocate_near(rom, at + offset)
            rom.write(wrapper, WRAPPER)
            rom.write(at + offset, _bl(at + offset, wrapper))
        for item in ITEMS:
            at = project.item_addition.offset + item * 44
            rom.write(at + 27, b'\x01')
            rom.write(at + 28, struct.pack('<I', native.STONE_CALLBACK))
            adapter.update_record('items', item, {'description': native.DESCRIPTION})
        for species, item, target in ((1141, 841, 1305), (1186, 859, 1312)):
            row = {'method': 7, 'qualifier': 0, 'parameter': item, 'target': target, 'auxiliary': 0}
            adapter.update_record('evolutions', species, {'evolutions': existing[species] + [row]})
        errors = [issue for issue in project.validate() if issue['severity'] == 'error']
        if errors:
            raise RomError('Cross-evolution validation failed: ' + errors[0]['message'])
    return {'items': ITEMS, 'species': SPECIES}


def enable_wild_acquisition(project):
    """Make the two new items obtainable through existing wild-item slots."""
    if not active(project.rom):
        raise RomError('Cross-evolution items must be installed before wild acquisition')
    carriers = ((1141, 841), (1186, 859))
    for species, _ in carriers:
        if project.adapter.get_record('species', species)['items'] != [0, 0]:
            raise RomError('Wild-item slot is already occupied')
        if not any(species in project.wild_encounters._species(row)
                   for row in project.wild_encounters._tables.values()):
            raise RomError('Wild carrier is absent from the current land encounter tables')
    with project.rom.transaction('Add cross-evolution items to wild carriers'):
        for species, item in carriers:
            project.adapter.update_record('species', species, {'items': [0, item]})
            if project.adapter.get_record('species', species)['items'] != [0, item]:
                raise RomError('Wild-item carrier readback differs')
    return dict(carriers)
