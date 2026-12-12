"""Offer and commit Terastallization through the native battle controller."""

import struct

from . import native_terastal_effects
from .adapters import encode_text
from .dragonize import _allocate_best
from .native_mega_feraligatr import ABILITIES
from .resources import decode_4bpp_tiles, encode_4bpp_tiles, lz77_compress, lz77_decompress
from .rocky_payload import _bl, _bl_target
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call, _jump


CHOOSER, BEFORE_MAX = 0x1D6ADD4, 0x1D6AE64
TURN, MAX_TURN, SCRIPT_MEGA = 0x1D5D390, 0x1D5D39C, 0x1D6517C
Z_COMMIT, Z_MOVE, MENU_ART = 0x1D57C94, 0x1D5CCF4, 0x1D607A0
MESSAGE = 0x1D4AAFC
GIMMICKS, FLAGS = 0x0203F014, 0x02022FEC
ATTACKER, ACTIONS, COUNT, ACTIVE = 0x0202420B, 0x0202421C, 0x0202406C, 0x02024064
SELECT_TERA, STELLAR = 5, 25
STELLAR_FORM_ABILITY, BATTLER_SPRITES, RELOAD_SPRITE = 379, 0x020241E4, 0x0805E8F5
STOCK_MEGA, STOCK_MAX, STOCK_Z = 0x09D5B904, 0x09D5C600, 0x09D5CC78
STOCK_SELECTION, QUEUE_SCRIPT = 0x09D6AA68, 0x09D4B074
STOCK_FORM_TARGET = 0x09D6AC90
ULTRA_MENU, ULTRA_COMMIT = 0x1D6AE4E, 0x1D5BA0C
ULTRA_SITES = {site: _bl(GBA_BASE + site, STOCK_FORM_TARGET) for site in (ULTRA_MENU, ULTRA_COMMIT)}
Z_ACTIVATED, STOCK_Z_SCRIPT = 0x1D57D14, 0x09D4B03C
Z_ACTIVATED_BEFORE = _bl(GBA_BASE + Z_ACTIVATED, STOCK_Z_SCRIPT)
STOCK_ART, TEMPLATE = 0x1D77F18, 0x09D89410
LOAD_SPRITE_PALETTE, STOCK_SPRITE_CALLBACK = 0x08008745, 0x09D605B1
PRINT_IDS = (0xFFF0, 0xFFF1)
PARTS = ('eligible', 'try_selected', 'z_check', 'descriptor', 'stellar_descriptor', 'script', 'texts')
SITES = {
    CHOOSER: ('chooser', '284b70b51a68041e'),
    BEFORE_MAX: ('fallback', '2000fff78ffe2b00'),
    TURN: ('turn', '2000fef7b7fa0028'),
    MAX_TURN: ('max', '2000fff72ff90028'),
    SCRIPT_MEGA: ('script_mega', '1878f6f7c1fb0028'),
    Z_COMMIT: ('z_commit', '04f0f0ff00287dd0'),
    Z_MOVE: ('z_move', 'fff7c0ff05002000'),
    MENU_ART: ('menu_art', '0ed0200018331d00'),
    MESSAGE: ('message', 'f0b5ba4b1b7885b0'),
}
BEFORE = {site: bytes.fromhex(raw) for site, (_, raw) in SITES.items()}
API = struct.Struct('<4I')
DIRECTORY = struct.Struct(f'<{len(PARTS)}I')
STOCK_PARTS = ('mark_stock', 'record_mega', 'record_max', 'record_z')
STOCK_DIRECTORY = struct.Struct(f'<{len(STOCK_PARTS)}I')
MAGIC = b'TERASEL1'
MAGIC_NEXT91 = b'TERASEL2'
MAGIC_NEXT92 = b'TERASEL3'
MAGIC_NEXT93 = b'TERASEL4'
MAGIC_STOCK_AFTER_CRYSTAL = b'TERASEL5'
MAGIC_CRYSTAL_CO_USE = b'TERASEL6'
EFFECTS = ((5, 24), (102, 37))  # Legacy native form change and Ultra Burst.
NEXT93_EFFECTS = tuple(zip((5, 102), native_terastal_effects.ANIMATIONS))
CRYSTAL_TAGS, CRYSTAL_PALETTE_TAG = (0x2349, 0x234A), 0x234C
CRYSTAL_COLORS = (
    (0, 0, 0), (5, 7, 13), (4, 11, 18), (5, 20, 23),
    (8, 27, 27), (15, 31, 28), (25, 31, 31), (31, 31, 31),
    (18, 9, 24), (28, 12, 26), (31, 20, 28), (27, 21, 31),
    (21, 11, 7), (31, 22, 9), (31, 29, 13), (31, 30, 24),
)


