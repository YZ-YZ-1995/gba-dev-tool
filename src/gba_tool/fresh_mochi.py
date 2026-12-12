"""Fresh-Start Mochi, using the verified native party-mon accessors."""
import struct

from .gimmighoul_evolution import _assemble
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .shop_descriptions import matches_owned

ITEM = 856
HOOK = 0x6BD04
ORIGINAL = bytes.fromhex('10b581b00904090c1206120e1b061b0e')
JUMP = bytes.fromhex('08b4024b9c4608bc6047c046')
MESSAGE_HOOK = 0x1B6310
MESSAGE_ORIGINAL = bytes.fromhex('00b50004000c01f0')
MESSAGE_JUMP = bytes.fromhex('004b1847')


def program(helper=0x08068D0D):
    return _assemble([
        ('h', 0xB408), ('ldr', 3, ITEM), ('h', 0x4299, 0xBC08), ('b', 1, 'normal'),
        ('h', 0xB5F0, 0xB081, 0x1C04, 0x251A, 0x2600, 0x2000, 0x9000),
        ('label', 'loop'), ('h', 0x1C20, 0x1C29, 0x2200),
        ('ldr', 3, 0x0806A519), ('bl', 'call'), ('h', 0x2800), ('b', 0, 'next'),
        ('h', 0x1C20, 0x1C29, 0x466A), ('ldr', 3, 0x0806ACAD), ('bl', 'call'),
        ('h', 0x2601), ('label', 'next'), ('h', 0x3501, 0x2D20), ('b', 1, 'loop'),
        ('h', 0x2E00), ('b', 0, 'none'), ('h', 0x1C20), ('ldr', 3, helper),
        ('bl', 'call'), ('h', 0x2000, 0x2800), ('b', 0, 'return'),
        ('label', 'none'), ('h', 0x2001), ('label', 'return'),
        ('h', 0xB001, 0xBDF0),
        ('label', 'normal'), ('h', 0xB510, 0xB081, 0x0409, 0x0C09,
         0x0612, 0x0E12, 0x061B, 0x0E1B),
        ('ldr', 4, 0x0806BD15), ('h', 0x4720), ('label', 'call'), ('h', 0x4718),
    ])


def health_program():
    return _assemble([
        ('h', 0xB5F0, 0xB081, 0x1C04), ('ldr', 7, 0x0806A519),
        ('h', 0x2139, 0x2200, 0x1C3B), ('bl', 'call'),
        ('h', 0x1C05, 0x1C20, 0x213A, 0x2200, 0x1C3B), ('bl', 'call'),
        ('h', 0x1C06, 0x1C20), ('ldr', 3, 0x08068D0D), ('bl', 'call'),
        ('h', 0x2D00), ('b', 0, 'zero'),
        ('h', 0x1C20, 0x213A, 0x2200, 0x1C3B), ('bl', 'call'),
        ('h', 0x1940, 0x42B0), ('b', 8, 'done'),
        ('h', 0x2001), ('b', 1, 'write'),
        ('label', 'zero'), ('h', 0x2000),
        ('label', 'write'), ('h', 0x9000, 0x1C20, 0x2139, 0x466A),
        ('ldr', 3, 0x0806ACAD), ('bl', 'call'),
        ('label', 'done'), ('h', 0xB001, 0xBDF0), ('label', 'call'), ('h', 0x4718),
    ])



def message_program(description_ptr):
    return _assemble([
        ('ldr', 3, ITEM), ('h', 0x4298), ('b', 0, 'fresh'),
        ('h', 0xB500, 0x0400, 0x0C00), ('ldr', 3, 0x081B7CED), ('bl', 'call'),
        ('ldr', 3, 0x081B631B), ('h', 0x4718),
        ('label', 'fresh'), ('ldr', 0, 0x02021FC4), ('ldr', 1, description_ptr),
        ('ldr', 3, 0x08008EE1), ('h', 0x4718), ('label', 'call'), ('h', 0x4718),
    ])


def message_text():
    from .adapters import encode_text
    return encode_text('全部努力值归零了。')[:-1] + bytes.fromhex('fc09ff')


def message_active(rom):
    raw = rom.read(MESSAGE_HOOK, 8)
    if raw[:4] != MESSAGE_JUMP:
        return False
    at = struct.unpack_from('<I', raw, 4)[0] - GBA_BASE - 1
    marker = 0x09876543
    template = message_program(marker)
    if (at, at + len(template)) not in rom.allocations:
        return False
    code = rom.read(at, len(template))
    literal = template.index(struct.pack('<I', marker))
    address = struct.unpack_from('<I', code, literal)[0]
    if code != message_program(address):
        return False
    if address == GBA_BASE + description(rom):
        return True
    at = address - GBA_BASE
    text = message_text()
    return (at, at + len(text)) in rom.allocations and rom.read(at, len(text)) == text


