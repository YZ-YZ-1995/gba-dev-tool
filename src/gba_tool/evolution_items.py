"""Use the native evolution-stone path for three verified new items."""

import hashlib
import struct

from . import gen9, gen9_evolutions
from .adapters import decode_text
from .rom import RomError
from .rom_profiles import VERIFIED_SHA256


HOOKS = ((0x6BE70, bytes.fromhex('2004000ca5283bd8'), False),
         (0x1B7CF8, bytes.fromhex('000ca52800d99fe0'), True))
ITEM_SYMBOLS = ('ITEM_AUSPICIOUS_ARMOR', 'ITEM_MALICIOUS_ARMOR', 'ITEM_UNREMARKABLE_TEACUP')
SPECIES_SYMBOLS = ('SPECIES_CHARCADET', 'SPECIES_ARMAROUGE', 'SPECIES_CERULEDGE',
                   'SPECIES_POLTCHAGEIST_COUNTERFEIT', 'SPECIES_SINISTCHA_UNREMARKABLE')
DESCRIPTION = '能进化特定宝可梦。'
STONE_EFFECT = 0x31E4F6
STONE_CALLBACK = 0x080FE379
ITEMS = dict(zip(ITEM_SYMBOLS, (812, 814, 842)))
SPECIES = dict(zip(SPECIES_SYMBOLS, (1229, 1230, 1231, 1306, 1307)))
ITEM_NAMES = {812: '庆祝之铠', 814: '咒术之铠', 842: '凡作茶碗'}
SPECIES_NAMES = {1229: '炭小侍', 1230: '红莲铠骑', 1231: '苍炎刃鬼',
                 1306: '斯魔茶', 1307: '来悲粗茶'}
CODE = (bytes.fromhex('81b00eb407990b4b99420dd00a4b99420ad00a4b994207d02004000ca52801d9074b03e0074b01e00748084b03930ebc00bdc0462c0300002e0300004a030000f1be060879be0608f6e43108f7be0608'),
        bytes.fromhex('81b00eb40a4b99420dd00a4b99420ad0094b994207d01004000ca52801d9074b03e0074b01e0074c074b03930ebc00bd2c0300002e0300004a030000417e1b08017d1b08f6e43108217d1b08'))


def authorize(rom):
    for at, original, _ in HOOKS:
        if rom.source[at:at + len(original)] != original:
            raise RomError('Native item-use hook source differs')
        rom.authorize(at, at + len(original), 'Verified evolution item hook')


def _installed(rom):
    original = True
    for (at, _, _), code in zip(HOOKS, CODE):
        hook = rom.read(at, 8)
        if hook[:4] != bytes.fromhex('00480047'):
            return False
        from .mochi import old_hook
        prior = old_hook(rom, at)
        target = (prior if prior is not None else struct.unpack_from('<I', hook, 4)[0]) - 0x08000001
        if (target, target + len(code)) not in rom.allocations:
            return False
        if rom.read(target, len(code)) != code:
            original = False
    if original:
        return True
    from .legacy_evolution_items import active
    return active(rom)


def is_evolution_item(rom, adapter, index):
    from .legacy_evolution_items import ITEMS, active
    from .kubfu_scrolls import ITEMS as SCROLLS, active as scrolls_active
    from .native_artisan_tea import ITEM as TEACUP, ITEM_NAME, owns_dispatch
    if index == TEACUP:
        names = {TEACUP: ITEM_NAME} if owns_dispatch(rom) else {}
    elif index in SCROLLS:
        names = SCROLLS if scrolls_active(rom) else {}
    elif index in ITEMS:
        names = ITEMS if active(rom) else {}
    else:
        names = ITEM_NAMES
    if index not in names or not _installed(rom):
        return False
    at = adapter.catalogs._item_offset() + index * 44
    row = rom.read(at, 44)
    return (decode_text(row[:14]).strip() == names[index]
            and struct.unpack_from('<H', row, 14)[0] == index
            and row[18:20] == b'\0\0' and row[26:28] == b'\x01\x01'
            and struct.unpack_from('<I', row, 28)[0] == STONE_CALLBACK)