def _return_from_call():
    return [('label', 'call'), ('h', 0x4718)]


def _eligible(candidate):
    # The stock once-per-battle Mega, Z and Max flags have one bit per battler.
    # Either partner on this side can already have spent its battle gimmick.
    # shortcut: local battles, extend the verified link action packet to carry mode 5.
    return _assemble([
        ('h', 0x2803), ('b', 8, 'none'), ('ldr', 1, FLAGS),
        ('h', 0x7809, 0x2202, 0x4211), ('b', 1, 'none'),
        ('ldr', 1, GIMMICKS), ('h', 0x6809, 0x2900), ('b', 0, 'none'),
        ('h', 0x780A, 0x784B, 0x021B, 0x431A, 0x0992,
         0x7B0B, 0x431A, 0x7B8B, 0x431A, 0x2301, 0x4003, 0x2105, 0x4099, 0x420A),
        ('b', 1, 'none'), ('ldr', 3, candidate | 1), ('h', 0x4718),
        ('label', 'none'), ('h', 0x2000, 0x4770),
    ])


def _eligible_after_stock(candidate, slot):
    # The sixth byte of the side record tracks stock use by party slot, even after a switch.
    return _assemble([
        ('h', 0xB510, 0x0004, 0x2803), ('b', 8, 'none'), ('ldr', 1, FLAGS),
        ('h', 0x7809, 0x2202, 0x4211), ('b', 1, 'none'),
        *_call(slot), ('h', 0x2800), ('b', 0, 'none'),
        ('h', 0x7942, 0x2301, 0x408B, 0x421A), ('b', 1, 'none'),
        ('h', 0x0020), *_call(candidate), ('h', 0xBD10),
        ('label', 'none'), ('h', 0x2000, 0xBD10), *_return_from_call(),
    ])


def _mark_stock(slot):
    return _assemble([
        ('h', 0xB500), *_call(slot), ('h', 0x2800), ('b', 0, 'done'),
        ('h', 0x7942, 0x2301, 0x408B, 0x431A, 0x7142),
        ('label', 'done'), ('h', 0xBD00), *_return_from_call(),
    ])


def _record_mega(mark):
    # A successful Ultra Burst also returns true. Only Mega sets any of bits 6–9.
    return _assemble([
        ('h', 0xB570, 0x0004, 0x2500), ('ldr', 6, GIMMICKS),
        ('h', 0x6833, 0x2B00), ('b', 0, 'attempt'), ('h', 0x881D),
        ('label', 'attempt'), ('h', 0x0020), *_call(STOCK_MEGA),
        ('h', 0x2800), ('b', 0, 'done'),
        ('h', 0x6833, 0x2B00), ('b', 0, 'success'),
        ('h', 0x881B, 0x406B, 0x059B, 0x0F1B), ('b', 0, 'success'),
        ('h', 0x0020), *_call(mark),
        ('label', 'success'), ('h', 0x2001),
        ('label', 'done'), ('h', 0xBD70), *_return_from_call(),
    ])


def _record_max(mark):
    return _assemble([
        ('h', 0xB510, 0x0004), *_call(STOCK_MAX), ('h', 0x2800), ('b', 0, 'done'),
        ('h', 0x0020), *_call(mark), ('h', 0x2001),
        ('label', 'done'), ('h', 0xBD10), *_return_from_call(),
    ])


def _record_z(mark):
    # This script is queued only after the native Z-use flags have been written.
    return _assemble([
        ('h', 0xB501), ('ldr', 3, ATTACKER), ('h', 0x7818), *_call(mark),
        ('h', 0xBC01), *_call(STOCK_Z_SCRIPT), ('h', 0xBD00), *_return_from_call(),
    ])


def _chooser(blocked):
    return _assemble([
        ('h', 0xB510, 0x0004), *_call(blocked),
        ('h', 0x2800), ('b', 1, 'denied'),
        ('h', 0x0020, 0xBC10, 0xBC08, 0x469E, 0xB570),
        ('ldr', 3, GIMMICKS), ('h', 0x681A, 0x1E04), *_jump(0x09D6ADDC),
        ('label', 'denied'), ('h', 0x2000, 0xBD10), *_return_from_call(),
    ])


def _ultra_target(used):
    # The native chooser and Mega handler both query the Ultra Burst form separately.
    return _assemble([
        ('h', 0xB503), *_call(used), ('h', 0x2800), ('b', 1, 'blocked'),
        ('h', 0xBC03), *_call(STOCK_FORM_TARGET), ('h', 0xBD00),
        ('label', 'blocked'), ('h', 0xB002, 0x2000, 0xBD00), *_return_from_call(),
    ])