def message_waits(rom):
    if not message_active(rom):
        return False
    at = struct.unpack_from('<I', rom.read(MESSAGE_HOOK, 8), 4)[0] - GBA_BASE - 1
    template = message_program(0x09876543)
    literal = template.index(struct.pack('<I', 0x09876543))
    address = struct.unpack('<I', rom.read(at + literal, 4))[0]
    return address != GBA_BASE + description(rom)


def fix_message_wait(project):
    rom = project.rom
    if not message_active(rom) or message_waits(rom):
        raise RomError('Original Fresh-Start Mochi success message is required')
    at = struct.unpack_from('<I', rom.read(MESSAGE_HOOK, 8), 4)[0] - GBA_BASE - 1
    with rom.transaction('Wait for Fresh-Start Mochi success message'):
        text = message_text()
        text_at = rom.allocate(len(text), 4)
        rom.write(text_at, text)
        rom.write(at, message_program(GBA_BASE + text_at))
        if not message_waits(rom):
            raise RomError('Fresh-Start Mochi success message wait differs')
    return text_at


def fix_message(project):
    rom = project.rom
    if not active(rom) or rom.read(MESSAGE_HOOK, 8) != MESSAGE_ORIGINAL:
        raise RomError('Fresh-Start Mochi and original message generator are required')
    with rom.transaction('Correct Fresh-Start Mochi success message'):
        text = message_text()
        text_at = rom.allocate(len(text), 4)
        rom.write(text_at, text)
        code = message_program(GBA_BASE + text_at)
        at = rom.allocate(len(code), 4)
        rom.write(at, code)
        rom.write(MESSAGE_HOOK, MESSAGE_JUMP + struct.pack('<I', GBA_BASE + at + 1))
        if not message_waits(rom):
            raise RomError('Fresh-Start Mochi message differs')
    return at


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256 or rom.source[HOOK:HOOK + len(ORIGINAL)] != ORIGINAL
            or rom.source[MESSAGE_HOOK:MESSAGE_HOOK + 8] != MESSAGE_ORIGINAL):
        raise RomError('Fresh-Start Mochi requires the verified item interpreter')
    rom.authorize(HOOK, HOOK + len(ORIGINAL), 'Fresh-Start Mochi item interpreter')
    rom.authorize(MESSAGE_HOOK, MESSAGE_HOOK + 8, 'Fresh-Start Mochi success message')


def active(rom):
    raw = rom.read(HOOK, len(JUMP) + 4)
    if raw[:len(JUMP)] != JUMP:
        return False
    at = struct.unpack_from('<I', raw, len(JUMP))[0] - GBA_BASE - 1
    template = program()
    if (at, at + len(template)) not in rom.allocations:
        return False
    code = rom.read(at, len(template))
    literal = template.index(struct.pack('<I', 0x08068D0D))
    helper = struct.unpack_from('<I', code, literal)[0]
    if code != program(helper):
        return False
    if helper == 0x08068D0D:
        return True
    at = helper - GBA_BASE - 1
    expected = health_program()
    return (at, at + len(expected)) in rom.allocations and rom.read(at, len(expected)) == expected


def hp_fixed(rom):
    if not active(rom):
        return False
    at = struct.unpack_from('<I', rom.read(HOOK, len(JUMP) + 4), len(JUMP))[0] - GBA_BASE - 1
    literal = program().index(struct.pack('<I', 0x08068D0D))
    return struct.unpack('<I', rom.read(at + literal, 4))[0] != 0x08068D0D


def fix_hp(project):
    rom = project.rom
    if not active(rom) or hp_fixed(rom):
        raise RomError('Original Fresh-Start Mochi is required')
    at = struct.unpack_from('<I', rom.read(HOOK, len(JUMP) + 4), len(JUMP))[0] - GBA_BASE - 1
    with rom.transaction('Preserve HP when resetting EVs'):
        code = health_program()
        helper = rom.allocate(len(code), 4)
        rom.write(helper, code)
        rom.write(at, program(GBA_BASE + helper + 1))
        if not hp_fixed(rom):
            raise RomError('Fresh-Start Mochi HP fix differs')
    return helper


def description(rom):
    from .item_addition import item_layout
    at, _ = item_layout(rom)
    return struct.unpack('<I', rom.read(at + ITEM * 44 + 20, 4))[0] - GBA_BASE