def validate(project):
    rom = project.rom
    if all(rom.read(at, len(original)) == original for at, original, _ in HOOKS):
        if project.adapter.species_count > 1306:
            for ident in (1229, 1306):
                if project.adapter.get_record('species', ident)['name'].strip() == SPECIES_NAMES[ident]:
                    rows = project.adapter.get_record('evolutions', ident)['evolutions']
                    if any(row['method'] == 7 and row['parameter'] in ITEM_NAMES for row in rows):
                        return [{'severity': 'error', 'message': 'Evolution item rows require their native hooks'}]
        return []
    try:
        if not _installed(rom):
            raise RomError('Evolution item hooks or code allocations differ')
        for start, end in ((0x6BD04, 0x6BE70), (0x6BE78, 0x6C2E8), (0x6C2EC, 0x6C9AA),
                           (0x1B7CEC, 0x1B7CF8), (0x1B7D00, 0x1B7E4A), (0xFE378, 0xFE394)):
            current = bytearray(rom.read(start, end - start))
            from .mochi import CAP, active as mochi_active
            if mochi_active(rom):
                for at, old, new in CAP:
                    if start <= at < end and current[at - start] == new:
                        current[at - start] = old
            from .fresh_mochi import HOOK as FRESH_HOOK, ORIGINAL as FRESH_ORIGINAL, active as fresh_active
            if start <= FRESH_HOOK and FRESH_HOOK + len(FRESH_ORIGINAL) <= end and fresh_active(rom):
                offset = FRESH_HOOK - start
                current[offset:offset + len(FRESH_ORIGINAL)] = rom.source[FRESH_HOOK:FRESH_HOOK + len(FRESH_ORIGINAL)]
            if current != rom.source[start:end]:
                raise RomError('Native item-use instructions differ')
        if any(not is_evolution_item(rom, project.adapter, item) for item in ITEM_NAMES):
            raise RomError('Evolution item identity or callback differs')
        for index, name in SPECIES_NAMES.items():
            if project.adapter.get_record('species', index)['name'].strip() != name:
                raise RomError('Evolution species identity differs')
        for species, branches in ((1229, ((812, 1230), (814, 1231))), (1306, ((842, 1307),))):
            expected = [{'method': 7, 'qualifier': 0, 'parameter': item, 'target': target, 'auxiliary': 0}
                        for item, target in branches]
            actual = project.adapter.get_record('evolutions', species)['evolutions']
            if actual[:len(expected)] != expected or any(any(row.values()) for row in actual[len(expected):]):
                raise RomError('Evolution item target rows differ')
        if rom.read(STONE_EFFECT, 6) != bytes.fromhex('000000008000'):
            raise RomError('Evolution stone effect differs')
        from .legacy_evolution_items import active, validate as validate_legacy
        if active(rom):
            issues = validate_legacy(project)
            if issues:
                return issues
    except (RomError, IndexError, KeyError, struct.error, ValueError) as error:
        return [{'severity': 'error', 'message': 'Invalid evolution item patch: ' + str(error)}]
    return []


def _mappings(project, species, items):
    if (not isinstance(items, dict) or set(items) != set(ITEM_SYMBOLS)
            or any(type(value) is not int or value < 800 for value in items.values())
            or len(set(items.values())) != 3):
        raise RomError('Three distinct explicitly mapped new evolution items are required')
    if (not isinstance(species, dict) or set(species) != set(SPECIES_SYMBOLS)
            or any(type(value) is not int or value < 1200 for value in species.values())
            or len(set(species.values())) != 5):
        raise RomError('Five distinct explicitly mapped new species are required')
    identities, rows, item_identities, _, _ = gen9_evolutions._references()
    source_species = {row['source_symbol']: row for row in gen9.load_pack()['species']}
    for symbol, index in species.items():
        gen9_evolutions._actual_species(project, symbol, species, identities)
        actual = project.adapter.get_record('species', index)
        if any(actual[key] != value for key, value in source_species[symbol]['fields'].items()):
            raise RomError('Species does not match its pinned source identity: ' + symbol)
    for symbol, index in items.items():
        if project.adapter.get_record('items', index)['name'].strip() != item_identities[symbol]['name_zh']:
            raise RomError('Item does not match its pinned source identity: ' + symbol)
    by_symbol = {row['source_symbol']: row for row in rows}
    expected = {'SPECIES_CHARCADET': [('ITEM_AUSPICIOUS_ARMOR', 'SPECIES_ARMAROUGE'),
                                     ('ITEM_MALICIOUS_ARMOR', 'SPECIES_CERULEDGE')],
                'SPECIES_POLTCHAGEIST_COUNTERFEIT': [('ITEM_UNREMARKABLE_TEACUP', 'SPECIES_SINISTCHA_UNREMARKABLE')]}
    for symbol, branches in expected.items():
        actual = by_symbol[symbol]['branches']
        if [(row['parameter'], row['target_symbol']) for row in actual] != branches:
            raise RomError('Pinned evolution branches differ: ' + symbol)
        for row in actual:
            if row['method'] != 'EVO_ITEM' or row['conditions']:
                raise RomError('Pinned evolution branch has additional conditions: ' + symbol)
            expected_api = {'evolution_trigger_id': '3',
                            'trigger_item_id': item_identities[row['parameter']]['pokeapi_metadata_id']}
            if symbol == 'SPECIES_POLTCHAGEIST_COUNTERFEIT':
                expected_api.update(required_pokemon_form_id='1012', evolved_pokemon_form_id='1013')
            ignored = {'id', 'evolved_species_id', 'version_group_id', 'is_default'}
            if sum({key: value for key, value in api.items()
                    if key not in ignored and value not in ('', '0')} == expected_api
                   for api in row['pokeapi_rows']) != 1:
                raise RomError('Independent evolution item evidence differs: ' + symbol)
    return expected