def _fallback(eligible):
    # Mega and Z have already failed. Resume stock Max eligibility when the
    # candidate lacks a permitted Tera Type.
    return _assemble([
        ('h', 0x0020), *_call(eligible), ('h', 0x2800), ('b', 0, 'max'),
        ('h', 0x2000 | SELECT_TERA, 0xBD70),
        ('label', 'max'), ('h', 0x0020), *_call(0x09D6AB88),
        ('h', 0x002B), *_jump(0x09D6AE6C), *_return_from_call(),
    ])


def _try_selected(activate, active_type, script, stride, refresh=0, *, co_use=False):
    stellar = [('h', 0x0020), *_call(refresh), ('ldr', 0, script + stride)] if refresh else [('h', 0x3000 | stride)]
    conflicts = (2,) if co_use else (1, 2, 4)
    # The stock move confirmation stores mode in the low or high three bits.
    # Recheck the actual move action after all battlers have finished choosing.
    return _assemble([
        ('h', 0xB570, 0x0004, 0x2301, 0x4218), ('b', 1, 'none'),
        ('ldr', 3, COUNT), ('h', 0x781B, 0x4298), ('b', 2, 'none'),
        ('ldr', 3, ACTIONS), ('h', 0x5D18, 0x2800), ('b', 1, 'none'),
        ('ldr', 5, GIMMICKS), ('h', 0x682D, 0x782D, 0x2607, 0x2C00),
        ('b', 0, 'pending'), ('h', 0x08ED),
        ('label', 'pending'), ('h', 0x4035, 0x2D00 | SELECT_TERA), ('b', 1, 'none'),
        ('h', 0x0020), *_call(GBA_BASE + CHOOSER), ('h', 0x2800 | SELECT_TERA), ('b', 1, 'clear'),
        ('h', 0x2002, 0x4060), ('ldr', 3, COUNT), ('h', 0x781B, 0x4298), ('b', 2, 'activate'),
        ('ldr', 3, ACTIONS), ('h', 0x5C1B, 0x2B00), ('b', 1, 'activate'),
        ('ldr', 5, GIMMICKS), ('h', 0x682D, 0x782D, 0x2800), ('b', 0, 'partner_mode'),
        ('h', 0x08ED),
        ('label', 'partner_mode'), ('h', 0x4035),
        *[instruction for mode in conflicts for instruction in (('h', 0x2D00 | mode), ('b', 0, 'clear'))],
        ('label', 'activate'), ('h', 0x0020), *_call(activate), ('h', 0x2800), ('b', 0, 'clear'),
        ('h', 0x0020, 0x2100), *_call(STOCK_SELECTION),
        ('ldr', 3, ATTACKER), ('h', 0x701C), ('ldr', 3, ACTIVE), ('h', 0x701C),
        ('h', 0x0020), *_call(active_type), ('h', 0x2800 | STELLAR),
        ('ldr', 0, script), ('b', 1, 'announce'), *stellar,
        ('label', 'announce'), *_call(QUEUE_SCRIPT), ('h', 0x2001, 0xBD70),
        ('label', 'clear'), ('h', 0x0020, 0x2100), *_call(STOCK_SELECTION),
        ('label', 'none'), ('h', 0x2000, 0xBD70), *_return_from_call(),
    ])


def _refresh_form():
    # The native player sprite loader refreshes both live tiles and palette.
    return _assemble([
        ('ldr', 1, ABILITIES), ('h', 0x0042, 0x5A89), ('ldr', 2, STELLAR_FORM_ABILITY),
        ('h', 0x4291), ('b', 1, 'done'), ('ldr', 2, BATTLER_SPRITES),
        ('h', 0x5C12, 0x2A3F), ('b', 8, 'done'), ('h', 0x2101),
        ('ldr', 3, RELOAD_SPRITE), ('h', 0x4718),
        ('label', 'done'), ('h', 0x4770),
    ])


def _turn(try_selected, blocked, stock_mega=STOCK_MEGA):
    # Running both same-side candidates before Max keeps move-menu priority
    # even when a higher-numbered doubles battler selected Tera.
    return _assemble([
        ('h', 0x0020), *_call(try_selected), ('h', 0x2800), ('b', 1, 'finish'),
        ('h', 0x2002, 0x4060), *_call(try_selected), ('h', 0x2800), ('b', 1, 'finish'),
        ('h', 0x0020), *_call(blocked), ('h', 0x2800), ('b', 1, 'blocked'),
        ('h', 0x0020), *_call(stock_mega), ('b', 14, 'finish'),
        ('label', 'blocked'), ('h', 0x2000),
        ('label', 'finish'), ('h', 0x2800), *_jump(0x09D5D398), *_return_from_call(),
    ])