def validate(project):
    from . import mochi, coin_shop
    from .adapters import encode_text
    rom = project.rom
    try:
        if rom.read(HOOK, len(ORIGINAL)) == ORIGINAL:
            return []
        if not active(rom) or not mochi.active(rom) or not mochi.ui_active(rom):
            raise RomError('Fresh-Start Mochi hooks differ')
        ui_at = struct.unpack_from('<I', rom.read(mochi.UI_HOOK, 8), 4)[0] - GBA_BASE - 1
        if rom.read(ui_at, len(mochi.ui_program(True))) != mochi.ui_program(True):
            raise RomError('Fresh-Start Mochi party-menu guard differs')
        row = project.adapter.get_record('items', ITEM)
        at = project.item_addition.offset + ITEM * 44
        if (row['name'].strip() != '净空粘糕' or row['price'] != 5000
                or rom.read(at + 26, 6) != b'\x01\x01' + struct.pack('<I', mochi.CALLBACK)):
            raise RomError('Fresh-Start Mochi item record differs')
        desc = encode_text('让宝可梦的全部努力值归零。')
        addr = description(rom)
        if not matches_owned(rom, ITEM, addr, desc):
            raise RomError('Fresh-Start Mochi description differs')
        if coin_shop.validate(project):
            raise RomError('Fresh-Start Mochi shop differs')
        issues = []
        if not hp_fixed(rom):
            issues.append({'severity': 'warning', 'message': 'Fresh-Start Mochi HP fix required'})
        if not message_active(rom):
            if rom.read(MESSAGE_HOOK, 8) != MESSAGE_ORIGINAL:
                raise RomError('Fresh-Start Mochi message hook differs')
            issues.append({'severity': 'warning', 'message': 'Fresh-Start Mochi success message fix required'})
        elif not message_waits(rom):
            issues.append({'severity': 'warning', 'message': 'Fresh-Start Mochi success message wait required'})
        return issues
    except (RomError, ValueError, KeyError, IndexError, struct.error) as exc:
        return [{'severity': 'error', 'message': 'Fresh-Start Mochi: ' + str(exc)}]


def install(project):
    from . import mochi, coin_shop
    from .adapters import encode_text
    rom = project.rom
    authorize(rom)
    if rom.read(HOOK, len(ORIGINAL)) != ORIGINAL or not mochi.active(rom) or not mochi.ui_active(rom):
        raise RomError('The original interpreter and installed mochi are required')
    if project.adapter.get_record('items', ITEM)['name'].strip() != '净空粘糕':
        raise RomError('Fresh-Start Mochi item identity differs')
    old = []
    for hook in mochi.HOOKS:
        wrapper = struct.unpack_from('<I', rom.read(hook, 8), 4)[0] - GBA_BASE - 1
        code = rom.read(wrapper, 52)
        table = struct.unpack_from('<I', code, 40)[0] - GBA_BASE
        old.append((wrapper, table, mochi.old_hook(rom, hook)))
    if old[0][1] != old[1][1] or (old[0][1], old[0][1] + 72) not in rom.allocations:
        raise RomError('Six-mochi effect table required')
    inventories = []
    for site, _, items in coin_shop.SITES:
        values = (*items, coin_shop.COIN, *coin_shop.EVOLUTION_ITEMS, *mochi.ITEMS, 0)
        at = rom.pointer(site + 1)
        data = struct.pack('<' + 'H' * len(values), *values)
        if (at, at + len(data)) not in rom.allocations or rom.read(at, len(data)) != data:
            raise RomError('Six-mochi shop required')
        inventories.append((at, at + len(data)))
    with rom.transaction('Add Fresh-Start Mochi'):
        helper_code = health_program()
        helper = rom.allocate(len(helper_code), 4)
        rom.write(helper, helper_code)
        code = program(GBA_BASE + helper + 1)
        at = rom.allocate(len(code), 4)
        rom.write(at, code)
        rom.write(HOOK, JUMP + struct.pack('<I', GBA_BASE + at + 1))
        data = mochi.payload(rom)
        table_at = old[0][1]
        rom.release(table_at, table_at + 72)
        rom.allocate(76, 4, at=table_at)
        table = GBA_BASE + table_at
        pointers = b''.join(struct.pack('<I', table + 28 + (i % 6) * 8) for i in range(7))
        rom.write(table_at, pointers + data)
        for i, (wrapper, _, previous) in enumerate(old):
            rom.write(wrapper, mochi.program(table, previous, bool(i), True))
        ui = struct.unpack_from('<I', rom.read(mochi.UI_HOOK, 8), 4)[0] - GBA_BASE - 1
        rom.write(ui, mochi.ui_program(True))
        project.adapter.update_record('items', ITEM, {'price': 5000})
        for (site, _, items), previous in reversed(list(zip(coin_shop.SITES, inventories))):
            values = (*items, coin_shop.COIN, *coin_shop.EVOLUTION_ITEMS, *mochi.ITEMS, ITEM, 0)
            data = struct.pack('<' + 'H' * len(values), *values)
            at = rom.allocate(len(data), 4)
            rom.write(at, data)
            rom.write_pointer(site + 1, at)
            rom.release(*previous)
        text = encode_text('让宝可梦的全部努力值归零。')
        text_at = rom.allocate(len(text), 4)
        rom.write(text_at, text)
        row = project.item_addition.offset + ITEM * 44
        rom.write(row + 20, struct.pack('<I', GBA_BASE + text_at))
        rom.write(row + 27, b'\x01')
        rom.write(row + 28, struct.pack('<I', mochi.CALLBACK))
        fix_message(project)
        errors = validate(project) + mochi.validate(project) + project.item_addition.validate()
        if errors:
            raise RomError(errors[0]['message'])
    return {'item': ITEM, 'price': 5000, 'location': '古辰镇商店'}