def _source_guard(project):
    rom = project.rom
    if rom.sha256 != VERIFIED_SHA256 or project.adapter.id != 'ultimate-emerald-55':
        raise RomError('Candidate requires the verified UE55 source')
    for at, original, _ in HOOKS:
        if rom.source[at:at + len(original)] != original or rom.read(at, len(original)) != original:
            raise RomError('Native item-use hook already changed')
    # The four-byte literal between the first two ranges is a relocated data pointer.
    for start, end in ((0x6BD04, 0x6C2E8), (0x6C2EC, 0x6C9AA),
                       (0x1B7CEC, 0x1B7E4A), (0xFE378, 0xFE394)):
        if rom.read(start, end - start) != rom.source[start:end]:
            raise RomError('Native item-use instructions differ')
    gen9_evolutions._guard(project, gen9_evolutions._references()[3])
    effect_ref = 0x31E58C + (95 - 13) * 4
    if (rom.pointer(effect_ref) != STONE_EFFECT
            or rom.read(STONE_EFFECT, 6) != bytes.fromhex('000000008000')):
        raise RomError('Native evolution-stone effect differs')
    stone_at = project.adapter.catalogs._item_offset() + 95 * 44
    stone = rom.read(stone_at, 44)
    if (stone[18] != 0 or stone[26:28] != b'\x01\x01'
            or struct.unpack_from('<I', stone, 28)[0] != STONE_CALLBACK):
        raise RomError('Native evolution-stone item callback differs')


def install(project, species, items, expected_sha256):
    """Atomically install the fingerprint-locked three-item extension."""
    rom = project.rom
    if species != SPECIES or items != ITEMS:
        raise RomError('Evolution item patch requires the verified assembled IDs')
    if hashlib.sha256(rom.data).hexdigest() != expected_sha256:
        raise RomError('Working ROM changed since item preflight')
    _source_guard(project)
    expected = _mappings(project, species, items)
    item_base = project.adapter.catalogs._item_offset()
    for symbol, index in items.items():
        at = item_base + index * 44
        raw = rom.read(at, 44)
        if (struct.unpack_from('<H', raw, 14)[0] != index or raw[18:20] != b'\0\0'
                or raw[24:] != rom.source[0xFC2C7C + 181 * 44 + 24:0xFC2C7C + 182 * 44]
                or project.adapter.get_record('items', index)['description'] not in ('效果待实现', DESCRIPTION)):
            raise RomError('Item must use the independently verified neutral placeholder: ' + symbol)
    for symbol in expected:
        rows = project.adapter.get_record('evolutions', species[symbol])['evolutions']
        if any(any(row.values()) for row in rows):
            raise RomError('Existing evolution entries would be overwritten: ' + symbol)

    with rom.transaction('Install armor and teacup evolutions'):
        codes = []
        for (at, _, _), payload in zip(HOOKS, CODE):
            dest = rom.allocate(len(payload))
            rom.write(dest, payload)
            rom.write(at, bytes.fromhex('00480047') + struct.pack('<I', 0x08000001 + dest))
            codes.append((dest, payload))
        for symbol, index in items.items():
            at = item_base + index * 44
            rom.write(at + 27, b'\x01')
            rom.write(at + 28, struct.pack('<I', STONE_CALLBACK))
            project.adapter.update_record('items', index, {'description': DESCRIPTION})
        for symbol, branches in expected.items():
            evolution_rows = [{'method': 7, 'qualifier': 0, 'parameter': items[item],
                               'target': species[target], 'auxiliary': 0}
                              for item, target in branches]
            project.adapter.update_record('evolutions', species[symbol], {'evolutions': evolution_rows})
            actual = project.adapter.get_record('evolutions', species[symbol])['evolutions']
            if actual[:len(evolution_rows)] != evolution_rows or any(any(row.values()) for row in actual[len(evolution_rows):]):
                raise RomError('Evolution row readback differs')
        errors = [issue for issue in project.validate() if issue['severity'] == 'error']
        if errors:
            raise RomError('Evolution item validation failed: ' + errors[0]['message'])
    return {'items': items.copy(), 'species': species.copy(), 'code_offsets': [at for at, _ in codes],
            'working_sha256': hashlib.sha256(rom.data).hexdigest(),
            'status': 'installed',
            'limitations': ['No full item-use or save/load regression for every item.',
                            'Only the existing Poltchageist base form is covered.']}
