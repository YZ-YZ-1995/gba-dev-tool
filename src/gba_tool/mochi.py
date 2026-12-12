"""Reuse native medicine effects for the six EV-raising Paldea mochi."""
import struct

from .gimmighoul_evolution import _assemble
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256

ITEMS = {850: ('体力粘糕', 63), 851: ('肌力粘糕', 64), 852: ('抵抗粘糕', 65),
         853: ('智力粘糕', 67), 854: ('精神粘糕', 70), 855: ('瞬发粘糕', 66)}
HOOKS = (0x6BE70, 0x1B7CF8)
UI_HOOK = 0x1B62D0
UI_ORIGINAL = bytes.fromhex('00b50004000caf28')
CAP = ((0x6C468, 0x63, 0xFB), (0x6C470, 0x64, 0xFC), (0x6C476, 0x64, 0xFC),
       (0x6CA54, 0x63, 0xFB), (0x6CA5C, 0x64, 0xFC), (0x6CA62, 0x64, 0xFC))
CALLBACK = 0x080FDEA1


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256 or rom.source[UI_HOOK:UI_HOOK + 8] != UI_ORIGINAL
            or any(rom.source[at] != old for at, old, _ in CAP)):
        raise RomError('Mochi requires the verified medicine interpreter')
    rom.authorize(UI_HOOK, UI_HOOK + 8, 'Mochi party menu healing check')
    for at, _, _ in CAP:
        rom.authorize(at, at + 1, 'Modern EV medicine cap')


def program(table, old, menu, fresh=False):
    ins = [('h', 0xB081, 0xB40E)]
    if not menu:
        ins.append(('h', 0x9907))
    ins += [('ldr', 3, 850), ('h', 0x1ACB, 0x2B06 if fresh else 0x2B05), ('b', 8, 'old'),
            ('h', 0x009B), ('ldr', 2, table), ('h', 0x58D0)]
    if menu:
        ins.append(('h', 0x1C04))
    ins += [('ldr', 3, 0x081B7D21 if menu else 0x0806BEF7), ('h', 0x4280),
            ('b', 0, 'done'), ('label', 'old'), ('ldr', 3, old),
            ('label', 'done'), ('h', 0x9303, 0xBC0E, 0xBD00)]
    return _assemble(ins)


def ui_program(fresh=False):
    return _assemble([('h', 0xB500, 0x0400, 0x0C00), ('ldr', 1, 850),
                      ('h', 0x1A41, 0x2906 if fresh else 0x2905), ('b', 9, 'mochi'), ('h', 0x28AF),
                      ('ldr', 1, 0x081B62D9), ('h', 0x4708),
                      ('label', 'mochi'), ('h', 0x2000, 0xBC02, 0x4708)])


def ui_active(rom):
    hook = rom.read(UI_HOOK, 8)
    if hook[:4] != bytes.fromhex('00490847'):
        return False
    at = struct.unpack_from('<I', hook, 4)[0] - GBA_BASE - 1
    return any((at, at + len(code)) in rom.allocations and rom.read(at, len(code)) == code
               for code in (ui_program(), ui_program(True)))


def fix_ui(project):
    rom = project.rom
    authorize(rom)
    if (rom.read(UI_HOOK, 8) != UI_ORIGINAL
            or not all(old_hook(rom, hook) is not None for hook in HOOKS)
            or any(rom.read(at, 1) != bytes([new]) for at, _, new in CAP)):
        raise RomError('Installed mochi and original party menu check are required')
    with rom.transaction('Fix mochi party menu healing check'):
        code = ui_program()
        at = rom.allocate(len(code), 4)
        rom.write(at, code)
        rom.write(UI_HOOK, bytes.fromhex('00490847') + struct.pack('<I', GBA_BASE + at + 1))
        if not ui_active(rom):
            raise RomError('Mochi party menu hook differs')
    return at


def payload(rom):
    effects = []
    for _, vitamin in ITEMS.values():
        address = struct.unpack_from('<I', rom.source, 0x31E58C + (vitamin - 13) * 4)[0] - GBA_BASE
        effect = bytearray(rom.source[address:address + 7])
        if effect[5] & 0xE0 != 0xE0 or effect[6] != 10:
            raise RomError('Native vitamin effect differs')
        effect[5] &= 0x1F
        effects.append(bytes(effect) + b'\0')
    return b''.join(effects)


def old_hook(rom, hook):
    """Return the prior item hook if a complete recognized wrapper is present."""
    raw = rom.read(hook, 8)
    if raw[:4] != bytes.fromhex('00480047'):
        return None
    at = struct.unpack_from('<I', raw, 4)[0] - GBA_BASE - 1
    if (at, at + 52) not in rom.allocations:
        return None
    code = rom.read(at, 52)
    table, old = struct.unpack_from('<I', code, 40)[0], struct.unpack_from('<I', code, 48)[0]
    data = table - GBA_BASE
    for fresh, count in ((False, 6), (True, 7)):
        pointers = b''.join(struct.pack('<I', table + count * 4 + (i % 6) * 8) for i in range(count))
        effects = payload(rom)
        if (code == program(table, old, hook == HOOKS[1], fresh)
                and (data, data + len(pointers) + len(effects)) in rom.allocations
                and rom.read(data, len(pointers) + len(effects)) == pointers + effects):
            return old
    return None