def _old_turn(blocked, mega=False, stock=None):
    begin = [('ldr', 3, ATTACKER), ('h', 0x7818, 0xB401)] if mega else [('h', 0x0020)]
    stock = stock or (STOCK_MEGA if mega else STOCK_MAX)
    return _assemble([
        *begin, *_call(blocked), ('h', 0x2800), ('b', 1, 'blocked'),
        ('h', 0xBC01 if mega else 0x0020), *_call(stock),
        ('b', 14, 'finish'),
        ('label', 'blocked'), *([('h', 0xBC01)] if mega else []), ('h', 0x2000),
        ('label', 'finish'), ('h', 0x2800),
        *_jump(0x09D65184 if mega else 0x09D5D3A4), *_return_from_call(),
    ])


def _z_check(blocked):
    return _assemble([
        ('h', 0xB510, 0x0004), ('ldr', 3, ATTACKER), ('h', 0x7818), *_call(blocked),
        ('h', 0x2800), ('b', 1, 'blocked'), ('h', 0x0020, 0xBC10, 0xBC08, 0x469E),
        ('ldr', 3, STOCK_Z | 1), ('h', 0x4718),
        ('label', 'blocked'), ('h', 0x2000, 0xBD10), *_return_from_call(),
    ])


def _z_continuation(z_check, commit):
    finish = [
        ('h', 0x2800), ('b', 0, 'blocked'), *_jump(0x09D57C9C),
        ('label', 'blocked'), *_jump(0x09D57D98),
    ] if commit else [('h', 0x0005, 0x0020), *_jump(0x09D5CCFC)]
    return _assemble([*_call(z_check), *finish, *_return_from_call()])


def _menu_art(candidate, descriptor, stellar_descriptor, palette=None):
    if palette is not None:
        crystal = [('ldr', 5, descriptor), ('b', 1, 'crystal'), ('ldr', 5, stellar_descriptor),
                   ('label', 'crystal'), ('ldr', 0, palette), *_call(LOAD_SPRITE_PALETTE),
                   ('h', 0x0028, 0x3508)]
    else:
        crystal = [('ldr', 0, descriptor), ('b', 1, 'crystal'), ('ldr', 0, stellar_descriptor),
                   ('label', 'crystal'), ('ldr', 5, TEMPLATE + 0x18)]
    return _assemble([
        ('h', 0x2D03), ('b', 0, 'max'), ('h', 0x2D00 | SELECT_TERA), ('b', 0, 'tera'),
        ('h', 0x0020), ('ldr', 5, TEMPLATE + 0x18), *_jump(0x09D607A8),
        ('label', 'max'), ('ldr', 3, TEMPLATE), *_jump(0x09D607C0),
        ('label', 'tera'), ('ldr', 0, ACTIVE), ('h', 0x7800), *_call(candidate),
        ('h', 0x2800 | STELLAR), *crystal, *_jump(0x09D607C8),
        *_return_from_call(),
    ])


def _crystal_art(rom, stellar=False):
    stock = lz77_decompress(rom.source[STOCK_ART:STOCK_ART + 208], max_output_size=512)
    pixels = decode_4bpp_tiles(stock, 32, 32)
    for y in range(10, 23):
        for x in range(15, 29):
            dx, dy = abs(x - 21), abs(y - 16)
            distance = dx + dy
            if stellar:
                distance += 2 * min(dx, dy)
            pixels[y][x] = 3 if distance > 6 else 9 if distance == 6 else 4 if x > 21 else 6
    return lz77_compress(encode_4bpp_tiles(pixels))


def _crystal_callback():
    # Clear the stock palette trigger before running the shared slide and bob animation.
    # Select the second frame from sheetTileStart when this battler has mode 5 pending.
    return _assemble([
        ('h', 0xB510, 0x0004, 0x2100, 0x8641), *_call(STOCK_SPRITE_CALLBACK),
        ('ldr', 3, GIMMICKS), ('h', 0x681B, 0x7818, 0x8DE3, 0x2B00),
        ('b', 0, 'mode'), ('h', 0x08C0), ('label', 'mode'), ('h', 0x2107, 0x4008),
        ('h', 0x0021, 0x3140, 0x8809, 0x2800 | SELECT_TERA), ('b', 1, 'frame'),
        ('h', 0x3110), ('label', 'frame'), ('ldr', 2, 0xFC00),
        ('h', 0x88A0, 0x4010, 0x4308, 0x80A0, 0xBD10), *_return_from_call(),
    ])


