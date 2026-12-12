"""Give Leader's Crest a native held-item evolution route for this single-player ROM.

The existing level-55 fallback remains available. Holding the crest and leveling
also evolves Bisharp, using the original day/night held-item methods together.
The original three crest-bearing opponent defeat counter is not implemented.
"""
import hashlib
import struct

from .adapters import encode_text
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256

ITEM, CARRIER, SPECIES, TARGET = 813, 677, 678, 1277
DESCRIPTION = '劈斩司令携带后升级，可进化。'
NATIVE_START, NATIVE_END = 0x1F0552C, 0x1F05B50
NATIVE_SHA256 = '8c5f878b4eee1faf8c1a37829eb28932f2cbcec67667b6b8816d6dbb2726e1ad'
DISPATCH = 0x1F081C4


def rows():
    return [dict(method=method, qualifier=0, parameter=parameter, target=TARGET, auxiliary=0)
            for method, parameter in ((4, 55), (20, ITEM), (21, ITEM))]


def _native(rom):
    if (rom.sha256 != VERIFIED_SHA256
            or hashlib.sha256(rom.source[NATIVE_START:NATIVE_END]).hexdigest() != NATIVE_SHA256
            or rom.read(NATIVE_START, NATIVE_END - NATIVE_START) != rom.source[NATIVE_START:NATIVE_END]
            or rom.read(0x6D098, 8) != bytes.fromhex('004b18472d55f009')
            or rom.read(0x1F0545C, 0x3C) != rom.source[0x1F0545C:0x1F05498]
            or rom.read(DISPATCH + 20 * 4, 8) != struct.pack('<2I', GBA_BASE + 0x1F05764, GBA_BASE + 0x1F05748)):
        raise RomError("Leader's Crest requires the verified native held-item evolution readers")


def _identity(project):
    adapter = project.adapter
    if getattr(adapter, 'id', None) != 'ultimate-emerald-55':
        raise RomError("Leader's Crest requires the native UE55 adapter")
    for ident, name in ((CARRIER, '驹刀小兵'), (SPECIES, '劈斩司令'), (TARGET, '仆刀将军')):
        if adapter.get_record('species', ident)['name'].strip() != name:
            raise RomError("Leader's Crest species identity differs")
    item = adapter.get_record('items', ITEM)
    if item['name'].strip() != '头领凭证' or (item['hold_effect'], item['hold_param']) != (0, 0):
        raise RomError("Leader's Crest item identity differs")


def validate(project):
    adapter = project.adapter
    if getattr(adapter, 'species_count', 0) <= SPECIES:
        return []
    try:
        current = adapter.get_record('evolutions', SPECIES)['evolutions']
        marked = any(row['method'] in (20, 21) and row['parameter'] == ITEM for row in current)
        manager = getattr(project, 'item_addition', None)
        if manager is None or 800 + manager.new_id_count <= ITEM:
            if marked:
                raise RomError("Leader's Crest evolution uses missing item slot 813")
            return []
        item = adapter.get_record('items', ITEM)
        from . import native_bisharp_evolution as bisharp
        if current[0] == bisharp.ROW or item['description'] == bisharp.DESCRIPTION:
            bisharp.owner(project)
            return []
        if not marked and item['description'] != DESCRIPTION:
            return []
        _native(project.rom)
        _identity(project)
        if current[:3] != rows() or any(any(row.values()) for row in current[3:]):
            raise RomError("Leader's Crest native evolution rows differ")
        if item['description'] != DESCRIPTION:
            raise RomError("Leader's Crest description differs")
        if adapter.get_record('species', CARRIER)['items'] != [0, ITEM]:
            raise RomError("Leader's Crest rare wild carrier differs")
        wild = getattr(project, 'wild_encounters', None)
        if wild is None or not any(CARRIER in wild._species(row) for row in wild._tables.values()):
            raise RomError("Leader's Crest carrier has no current native land encounter")
        return []
    except (RomError, ValueError, KeyError, struct.error) as error:
        return [{'severity': 'error', 'message': "Leader's Crest: " + str(error)}]


def install(project):
    _native(project.rom)
    _identity(project)
    adapter = project.adapter
    current = adapter.get_record('evolutions', SPECIES)['evolutions']
    if current[:1] != rows()[:1] or any(any(row.values()) for row in current[1:]):
        raise RomError("Leader's Crest requires the unchanged level-55 Bisharp fallback")
    if adapter.get_record('species', CARRIER)['items'] != [0, 0]:
        raise RomError("Leader's Crest rare carrier slot is already occupied")
    wild = getattr(project, 'wild_encounters', None)
    if wild is None or not any(CARRIER in wild._species(row) for row in wild._tables.values()):
        raise RomError("Leader's Crest carrier has no current native land encounter")
    with project.rom.transaction('Add native held Leader Crest evolution and rare wild acquisition'):
        adapter.update_record('evolutions', SPECIES, {'evolutions': rows()})
        adapter.update_record('species', CARRIER, {'items': [0, ITEM]})
        # This item owns a new string; do not edit the shared inert template.
        description = encode_text(DESCRIPTION)
        text = project.rom.allocate(len(description), alignment=4)
        project.rom.write(text, description)
        project.rom.write_pointer(project.item_addition.offset + ITEM * 44 + 20, text)
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'item': ITEM, 'carrier': CARRIER, 'species': SPECIES, 'target': TARGET,
            'preserved_level_fallback': 55, 'native_methods': [20, 21], 'runtime_bytes': 0,
            'description_bytes': len(description),
            'adaptation': 'Hold Leader Crest and level up instead of the three-defeat counter; level 55 remains valid.'}