def active(rom):
    return all(old_hook(rom, hook) is not None for hook in HOOKS) and all(
        rom.read(at, 1) == bytes([new]) for at, _, new in CAP)


def recognized(rom, ident):
    if ident in ITEMS:
        return active(rom)
    from .fresh_mochi import ITEM, active as fresh_active
    return ident == ITEM and fresh_active(rom)


def description(rom, ident):
    if ident not in ITEMS:
        from .fresh_mochi import description
        return description(rom)
    vitamin = ITEMS[ident][1]
    return struct.unpack_from('<I', rom.source, 0xFC2C7C + vitamin * 44 + 20)[0] - GBA_BASE


def validate(project):
    rom = project.rom
    if all(rom.read(at, 1) == bytes([old]) for at, old, _ in CAP):
        return []
    try:
        if not active(rom):
            raise RomError('Mochi code or modern medicine caps differ')
        ui_issues = []
        if not ui_active(rom):
            if rom.read(UI_HOOK, 8) != UI_ORIGINAL:
                raise RomError('Mochi party menu hook differs')
            ui_issues.append({'severity': 'warning', 'message': 'Mochi party menu requires fix_ui upgrade'})
        for ident, (name, _) in ITEMS.items():
            row = project.adapter.get_record('items', ident)
            at = project.item_addition.offset + ident * 44
            raw = rom.read(at, 44)
            if (row['name'].strip() != name or raw[26:28] != b'\x01\x01'
                    or struct.unpack_from('<I', raw, 28)[0] != CALLBACK
                    or struct.unpack_from('<I', raw, 20)[0] != GBA_BASE + description(rom, ident)
                    or row['price'] != project.adapter.get_record('items', ITEMS[ident][1])['price']):
                raise RomError('Mochi item record differs')
        return ui_issues
    except (RomError, ValueError, KeyError, IndexError, struct.error) as exc:
        return [{'severity': 'error', 'message': 'Mochi: ' + str(exc)}]


def install(project):
    from . import evolution_items, coin_shop
    rom = project.rom
    authorize(rom)
    if active(rom) or not evolution_items._installed(rom) or coin_shop.validate(project):
        raise RomError('Existing medicine hooks and shop must be intact')
    for ident, (name, _) in ITEMS.items():
        row = project.adapter.get_record('items', ident)
        if row['name'].strip() != name or row['hold_effect'] != 0:
            raise RomError('Mochi item identity differs')
    old_hooks = [struct.unpack('<I', rom.read(at + 4, 4))[0] for at in HOOKS]
    old_shops = []
    for site, _, items in coin_shop.SITES:
        values = (*items, coin_shop.COIN, *coin_shop.EVOLUTION_ITEMS, 0)
        at = rom.pointer(site + 1)
        data = struct.pack('<' + 'H' * len(values), *values)
        if (at, at + len(data)) not in rom.allocations or rom.read(at, len(data)) != data:
            raise RomError('Existing shop inventory differs')
        old_shops.append((at, at + len(data)))
    with rom.transaction('Add EV mochi and update medicine caps'):
        data_at = rom.allocate(72, 4)
        table = GBA_BASE + data_at
        data = b''.join(struct.pack('<I', table + 24 + i * 8) for i in range(6)) + payload(rom)
        rom.write(data_at, data)
        for hook, old, menu in zip(HOOKS, old_hooks, (False, True)):
            code = program(table, old, menu)
            at = rom.allocate(len(code), 4)
            rom.write(at, code)
            rom.write(hook, bytes.fromhex('00480047') + struct.pack('<I', GBA_BASE + at + 1))
        for at, old, new in CAP:
            if rom.read(at, 1) != bytes([old]):
                raise RomError('Medicine cap was already changed')
            rom.write(at, bytes([new]))
        fix_ui(project)
        for ident, (_, vitamin) in ITEMS.items():
            project.adapter.update_record('items', ident, {'price': project.adapter.get_record('items', vitamin)['price']})
            at = project.item_addition.offset + ident * 44
            rom.write(at + 20, struct.pack('<I', GBA_BASE + description(rom, ident)))
            rom.write(at + 27, b'\x01')
            rom.write(at + 28, struct.pack('<I', CALLBACK))
        for (site, _, items), previous in zip(coin_shop.SITES, old_shops):
            values = (*items, coin_shop.COIN, *coin_shop.EVOLUTION_ITEMS, *ITEMS, 0)
            data = struct.pack('<' + 'H' * len(values), *values)
            at = rom.allocate(len(data), 4)
            rom.write(at, data)
            rom.write_pointer(site + 1, at)
            rom.release(*previous)
        errors = validate(project) + coin_shop.validate(project) + project.item_addition.validate() + evolution_items.validate(project)
        errors = [issue for issue in errors if issue['severity'] == 'error']
        if errors:
            raise RomError(errors[0]['message'])
    return {'items': list(ITEMS), 'location': '古辰镇商店', 'modern_vitamin_cap': 252}