def _crystal_frames(stellar):
    # Original sprite pixels. Independent glyph silhouettes remain clear without color.
    edge = (15, 13, 11, 9, 8, 7, 6, 5, 4, 4, 4, 4, 4, 4, 5, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15)
    normal = [[0] * 32 for _ in range(32)]
    if stellar:
        for y, row in enumerate(normal):
            for x in range(32):
                dx, dy = x - 15, y - 15
                a, b = sorted((abs(dx), abs(dy)))
                distance = 3 * a + b
                if distance > 13:
                    continue
                if distance >= 11:
                    row[x] = 1
                elif distance <= 5:
                    row[x] = 7 if distance <= 2 else 15
                elif abs(dx) > abs(dy):
                    row[x] = (10 if dy < 0 else 9) if dx < 0 else (14 if dy < 0 else 13)
                else:
                    row[x] = (6 if dx < 0 else 4) if dy < 0 else (11 if dx < 0 else 8)
    else:
        for y, left in enumerate(edge, 3):
            right = 30 - left
            for x in range(left, right + 1):
                if x - left < 2 or right - x < 2:
                    color = 1
                elif y <= 11:
                    color = (6 if abs(x - 15) <= 5 else 4) if x <= 19 else 3
                elif y <= 16:
                    color = 5 if x < 14 else 4 if x < 19 else 2
                else:
                    color = 3 if x < 13 else 4 if x < 17 else 2
                normal[y][x] = color
        for x, y in ((13, 7), (13, 8), (14, 8), (12, 8), (13, 9)):
            normal[y][x] = 7
    chosen = [row.copy() for row in normal]
    for x, y in ((4, 4), (26, 4), (4, 26), (26, 26)):
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            chosen[y + dy][x + dx] = 14
        chosen[y][x] = 7
    return encode_4bpp_tiles(normal) + encode_4bpp_tiles(chosen)


def _crystal_sheet(rom, address, callback, stellar):
    tag = CRYSTAL_TAGS[stellar]
    stock = TEMPLATE - GBA_BASE + 0x18
    # Use the native 32x32 OAM and position animation with dedicated resource tags.
    template = (struct.pack('<HH', tag, CRYSTAL_PALETTE_TAG) + rom.source[stock + 4:stock + 20]
                + struct.pack('<I', callback | 1))
    frames = _crystal_frames(stellar)
    return struct.pack('<IHH', address + 8 + len(template), len(frames), tag) + template + lz77_compress(frames)


def _owned_crystal_art(rom, addresses, candidate):
    descriptor, stellar = addresses['descriptor'], addresses['stellar_descriptor']
    menu = addresses['menu_art']
    colors = struct.pack('<16H', *(r | g << 5 | b << 10 for r, g, b in CRYSTAL_COLORS))
    palette = menu + len(_menu_art(candidate, descriptor, stellar, 0))
    callback = palette + 8 + len(colors)
    return {
        'menu_art': (_menu_art(candidate, descriptor, stellar, palette)
                     + struct.pack('<IHH', palette + 8, CRYSTAL_PALETTE_TAG, 0) + colors + _crystal_callback()),
        'descriptor': _crystal_sheet(rom, descriptor, callback, False),
        'stellar_descriptor': _crystal_sheet(rom, stellar, callback, True),
    }


TEXTS = (encode_text('太晶化了！'), encode_text('星晶化了！'))


def _battle_script(message):
    # Display the native battle window and return to the same move action.
    return struct.pack('<BHBHBHB', 0x54, 5, 0x10, message, 0x12, 0x30, 0x3F)


def _animation(animation):
    return struct.pack('<BBBIB', 0x45, 1, animation, 0, 0x3A)


def _effect_script(message, sound, animation):
    # Clear the move menu before the particle animation, and wait for its cleanup.
    text = struct.pack('<BHBHBHB', 0x54, sound, 0x10, message, 0x12, 12, 0x3A)
    return text + _animation(animation) + b'\x3F'


def _message(text):
    return _assemble([
        ('ldr', 3, PRINT_IDS[0]), ('h', 0x4298), ('b', 0, 'tera'),
        ('h', 0x3301, 0x4298), ('b', 0, 'stellar'),
        ('h', 0xB5F0), ('ldr', 3, ACTIVE), ('h', 0x781B, 0xB085), *_jump(0x09D4AB04),
        ('label', 'stellar'), ('ldr', 0, text + len(TEXTS[0])), ('b', 14, 'display'),
        ('label', 'tera'), ('ldr', 0, text),
        ('label', 'display'), ('ldr', 3, 0x0814E6F1), ('h', 0x4718),
    ])


def _programs(rom, at, api, *, effects=False, icons=False, particles=False, allow_stock=False, slot=0):
    candidate, activate, active_type, used = api
    addresses = {name: GBA_BASE + value for name, value in at.items()}
    animations = NEXT93_EFFECTS if particles else EFFECTS
    scripts = tuple(_effect_script(message, *effect) if effects else _battle_script(message)
                    for message, effect in zip(PRINT_IDS, animations))
    commit = (activate, active_type, addresses['script'], len(scripts[0]))
    co_use = bool(slot)
    refresh = addresses['try_selected'] + len(_try_selected(*commit, GBA_BASE, co_use=co_use)) if effects else 0
    if co_use:
        magic = MAGIC_CRYSTAL_CO_USE
    elif allow_stock:
        magic = MAGIC_STOCK_AFTER_CRYSTAL
    else:
        magic = MAGIC_NEXT93 if particles else MAGIC_NEXT92 if icons else MAGIC_NEXT91 if effects else MAGIC
    art = _owned_crystal_art(rom, addresses, candidate) if icons else {
        'menu_art': _menu_art(candidate, addresses['descriptor'], addresses['stellar_descriptor']),
        'descriptor': struct.pack('<IHH', addresses['descriptor'] + 8, 1024, 0x2345) + _crystal_art(rom),
        'stellar_descriptor': (struct.pack('<IHH', addresses['stellar_descriptor'] + 8, 1024, 0x2345)
                               + _crystal_art(rom, stellar=True)),
    }
    blocked = active_type if allow_stock else used
    eligible = _eligible(candidate)
    if co_use:
        eligible = _eligible_after_stock(candidate, slot) + STOCK_DIRECTORY.pack(*(at[name] for name in STOCK_PARTS))
    programs = {
        'chooser': _chooser(blocked) + magic + API.pack(*api) + DIRECTORY.pack(*(at[name] for name in PARTS)),
        'fallback': _fallback(addresses['eligible']),
        'turn': _turn(addresses['try_selected'], blocked, addresses.get('record_mega', STOCK_MEGA)),
        'max': _old_turn(blocked, stock=addresses.get('record_max')),
        'script_mega': _old_turn(blocked, mega=True, stock=addresses.get('record_mega')),
        'z_commit': _z_continuation(addresses['z_check'], commit=True),
        'z_move': _z_continuation(addresses['z_check'], commit=False),
        'message': _message(addresses['texts']),
        'eligible': eligible,
        'try_selected': _try_selected(*commit, refresh, co_use=co_use) + (_refresh_form() if effects else b''),
        'z_check': _z_check(blocked),
        **art,
        'script': b''.join(scripts),
        'texts': b''.join(TEXTS),
    }
    if allow_stock:
        programs['ultra'] = _ultra_target(used)
    if co_use:
        mark = addresses['mark_stock']
        programs.update(mark_stock=_mark_stock(slot), record_mega=_record_mega(mark),
                        record_max=_record_max(mark), record_z=_record_z(mark))
    return programs


def _hook(at):
    return struct.pack('<HHI', 0x4B00, 0x4718, GBA_BASE + at + 1)


def authorize(rom):
    sites = BEFORE | ULTRA_SITES | {Z_ACTIVATED: Z_ACTIVATED_BEFORE}
    if rom.sha256 != VERIFIED_SHA256 or any(rom.source[site:site + len(raw)] != raw for site, raw in sites.items()):
        raise RomError('Terastallization requires the verified native battle selection and action paths')
    for site, raw in sites.items():
        if not rom._writable(site, site + len(raw)):
            rom.authorize(site, site + len(raw), 'Native Terastallization selection and activation')
    native_terastal_effects.authorize(rom)


def _owner(rom):
    if all(rom.read(site, 8) == raw for site, raw in BEFORE.items()):
        if (native_terastal_effects.owner(rom) is not None
                or any(rom.read(site, len(raw)) != raw for site, raw in ULTRA_SITES.items())
                or rom.read(Z_ACTIVATED, 4) != Z_ACTIVATED_BEFORE):
            raise RomError('Crystal battle hooks have no Terastallization selection owner')
        return None
    at = {name: rom.pointer(site + 4) - 1 for site, (name, _) in SITES.items()}
    offset = at['chooser'] + len(_chooser(0))
    magic = rom.read(offset, len(MAGIC))
    if magic not in (MAGIC, MAGIC_NEXT91, MAGIC_NEXT92, MAGIC_NEXT93, MAGIC_STOCK_AFTER_CRYSTAL, MAGIC_CRYSTAL_CO_USE):
        raise RomError('Terastallization selection directory differs')
    co_use = magic == MAGIC_CRYSTAL_CO_USE
    allow_stock = magic == MAGIC_STOCK_AFTER_CRYSTAL or co_use
    particles = magic == MAGIC_NEXT93 or allow_stock
    offset += len(MAGIC)
    api = API.unpack(rom.read(offset, API.size))
    if (native_terastal_effects.owner(rom, api[2]) is not None) != particles:
        raise RomError('Terastallization selection and particle launcher use different versions')
    at.update(zip(PARTS, DIRECTORY.unpack(rom.read(offset + API.size, DIRECTORY.size))))
    if allow_stock:
        at['ultra'] = _bl_target(ULTRA_MENU, rom.read(ULTRA_MENU, 4))
    slot = _party_slot(rom) if co_use else 0
    if co_use:
        start = at['eligible'] + len(_eligible_after_stock(api[0], slot))
        at.update(zip(STOCK_PARTS, STOCK_DIRECTORY.unpack(rom.read(start, STOCK_DIRECTORY.size))))
    programs = _programs(rom, at, api, effects=magic != MAGIC,
                         icons=magic == MAGIC_NEXT92 or particles, particles=particles, allow_stock=allow_stock, slot=slot)
    for name, raw in programs.items():
        start = at[name]
        if start & 3 or (start, start + len(raw)) not in rom.allocations or rom.read(start, len(raw)) != raw:
            raise RomError(f'Terastallization {name} allocation differs')
    for site, (name, _) in SITES.items():
        if rom.read(site, 8) != _hook(at[name]):
            raise RomError(f'Terastallization {name} hook differs')
    for site, before in ULTRA_SITES.items():
        expected = _bl(site, at['ultra']) if allow_stock else before
        if rom.read(site, len(before)) != expected:
            raise RomError(f'Terastallization Ultra Burst hook differs at {site:#x}')
    expected = _bl(Z_ACTIVATED, at['record_z']) if co_use else Z_ACTIVATED_BEFORE
    if rom.read(Z_ACTIVATED, 4) != expected:
        raise RomError('Terastallization Z usage hook differs')
    return at, api


def _party_slot(rom):
    from . import native_terastal

    slot = native_terastal.routes(rom).get('slot')
    if not slot:
        raise RomError('Stock co-use requires the verified Terastallization party slot function')
    return slot


def selector_view(rom):
    """Provide existing Mega validators an exact view of the owned selector."""
    start, stop = CHOOSER, 0x1D6AE78
    result = bytearray(rom.read(start, stop - start))
    if _owner(rom):
        for site in (CHOOSER, BEFORE_MAX):
            result[site - start:site - start + 8] = BEFORE[site]
        result[ULTRA_MENU - start:ULTRA_MENU - start + 4] = ULTRA_SITES[ULTRA_MENU]
    return bytes(result)


def validate(project):
    try:
        _owner(project.rom)
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': 'Terastallization selection: ' + str(error)}]


def install(project, candidate, activate, active_type, used):
    rom = project.rom
    authorize(rom)
    if _owner(rom):
        raise RomError('Terastallization selection is already installed')
    api = candidate, activate, active_type, used
    if any(not GBA_BASE <= address < GBA_BASE + len(rom.data) for address in api):
        raise RomError('Terastallization battle API must use ROM addresses')
    with rom.transaction('Add Terastallization menu priority and battle activation'):
        names = [name for name, _ in SITES.values()] + list(PARTS)
        programs = _programs(rom, dict.fromkeys(names, 0), api)
        at = {name: _allocate_best(rom, len(raw), 0, len(rom.data)) for name, raw in
              sorted(programs.items(), key=lambda row: -len(row[1]))}
        programs = _programs(rom, at, api)
        for name, raw in programs.items():
            rom.write(at[name], raw)
        for site, (name, _) in SITES.items():
            rom.write(site, _hook(at[name]))
        _owner(rom)
    return {'hooks': {name: site for site, (name, _) in SITES.items()}, 'runtime': at,
            'allocated_bytes': sum(map(len, programs.values())), 'pending_mode': SELECT_TERA}


def install_next91_effects(project):
    rom = project.rom
    owner = _owner(rom)
    if not owner:
        raise RomError('The crystal effects require installed Terastallization')
    at, api = owner
    if rom.read(at['chooser'] + len(_chooser(0)), len(MAGIC)) != MAGIC:
        raise RomError('The crystal effects are already installed')
    with rom.transaction('Distinguish Terastal and Stellar battle presentation'):
        first = _programs(rom, at, api, effects=True)
        for name in ('try_selected', 'script'):
            at[name] = _allocate_best(rom, len(first[name]), 0, len(rom.data))
        programs = _programs(rom, at, api, effects=True)
        for name in ('chooser', 'try_selected', 'turn', 'script'):
            rom.write(at[name], programs[name])
        _owner(rom)
    return {'script': at['script'], 'bytes': len(programs['script']) + len(programs['try_selected']),
            'animations': [animation for _, animation in EFFECTS]}


def install_next92_icons(project):
    rom = project.rom
    owner = _owner(rom)
    if not owner:
        raise RomError('Crystal icons require installed Terastallization')
    at, api = owner
    if rom.read(at['chooser'] + len(_chooser(0)), len(MAGIC)) != MAGIC_NEXT91:
        raise RomError('Crystal icons require the next91 presentation')
    names = ('menu_art', 'descriptor', 'stellar_descriptor')
    previous = _programs(rom, at, api, effects=True)
    with rom.transaction('Give Terastal and Stellar independent battle menu sprites'):
        for name in names:
            rom.release(at[name], at[name] + len(previous[name]))
        first = _programs(rom, at, api, effects=True, icons=True)
        for name in sorted(names, key=lambda name: -len(first[name])):
            at[name] = _allocate_best(rom, len(first[name]), 0, len(rom.data))
        programs = _programs(rom, at, api, effects=True, icons=True)
        for name in ('chooser', *names):
            rom.write(at[name], programs[name])
        rom.write(MENU_ART, _hook(at['menu_art']))
        _owner(rom)
    return {'menu': at['menu_art'], 'descriptors': [at[name] for name in names[1:]],
            'tile_tags': CRYSTAL_TAGS, 'palette_tag': CRYSTAL_PALETTE_TAG,
            'bytes': sum(len(programs[name]) for name in names)}


def install_next93_effects(project):
    rom = project.rom
    authorize(rom)
    owner = _owner(rom)
    if not owner:
        raise RomError('Crystal particles require installed Terastallization')
    at, api = owner
    if rom.read(at['chooser'] + len(_chooser(0)), len(MAGIC)) != MAGIC_NEXT92:
        raise RomError('Crystal particles require the next92 presentation')
    with rom.transaction('Use in-place diamonds for Terastal and rising starlight for Stellar'):
        runtime = native_terastal_effects.install(rom, api[2])
        programs = _programs(rom, at, api, effects=True, icons=True, particles=True)
        for name in ('chooser', 'script'):
            rom.write(at[name], programs[name])
        _owner(rom)
    return {**runtime, 'script': at['script'], 'animations': native_terastal_effects.ANIMATIONS}


def allow_stock_after_crystal(project):
    rom = project.rom
    authorize(rom)
    owner = _owner(rom)
    if not owner:
        raise RomError('Stock co-use requires installed Terastallization')
    at, api = owner
    if rom.read(at['chooser'] + len(_chooser(0)), len(MAGIC)) != MAGIC_NEXT93:
        raise RomError('Stock co-use requires the current crystal presentation and original battle rules')
    with rom.transaction('Allow Mega, Z and Max on other party members after crystallization'):
        # Both native Ultra Burst calls must reach the shared side-wide guard.
        lower = max(ULTRA_SITES) + 4 - (1 << 22)
        upper = min(ULTRA_SITES) + 4 + (1 << 22)
        at['ultra'] = _allocate_best(rom, len(_ultra_target(api[3])), lower, upper)
        programs = _programs(rom, at, api, effects=True, icons=True, particles=True, allow_stock=True)
        for name, raw in programs.items():
            rom.write(at[name], raw)
        for site in ULTRA_SITES:
            rom.write(site, _bl(site, at['ultra']))
        _owner(rom)
    return {'ultra': at['ultra'], 'hooks': list(ULTRA_SITES)}


def allow_crystal_after_stock(project):
    rom = project.rom
    authorize(rom)
    owner = _owner(rom)
    if not owner:
        raise RomError('Stock co-use requires installed Terastallization')
    at, api = owner
    if rom.read(at['chooser'] + len(_chooser(0)), len(MAGIC)) != MAGIC_STOCK_AFTER_CRYSTAL:
        raise RomError('Stock co-use requires the installed crystal follow-up rules')
    slot = _party_slot(rom)
    options = dict(effects=True, icons=True, particles=True, allow_stock=True)
    old = _programs(rom, at, api, **options)
    with rom.transaction('Allow crystallization on other party members after Mega, Z or Max'):
        names = ('eligible', 'try_selected')
        for name in names:
            rom.release(at[name], at[name] + len(old[name]))
        at.update(dict.fromkeys(STOCK_PARTS, 0))
        programs = _programs(rom, at, api, **options, slot=slot)
        for name in sorted((*names, *STOCK_PARTS), key=lambda key: -len(programs[key])):
            lower, upper = (Z_ACTIVATED + 4 - (1 << 22), Z_ACTIVATED + 4 + (1 << 22)) if name == 'record_z' else (0, len(rom.data))
            at[name] = _allocate_best(rom, len(programs[name]), lower, upper)
        for name, raw in _programs(rom, at, api, **options, slot=slot).items():
            rom.write(at[name], raw)
        rom.write(Z_ACTIVATED, _bl(Z_ACTIVATED, at['record_z']))
        _owner(rom)
    return {name: at[name] for name in STOCK_PARTS}
