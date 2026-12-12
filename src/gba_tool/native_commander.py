"""Native double-battle Commander and form-specific Order Up."""

from hashlib import sha256
from pathlib import Path
import struct

from . import native_cud_chew, native_last_respects
from .ability_summary_text import matches_text
from .adapters import encode_text
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call, _jump


ABILITY, MOVE, HOST, COMMANDER = 354, 943, 1271, 1272
DROOPY, STRETCHY = 1320, 1321
PRIVATE_POSES = (0xFF00, 0xFF01)
ENTRY, CHOICE, ACCURACY = 0x1D45F9C, 0x3BF7C, 0x1D48D20
FAINT, CANT_SWITCH, SECONDARY = 0x1D77184, 0x1D7725C, 0x1D5A744
ACTION = 0x3D834
SWITCH_MENU = 0x3C28C
HOOKS = {
    ENTRY: bytes.fromhex('f2f791f801210590'),
    CHOICE: bytes.fromhex('0340002b26d00d48'),
    ACCURACY: bytes.fromhex('148800285ed1504e'),
    FAINT: bytes.fromhex('752ed509'),
    CANT_SWITCH: bytes.fromhex('b1cb0408'),
    SECONDARY: bytes.fromhex('2b4f39884a432b4b'),
    ACTION: bytes.fromhex('1149107880004018'),
    SWITCH_MENU: bytes.fromhex('4018016813480140'),
}
BATTLE, STATE, FORM_STATE = 0x02024218, 0x149, 0x14F
MONS, COUNT, FLAGS = 0x02024084, 0x0202406C, 0x02022FEC
ACTIVE, ATTACKER, TARGET = 0x02024064, 0x0202420B, 0x0202420C
CURSOR, CURRENT_MOVE, RESULT = 0x02024214, 0x020241EA, 0x0202427C
HIT_MARKER, SCRIPTING = 0x02024280, 0x02024474
ENTRY_PENDING, ACTIONS = 0x020242AC, 0x0202421C
HEALTHBOX_IDS, HEALTHBOX_HIDE, HEALTHBOX_SHOW = 0x03005D70, 0x08072985, 0x080729D1
HEALTHBOX_SHOW_SITE = HEALTHBOX_SHOW - GBA_BASE - 1
HEALTHBOX_BEFORE = bytes.fromhex('30b50006000e124d')
BATTLER_SPRITES, SPRITES = 0x020241E4, 0x02020630
BODY_DRAW_SITE = 0x38428
BODY_DRAW_BEFORE = bytes.fromhex('cef7f0faccf7a4f9')
BUILD_OAM, RUN_TEXT = 0x08006A0D, 0x08004779
TURN_ACTIONS, TURN_ORDER, TURN_INDEX = 0x0202407A, 0x0202407E, 0x02024082
ACTION_TABLE = 0x0831BC0C
MAGIC = b'CM354V1\0'
PARTY_MAGIC = b'CM354V2\0'
PAIR_MAGIC = b'CM354V3\0'
ORDER_MAGIC = b'CM354V4\0'
FORM_MAGIC = b'CM354V5\0'
SAVED_FORM_MAGIC = b'CM354V6\0'
HEALTHBOX_MAGIC = b'CM354V7\0'
BODY_DRAW_MAGIC = b'CM354V8\0'
PRIVATE_POSE_MAGIC = b'CM354V9\0'
PARTY_INDEXES, PLAYER_PARTY, ENEMY_PARTY = 0x0202406E, 0x020244EC, 0x02024744
GET_SIDE, GET_MON_DATA = 0x080A6A31, 0x0806A519
PARENTAL_HIT = 0x02024212
DESCRIPTION = '双打时进入同伴吃吼霸口中，提高其五项能力两级。'
MOVE_DESCRIPTION = '命中时，若受到发号施令影响，按米立龙姿势提高能力。'
ROW = bytes.fromhex('005010640a00000032000009')
ORDER_RULES = Path(__file__).resolve().parents[2] / 'references/ue56-upstream/src/battle_set_effect.c'
ORDER_SHA256 = 'c571522f7843b23cb3a3fcb57f19002741fdb8047883d19642747c66fad89089'


def state():
    # R0 = actor. Return its hidden/host flags in bits 0/4, plus the
    # backing byte address, original value and the actor's low mask.
    return _assemble([
        ('ldr', 1, BATTLE), ('h', 0x6809, 0x2900), ('b', 0, 'none'),
        ('ldr', 2, STATE), ('h', 0x1889, 0x780A, 0x2301, 0x4083),
        ('h', 0x40C2, 0x2011, 0x4010, 0x780A, 0x4770),
        ('label', 'none'), ('h', 0x2000, 0x4770),
    ])


def sprite(*, healthbox=False):
    # Native emits to gActiveBattler; preserve the caller's selection.
    hud = [
        ('ldr', 0, HEALTHBOX_IDS), ('h', 0x5D00, 0x2840), ('b', 2, 'done'),
        ('h', 0x2F00), ('b', 0, 'show'), ('ldr', 3, HEALTHBOX_HIDE), ('b', 14, 'hud'),
        ('label', 'show'), ('ldr', 3, HEALTHBOX_SHOW),
        ('label', 'hud'), ('bl', 'call'), ('label', 'done'),
    ] if healthbox else []
    return _assemble([
        ('h', 0xB5F0, 0x0004, 0x000F) if healthbox else ('h', 0xB570, 0x0004),
        ('ldr', 5, ACTIVE), ('h', 0x782E, 0x702C, 0x2000),
        *_call(0x08034415), ('h', 0x0020), *_call(0x0803F801),
        ('h', 0x702E), *hud, ('h', 0xBDF0 if healthbox else 0xBD70),
        ('label', 'call'), ('h', 0x4718),
    ])


def healthbox_show():
    # Menu return redraws the three-part healthbox even for a swallowed partner.
    return _assemble([
        ('h', 0xB401, 0x0600, 0x0E00), ('ldr', 1, BATTLE), ('h', 0x6809, 0x2900),
        ('b', 0, 'stock'), ('ldr', 2, STATE), ('h', 0x5C89, 0x0709, 0x0F09, 0x2900),
        ('b', 0, 'stock'), ('ldr', 2, HEALTHBOX_IDS),
        ('label', 'slot'), ('h', 0x0849), ('b', 3, 'next'), ('h', 0x7813, 0x4298),
        ('b', 0, 'hidden'), ('label', 'next'), ('h', 0x3201, 0x2900), ('b', 1, 'slot'),
        ('label', 'stock'), ('h', 0xBC01, 0xB530, 0x0600, 0x0E00),
        ('ldr', 5, SPRITES), ('ldr', 3, HEALTHBOX_SHOW+8), ('h', 0x4718),
        ('label', 'hidden'), ('h', 0xBC01), ('ldr', 3, HEALTHBOX_HIDE), ('h', 0x4718),
    ])


def body_draw():
    # Move animations can restore a target's sprite before the turn ends.
    # Assert Commander visibility after AnimateSprites and before BuildOamBuffer.
    return _assemble([
        ('h', 0xB570), ('ldr', 0, BATTLE), ('h', 0x6800, 0x2800), ('b', 0, 'draw'),
        ('ldr', 1, STATE), ('h', 0x5C44, 0x0724, 0x0F24), ('b', 0, 'draw'),
        ('ldr', 5, BATTLER_SPRITES), ('ldr', 6, SPRITES + 0x3E),
        ('label', 'slot'), ('h', 0x0864), ('b', 3, 'next'), ('h', 0x7828, 0x2840), ('b', 2, 'next'),
        ('h', 0x2144, 0x4348, 0x5C31, 0x2204, 0x4311, 0x5431),
        ('label', 'next'), ('h', 0x3501, 0x2C00), ('b', 1, 'slot'),
        ('label', 'draw'), *_call(BUILD_OAM), *_call(RUN_TEXT),
        ('h', 0xBC70, 0xBC08, 0x469E), *_jump(GBA_BASE + BODY_DRAW_SITE + len(BODY_DRAW_BEFORE) + 1),
        ('label', 'call'), ('h', 0x4718),
    ])


def _visibility_patch(target):
    return bytes.fromhex('004b1847') + struct.pack('<I', GBA_BASE + target + 1)


def pending_switch():
    # Ignore already-completed switches and the slot currently entering.
    return _assemble([
        ('ldr', 1, TURN_INDEX), ('h', 0x7809, 0x3101, 0x2904), ('b', 2, 'no'),
        ('ldr', 2, TURN_ORDER), ('label', 'slot'), ('h', 0x5C53, 0x4283), ('b', 0, 'action'),
        ('h', 0x3101, 0x2904), ('b', 3, 'slot'), ('b', 14, 'no'),
        ('label', 'action'), ('ldr', 2, TURN_ACTIONS), ('h', 0x5C50, 0x2802), ('b', 1, 'no'),
        ('h', 0x2001, 0x4770), ('label', 'no'), ('h', 0x2000, 0x4770),
    ])


def pair(mapper, pending):
    # Return (Tatsugiri, Dondozo) in r0/r1, or r0=255. The native mapper
    # covers the different party partitions for link and multi battles.
    return _assemble([
        ('h', 0xB5F0, 0x0004), ('ldr', 0, COUNT), ('h', 0x7800, 0x2804), ('b', 1, 'none'),
        ('ldr', 0, FLAGS), ('h', 0x6800, 0x2101, 0x4208), ('b', 0, 'none'),
        ('h', 0x2502, 0x4065, 0x2658, 0x0027, 0x4377, 0x436E),
        ('ldr', 3, MONS), ('h', 0x18F6, 0x18FF, 0x8838, 0x8831),
        ('ldr', 2, HOST), ('h', 0x4290), ('b', 1, 'actor_commander'),
        ('h', 0x0020, 0x002C, 0x0005, 0x003A, 0x0037, 0x0016, 0x0008, 0x8831),
        ('label', 'actor_commander'), ('ldr', 2, COMMANDER), ('h', 0x4290), ('b', 1, 'none'),
        ('ldr', 2, HOST), ('h', 0x4291), ('b', 1, 'none'),
        ('h', 0x0020, 0x8D3A, 0x2A00), ('b', 0, 'none'),
        ('h', 0x8D32, 0x2A00), ('b', 0, 'none'),
        *_call(0x09D5B0A5), ('h', 0x2800), ('b', 0, 'none'),
        ('h', 0x0028), *_call(0x09D5B0A5), ('h', 0x2800), ('b', 0, 'none'),
        ('h', 0x0020), ('ldr', 1, ABILITY), *_call(0x09D497B9), ('h', 0x2800), ('b', 0, 'none'),
        ('h', 0x0020), *_call(mapper), ('h', 0x0006, 0x0028), *_call(mapper),
        ('h', 0x42B0), ('b', 1, 'none'),
        ('h', 0x0020), *_call(pending), ('h', 0x2800), ('b', 1, 'none'),
        ('h', 0x0028), *_call(pending), ('h', 0x2800), ('b', 1, 'none'),
        ('h', 0x0020, 0x0029, 0xBDF0),
        ('label', 'none'), ('h', 0x20FF, 0xBDF0), ('label', 'call'), ('h', 0x4718),
    ])


def pending_with_party(pending):
    # The pair checks the candidate Commander (r4) before checking the host.
    # Return the same rejection value as a pending switch if the physical
    # party member has only acquired the species and ability via Transform.
    return _assemble([
        ('h', 0x42A0), ('b', 1, 'pending'), ('h', 0xB520, 0x0041), ('ldr', 2, PARTY_INDEXES),
        ('h', 0x5A55, 0x2D06), ('b', 2, 'blocked'), *_call(GET_SIDE), ('h', 0x2800),
        ('b', 1, 'enemy'), ('ldr', 2, PLAYER_PARTY), ('b', 14, 'party'),
        ('label', 'enemy'), ('ldr', 2, ENEMY_PARTY),
        ('label', 'party'), ('h', 0x2064, 0x4345, 0x1950, 0x210B, 0x2200), *_call(GET_MON_DATA),
        ('ldr', 1, COMMANDER), ('h', 0x4288), ('b', 1, 'blocked'),
        ('h', 0x0020, 0xBC20, 0xBC08, 0x469E),
        ('label', 'pending'), ('ldr', 3, pending | 1), ('h', 0x4718),
        ('label', 'blocked'), ('h', 0x2001, 0xBD20), ('label', 'call'), ('h', 0x4718),
    ])


# The final two literals in the existing pair are its two pending calls.
FIRST_PENDING_LITERAL = len(pair(0, 0)) - 8


def party_species():
    # Input is a battler slot. Use the permanent party record, including
    # after Transform changes the apparent BattleMon species.
    return _assemble([
        ('h', 0xB510, 0x0041), ('ldr', 2, PARTY_INDEXES),
        ('h', 0x5A54, 0x2C06), ('b', 2, 'invalid'), *_call(GET_SIDE), ('h', 0x2800),
        ('b', 1, 'enemy'), ('ldr', 2, PLAYER_PARTY), ('b', 14, 'party'),
        ('label', 'enemy'), ('ldr', 2, ENEMY_PARTY),
        ('label', 'party'), ('h', 0x2064, 0x4360, 0x1880, 0x210B, 0x2200),
        *_call(GET_MON_DATA), ('h', 0xBD10),
        ('label', 'invalid'), ('h', 0x2000, 0xBD10), ('label', 'call'), ('h', 0x4718),
    ])


def saved_party_species(tag, pose_ids=(DROOPY, STRETCHY)):
    # Return a private value only to form_identity. That resolver consumes
    # it as a full word before any caller sees a real species or pose.
    return _assemble([
        ('h', 0xB510, 0x0041), ('ldr', 2, PARTY_INDEXES),
        ('h', 0x5A54, 0x2C06), ('b', 2, 'invalid'), *_call(GET_SIDE), ('h', 0x2800),
        ('b', 1, 'enemy'), ('ldr', 2, PLAYER_PARTY), ('b', 14, 'party'),
        ('label', 'enemy'), ('ldr', 2, ENEMY_PARTY),
        ('label', 'party'), ('h', 0x2064, 0x4360, 0x1884, 0x0020),
        *_call(tag), ('h', 0x2800), ('b', 0, 'stock'),
        ('ldr', 1, pose_ids[0] - 1), ('h', 0x1840, 0xBD10),
        ('label', 'stock'), ('h', 0x0020, 0x210B, 0x2200), *_call(GET_MON_DATA), ('h', 0xBD10),
        ('label', 'invalid'), ('h', 0x2000, 0xBD10), ('label', 'call'), ('h', 0x4718),
    ])


def form_identity(party, pose_ids=(DROOPY, STRETCHY)):
    # Pairing uses the actual party species. Return its base identity in r0
    # and the corresponding Order Up stat index in r1.
    return _assemble([
        ('h', 0xB500), *_call(party), ('h', 0x2100), ('ldr', 2, pose_ids[0]),
        ('h', 0x4290), ('b', 0, 'droopy'), ('ldr', 2, pose_ids[1]), ('h', 0x4290),
        ('b', 1, 'done'), ('h', 0x2102), ('b', 14, 'base'),
        ('label', 'droopy'), ('h', 0x2101), ('label', 'base'), ('ldr', 0, COMMANDER),
        ('label', 'done'), ('h', 0xBD00), ('label', 'call'), ('h', 0x4718),
    ])


FORM_PARTY_LITERAL = len(form_identity(0))-16


def bound_sprite(identity, native_sprite):
    # trigger keeps the bound host in r5 and gives the source in r0. Snapshot
    # the source form on the host before hiding the source through its controller.
    return _assemble([
        ('h', 0xB550, 0x0004), *_call(identity), ('ldr', 2, BATTLE), ('h', 0x6812),
        ('ldr', 3, FORM_STATE), ('h', 0x18D2, 0x7813, 0x0068, 0x2603, 0x4086, 0x43B3),
        ('h', 0x4081, 0x430B, 0x7013, 0x0020, 0x2101), *_call(native_sprite),
        ('h', 0xBD50), ('label', 'call'), ('h', 0x4718),
    ])


def pair_from_party(mapper, pending, species):
    # Arrange the actual Tatsugiri in r4 and the actual Dondozo in r5.
    # The ability itself still comes from the active, effective battler.
    return _assemble([
        ('h', 0xB5F0, 0x0004, 0x2C03), ('b', 8, 'none'),
        ('ldr', 0, COUNT), ('h', 0x7800, 0x2804), ('b', 1, 'none'),
        ('ldr', 0, FLAGS), ('h', 0x6800, 0x2101, 0x4208), ('b', 0, 'none'),
        ('h', 0x2502, 0x4065, 0x0020), *_call(0x09D5B0A5), ('h', 0x2800), ('b', 0, 'none'),
        ('h', 0x0028), *_call(0x09D5B0A5), ('h', 0x2800), ('b', 0, 'none'),
        ('h', 0x0020), *_call(species), ('h', 0x0006, 0x0028), *_call(species), ('h', 0x0007),
        ('ldr', 0, HOST), ('h', 0x4286), ('b', 1, 'roles'),
        ('h', 0x0020, 0x002C, 0x0005, 0x0030, 0x003E, 0x0007),
        ('label', 'roles'), ('ldr', 0, COMMANDER), ('h', 0x4286), ('b', 1, 'none'),
        ('ldr', 0, HOST), ('h', 0x4287), ('b', 1, 'none'),
        ('h', 0x0020), ('ldr', 1, ABILITY), *_call(0x09D497B9), ('h', 0x2800), ('b', 0, 'none'),
        ('h', 0x0020), *_call(mapper), ('h', 0x0006, 0x0028), *_call(mapper),
        ('h', 0x42B0), ('b', 1, 'none'),
        ('h', 0x0020), *_call(pending), ('h', 0x2800), ('b', 1, 'none'),
        ('h', 0x0028), *_call(pending), ('h', 0x2800), ('b', 1, 'none'),
        ('h', 0x0020, 0x0029, 0xBDF0),
        ('label', 'none'), ('h', 0x20FF, 0xBDF0), ('label', 'call'), ('h', 0x4718),
    ])


# The two party lookup literals precede nine remaining pair literals.
FIRST_SPECIES_LITERAL = len(pair_from_party(0, 0, 0)) - 44


def _fit_previous_owner(payload, previous):
    if len(payload) > len(previous):
        raise RomError('Commander identity runtime exceeds its established allocation')
    return payload.ljust(len(previous), b'\xff')


def trigger(check_pair, state_at, sprite_at, script):
    return _assemble([
        ('h', 0xB5F0), *_call(check_pair), ('h', 0x28FF), ('b', 0, 'no'),
        ('h', 0x0004, 0x000D, 0x0028), *_call(state_at), ('h', 0x2800), ('b', 1, 'no'),
        ('h', 0x2900), ('b', 0, 'no'), ('h', 0x0016, 0x000F, 0x0020), *_call(state_at),
        ('h', 0x2800), ('b', 1, 'no'), ('h', 0x431E, 0x2310, 0x40AB, 0x431E, 0x703E),
        ('h', 0x0020, 0x2101), *_call(sprite_at),
        ('ldr', 2, SCRIPTING), ('h', 0x75D5), ('ldr', 0, script), *_call(0x09D4B074),
        ('h', 0x2001, 0xBDF0), ('label', 'no'), ('h', 0x2000, 0xBDF0),
        ('label', 'call'), ('h', 0x4718),
    ])


TRIGGER_SPRITE_LITERAL = len(trigger(0, 0, 0, 0))-16


def entry(trigger_at):
    # Native ABILITYEFFECT_ON_SWITCHIN only. Original pending bit and override
    # ability argument still retain their vanilla ownership.
    return _assemble([
        ('h', 0x9B07, 0x2B18), ('b', 1, 'old'), ('h', 0x2E00), ('b', 1, 'old'),
        ('ldr', 3, ENTRY_PENDING), ('h', 0x00BA, 0x189B, 0x789B, 0x09DB), ('b', 0, 'old'),
        ('h', 0xB40F, 0x0038), *_call(trigger_at), ('h', 0x2800, 0xBC0F), ('b', 0, 'old'),
        *_jump(0x09D48549),
        ('label', 'old'), ('h', 0x0038), *_call(0x09D380C3), ('h', 0x2101, 0x9005),
        *_jump(0x09D45FA5), ('label', 'call'), ('h', 0x4718),
    ])


def choice(state_at):
    return _assemble([
        ('h', 0xB40F, 0x0010), *_call(state_at), ('h', 0x2101, 0x4208, 0xBC0F), ('b', 1, 'skip'),
        ('h', 0x2001, 0x4090, 0x4003, 0x2B00), ('b', 0, 'choose'),
        ('label', 'skip'), ('ldr', 0, ACTIONS), *_jump(0x0803BF85),
        ('label', 'choose'), *_jump(0x0803BFD1), ('label', 'call'), ('h', 0x4718),
    ])


def action(state_at):
    # The turn callback receives a sorted action. Route hidden battlers to the
    # native absent-battler callback. Also stop a host switch from a stale menu.
    return _assemble([
        ('h', 0xB404, 0x7821), ('ldr', 2, COUNT), ('h', 0x7812, 0x4291), ('b', 2, 'old'),
        ('ldr', 0, TURN_ORDER), ('h', 0x5C40), *_call(state_at),
        ('h', 0x2101, 0x4208), ('b', 1, 'hidden'),
        ('h', 0x2110, 0x4208), ('b', 0, 'old'),
        ('h', 0x9A00, 0x7810, 0x2802), ('b', 0, 'skip'), ('b', 14, 'old'),
        ('label', 'hidden'), ('h', 0x9A00, 0x7810, 0x2803), ('b', 2, 'old'),
        ('label', 'skip'), ('h', 0xBC04, 0x200D), ('b', 14, 'dispatch'),
        ('label', 'old'), ('h', 0xBC04, 0x7810),
        ('label', 'dispatch'), ('ldr', 1, ACTION_TABLE), ('h', 0x0080, 0x1840),
        *_jump(0x0803D83D), ('label', 'call'), ('h', 0x4718),
    ])


def switch_menu(state_at):
    # Invoke the ordinary inability-to-switch party menu path. The turn
    # dispatch also guards commands already accepted before the binding.
    return _assemble([
        ('h', 0xB40F, 0x0010), *_call(state_at), ('h', 0x2800, 0xBC0F), ('b', 1, 'blocked'),
        ('h', 0x1840, 0x6801), ('ldr', 0, 0x0400E000), ('h', 0x4001), *_jump(0x0803C295),
        ('label', 'blocked'), *_jump(0x0803C2B9), ('label', 'call'), ('h', 0x4718),
    ])


def accuracy(state_at):
    return _assemble([
        ('h', 0xB40F), ('ldr', 0, TARGET), ('h', 0x7800), *_call(state_at),
        ('h', 0x2101, 0x4208), ('b', 0, 'old'),
        ('ldr', 0, CURRENT_MOVE), ('h', 0x8800, 0x2890), ('b', 0, 'old'),
        ('ldr', 0, RESULT), ('h', 0x7801, 0x2201, 0x4311, 0x7001, 0xBC0F),
        ('h', 0x9A03, 0x602A), *_jump(0x09D48E5B),
        ('label', 'old'), ('h', 0xBC0F, 0x8814, 0x2800), ('b', 1, 'other'),
        ('ldr', 6, BATTLE), *_jump(0x09D48D29),
        ('label', 'other'), *_jump(0x09D48DE5), ('label', 'call'), ('h', 0x4718),
    ])


def faint(state_at, sprite_at):
    # Run the ordinary faint command first, including the existing Last
    # Respects hook. New faint bits identify exactly the battlers to clear.
    return _assemble([
        ('h', 0xB5F0), ('ldr', 6, HIT_MARKER), ('h', 0x6834), *_call(0x09D52E75),
        ('h', 0x6830, 0x43A0, 0x0F05, 0x2400),
        ('label', 'slot'), ('h', 0x2601, 0x40A6, 0x4235), ('b', 0, 'next'),
        ('h', 0x0020), *_call(state_at), ('h', 0x2800), ('b', 0, 'next'),
        ('h', 0x000F, 0x439A, 0x2110, 0x4208), ('b', 0, 'clear'),
        ('h', 0x011B, 0x439A, 0x2002, 0x4060, 0x2101, 0x4081, 0x420A), ('b', 0, 'clear'),
        ('h', 0x438A, 0x703A), *_call(0x09D5B0A5), ('h', 0x2800), ('b', 0, 'next'),
        ('h', 0x2002, 0x4060, 0x2100), *_call(sprite_at), ('b', 14, 'next'),
        ('label', 'clear'), ('h', 0x703A), ('label', 'next'), ('h', 0x3401, 0x2C04),
        ('b', 3, 'slot'), ('h', 0xBDF0), ('label', 'call'), ('h', 0x4718),
    ])


def cant_switch(state_at):
    return _assemble([
        ('h', 0xB510), ('ldr', 4, CURSOR), ('h', 0x6820, 0x7840, 0x217F, 0x4008),
        *_call(0x09D4AFA9), *_call(state_at), ('h', 0x2800), ('b', 0, 'old'),
        ('h', 0x6820, 0x3002), *_call(0x09D3806B), ('h', 0x6020, 0xBD10),
        ('label', 'old'), *_call(0x0804CBB1), ('h', 0xBD10), ('label', 'call'), ('h', 0x4718),
    ])


def secondary(state_at, move_table, order_script):
    # The ordinary hit script's seteffectwithchance already rejected failures
    # when it reaches this branch. Queue the native +Atk stat command before
    # normal faint resolution so a knockout still raises the user's Attack.
    return _assemble([
        ('ldr', 7, CURRENT_MOVE), ('h', 0x8839), ('ldr', 0, MOVE), ('h', 0x4281), ('b', 1, 'old'),
        ('ldr', 0, ATTACKER), ('h', 0x7800), *_call(state_at), ('h', 0x2110, 0x4208), ('b', 0, 'old'),
        ('ldr', 3, CURSOR), ('h', 0x6818, 0x3001, 0x6018),
        ('ldr', 0, order_script), *_call(0x09D4B03D), *_jump(0x09D5A7CB),
        ('label', 'old'), ('h', 0x8839, 0x220C, 0x434A), ('ldr', 3, move_table),
        *_jump(0x09D5A74D), ('label', 'call'), ('h', 0x4718),
    ])


SECONDARY_STATE_LITERAL = len(secondary(0, 0, 0)) - 28


def order_up_host(state_at):
    # The original move-end code repeats Parental Bond only if the target
    # survives. Queue the stat change on the final hit, including a first-hit KO.
    return _assemble([
        ('h', 0xB500), *_call(state_at), ('h', 0x2110, 0x4208), ('b', 0, 'return'),
        ('ldr', 1, TARGET), ('h', 0x780A | ((PARENTAL_HIT - TARGET) << 6), 0x2A02), ('b', 1, 'return'),
        ('h', 0x780A, 0x2158, 0x434A), ('ldr', 1, MONS), ('h', 0x1852, 0x8D12, 0x2A00),
        ('b', 0, 'return'), ('h', 0x2000), ('label', 'return'), ('h', 0xBD00),
        ('label', 'call'), ('h', 0x4718),
    ])


def order_up_form(order_guard):
    # A still-bound host retains this value even if the original source is no
    # longer active. The native Parental Bond/first-hit KO guard still runs first.
    return _assemble([
        ('h', 0xB510, 0x0004), *_call(order_guard), ('h', 0x2110, 0x4208), ('b', 0, 'done'),
        ('ldr', 2, BATTLE), ('h', 0x6812), ('ldr', 1, FORM_STATE), ('h', 0x1852, 0x7812),
        ('h', 0x0061, 0x40CA, 0x2103, 0x400A, 0x2A03), ('b', 1, 'stat'), ('h', 0x2200),
        ('label', 'stat'), ('h', 0x3211), ('ldr', 1, SCRIPTING), ('h', 0x768A),
        ('label', 'done'), ('h', 0xBD10), ('label', 'call'), ('h', 0x4718),
    ])


FORM_ORDER_GUARD_LITERAL = len(order_up_form(0))-16
ORDER_STAT_COMMAND = 6  # Skip the original script's fixed Attack-stat assignment.


def boosts(address, changes=(0x21, 0x22, 0x23, 0x24, 0x25), selector=10, end=0x3F):
    script = bytearray()
    for change in changes:
        script.extend(struct.pack('<BIB', 0x2E, SCRIPTING + 0x1A, change))
        finish = address + len(script) + 11
        script.extend(struct.pack('<BBIBI', 0x89, selector, finish, 0x41, 0x09D06DF4))
    script.append(end)
    return bytes(script)


PARTS = ('state', 'sprite', 'pending', 'pair', 'trigger', 'entry', 'choice', 'action', 'switch_menu',
         'accuracy', 'faint', 'cant_switch', 'secondary', 'boosts', 'order_script', 'ability_text', 'move_text')
TARGETS = {ENTRY: 'entry', CHOICE: 'choice', ACTION: 'action', ACCURACY: 'accuracy', FAINT: 'faint',
           CANT_SWITCH: 'cant_switch', SECONDARY: 'secondary', SWITCH_MENU: 'switch_menu'}
DIRECTORY = struct.Struct(f'<{len(PARTS)}I')


def programs(addrs, mapper, move_table, *, check_party=False, both_party=False, final_hit=False,
             forms=False, saved_tag=None, healthbox=False, guard_body=False, private_poses=False):
    at = {key: GBA_BASE + off for key, off in addrs.items()}
    pose_ids = PRIVATE_POSES if private_poses else (DROOPY, STRETCHY)
    result = {
        'state': state(), 'sprite': sprite(healthbox=healthbox), 'pending': pending_switch(),
        'pair': pair(mapper, at['party_guard'] if check_party else at['pending']),
        'trigger': trigger(at['pair'], at['state'], at['bound_sprite'] if forms else at['sprite'], at['boosts']),
        'entry': entry(at['trigger']), 'choice': choice(at['state']), 'action': action(at['state']),
        'switch_menu': switch_menu(at['state']),
        'accuracy': accuracy(at['state']), 'faint': faint(at['state'], at['sprite']),
        'cant_switch': cant_switch(at['state']),
        'secondary': secondary(at['order_up_form'] if forms else at['order_up_host'] if final_hit else at['state'],
                               move_table, at['order_script'] + (ORDER_STAT_COMMAND if forms else 0)),
        'boosts': boosts(at['boosts']),
        'order_script': boosts(at['order_script'], (0x11,), 1, 0x3C),
        'ability_text': encode_text(DESCRIPTION), 'move_text': encode_text(MOVE_DESCRIPTION),
    }
    version = (PRIVATE_POSE_MAGIC if private_poses else BODY_DRAW_MAGIC if guard_body else HEALTHBOX_MAGIC if healthbox else
               SAVED_FORM_MAGIC if saved_tag is not None else FORM_MAGIC if forms else ORDER_MAGIC if final_hit else
               PAIR_MAGIC if both_party else PARTY_MAGIC if check_party else MAGIC)
    result['entry'] += version + DIRECTORY.pack(*(at[part] for part in PARTS))
    if check_party:
        result['party_guard'] = pending_with_party(at['pending'])
    if both_party:
        actual_pair = pair_from_party(mapper, at['pending'], at['form_identity'] if forms else at['party_guard'])
        result['pair'] = _fit_previous_owner(actual_pair, result['pair'])
        result['party_guard'] = _fit_previous_owner(party_species(), result['party_guard'])
    if final_hit:
        result['order_up_host'] = order_up_host(at['state'])
    if forms:
        result['form_identity'] = form_identity(at['party_guard'], pose_ids)
        result['bound_sprite'] = bound_sprite(at['form_identity'], at['sprite'])
        result['order_up_form'] = order_up_form(at['order_up_host'])
    if saved_tag is not None:
        result['party_guard'] = saved_party_species(saved_tag, pose_ids)
    if healthbox:
        result['healthbox_show'] = healthbox_show()
    if guard_body:
        result['body_draw'] = body_draw()
    return result


def patch(site, target):
    if len(HOOKS[site]) == 4:
        return struct.pack('<I', GBA_BASE + target + 1)
    register = {ENTRY: 3, CHOICE: 0, ACTION: 1, ACCURACY: 4, SECONDARY: 7, SWITCH_MENU: 4}[site]
    return struct.pack('<HHI', 0x4800 | register << 8, 0x4700 | register << 3,
                       GBA_BASE + target + 1)


def authorize(rom):
    visibility = ((HEALTHBOX_SHOW_SITE, HEALTHBOX_BEFORE, 'Commander healthbox redraw gate'),
                  (BODY_DRAW_SITE, BODY_DRAW_BEFORE, 'Commander battler sprite draw gate'))
    if rom.sha256 != VERIFIED_SHA256 or any(
            rom.source[site:site + len(raw)] != raw
            for site, raw in (*HOOKS.items(), *((site, raw) for site, raw, _ in visibility))):
        raise RomError('Commander requires the verified native battle source')
    for site, raw in HOOKS.items():
        if not rom._writable(site, site + len(raw)):
            rom.authorize(site, site + len(raw), 'Commander native double-battle flow')
    for site, raw, label in visibility:
        if not rom._writable(site, site + len(raw)):
            rom.authorize(site, site + len(raw), label)


def dependencies(rom):
    if not native_cud_chew.approved_storage(rom):
        raise RomError('Commander requires the reviewed 0x14C battle heap')
    mapper = GBA_BASE + native_last_respects._owner(rom) + native_last_respects.MAPPER_OFFSET
    move_table = rom.pointer(0x1CC)
    if (rom.pointer(0x1D5A7F8) != move_table or rom.read(move_table + MOVE * 12, 12) != ROW):
        raise RomError('Order Up numeric move or shared move-table pointer differs')
    for start, end in ((0x34414, 0x34438), (0x1D45F94, ENTRY), (ENTRY + 8, 0x1D45FAA),
                       (0x1D47C0C, 0x1D47C10), (0x1D48E5A, 0x1D48E60),
                       (0x1D5A7CA, 0x1D5A7D2), (0x1D4B074, 0x1D4B088),
                       (0x1D06DF4, 0x1D06E04)):
        if rom.read(start, end-start) != rom.source[start:end]:
            raise RomError(f'Commander native dependency differs at {start:#x}')
    return mapper, GBA_BASE + move_table


def owner(rom):
    mapper, move_table = dependencies(rom)
    location = rom.pointer(ENTRY + 4) - 1
    cursor = location + len(entry(0))
    magic = rom.read(cursor, len(MAGIC))
    saved_versions = (SAVED_FORM_MAGIC, HEALTHBOX_MAGIC, BODY_DRAW_MAGIC, PRIVATE_POSE_MAGIC)
    if magic not in (MAGIC, PARTY_MAGIC, PAIR_MAGIC, ORDER_MAGIC, FORM_MAGIC, *saved_versions):
        raise RomError('Commander has no recognized runtime directory')
    check_party = magic != MAGIC
    both_party = magic in (PAIR_MAGIC, ORDER_MAGIC, FORM_MAGIC, *saved_versions)
    final_hit = magic in (ORDER_MAGIC, FORM_MAGIC, *saved_versions)
    forms = magic in (FORM_MAGIC, *saved_versions)
    saved_tag = _saved_form_tag(rom) if magic in saved_versions else None
    private_poses = magic == PRIVATE_POSE_MAGIC
    if private_poses and not DROOPY < struct.unpack('<I', rom.read(0x1D00210, 4))[0] <= PRIVATE_POSES[0]:
        raise RomError('Commander private pose values require a separate species range')
    healthbox = magic in (HEALTHBOX_MAGIC, BODY_DRAW_MAGIC, PRIVATE_POSE_MAGIC)
    guard_body = magic in (BODY_DRAW_MAGIC, PRIVATE_POSE_MAGIC)
    if healthbox:
        _healthbox_dependencies(rom)
    elif rom.read(HEALTHBOX_SHOW_SITE, len(HEALTHBOX_BEFORE)) != HEALTHBOX_BEFORE:
        raise RomError('Commander healthbox hook lacks its visibility runtime')
    if guard_body:
        _body_draw_dependencies(rom)
    elif rom.read(BODY_DRAW_SITE, len(BODY_DRAW_BEFORE)) != BODY_DRAW_BEFORE:
        raise RomError('Commander sprite draw hook lacks its visibility runtime')
    if check_party:
        _party_dependencies(rom)
    if both_party and rom.read(0x1D5B0A4, 0x34) != rom.source[0x1D5B0A4:0x1D5B0D8]:
        raise RomError('Commander active and living battler query differs')
    directory = DIRECTORY.unpack(rom.read(cursor + len(MAGIC), DIRECTORY.size))
    addresses = {part: ptr - GBA_BASE for part, ptr in zip(PARTS, directory)}
    if addresses['entry'] != location or len(set(directory)) != len(directory):
        raise RomError('Commander runtime addresses differ')
    if healthbox:
        show = rom.pointer(HEALTHBOX_SHOW_SITE + 4) - 1
        if rom.read(HEALTHBOX_SHOW_SITE, len(HEALTHBOX_BEFORE)) != _visibility_patch(show):
            raise RomError('Commander healthbox redraw hook differs')
        addresses['healthbox_show'] = show
    if guard_body:
        draw = rom.pointer(BODY_DRAW_SITE + 4) - 1
        if rom.read(BODY_DRAW_SITE, len(BODY_DRAW_BEFORE)) != _visibility_patch(draw):
            raise RomError('Commander battler sprite draw hook differs')
        addresses['body_draw'] = draw
    if check_party:
        pointer = FIRST_SPECIES_LITERAL if both_party else FIRST_PENDING_LITERAL
        addresses['party_guard'] = rom.pointer(addresses['pair'] + pointer) - 1
    if final_hit:
        _order_up_dependencies(rom)
        addresses['order_up_host'] = rom.pointer(addresses['secondary'] + SECONDARY_STATE_LITERAL) - 1
        if forms:
            _form_dependencies(rom, saved_tag=saved_tag)
            addresses['form_identity'] = addresses['party_guard']
            addresses['party_guard'] = rom.pointer(addresses['form_identity'] + FORM_PARTY_LITERAL) - 1
            addresses['bound_sprite'] = rom.pointer(addresses['trigger'] + TRIGGER_SPRITE_LITERAL) - 1
            addresses['order_up_form'] = addresses['order_up_host']
            addresses['order_up_host'] = rom.pointer(addresses['order_up_form'] + FORM_ORDER_GUARD_LITERAL) - 1
        if len(set(addresses.values())) != len(addresses):
            raise RomError('Commander Order Up runtime addresses overlap')
    for part, data in programs(addresses, mapper, move_table, check_party=check_party,
                               both_party=both_party, final_hit=final_hit, forms=forms,
                               saved_tag=saved_tag, healthbox=healthbox, guard_body=guard_body,
                               private_poses=private_poses).items():
        at = addresses[part]
        if (at & 3 or (at, at + len(data)) not in rom.allocations
                or (not matches_text(rom, at, data) if part == 'ability_text'
                    else rom.read(at, len(data)) != data)):
            raise RomError(f'Commander owned {part} differs')
    for site, part in TARGETS.items():
        expected = patch(site, addresses[part])
        if rom.read(site, len(expected)) != expected:
            raise RomError(f'Commander hook differs at {site:#x}')
    return addresses


def validate(project):
    rom = project.rom
    if all(rom.read(site, len(raw)) == raw for site, raw in HOOKS.items()):
        if (rom.read(HEALTHBOX_SHOW_SITE, len(HEALTHBOX_BEFORE)) == HEALTHBOX_BEFORE
                and rom.read(BODY_DRAW_SITE, len(BODY_DRAW_BEFORE)) == BODY_DRAW_BEFORE):
            return []
        return [{'severity': 'error', 'message': 'Commander visibility hook lacks Commander'}]
    try:
        addresses = owner(rom)
        count, = struct.unpack('<I', rom.read(0x1D00210, 4))
        marker = rom.read(addresses['entry'] + len(entry(0)), len(MAGIC))
        if count > DROOPY and marker == BODY_DRAW_MAGIC:
            raise RomError('Commander saved poses still overlap real species IDs')
        ability_desc = project.ability_addition.layout['descriptions'] + 4 * ABILITY
        move_desc = project.move_addition.offset('descriptions') + 4 * (MOVE - 1)
        if rom.pointer(ability_desc) != addresses['ability_text'] or rom.pointer(move_desc) != addresses['move_text']:
            raise RomError('Commander description owner differs')
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Commander: {error}'}]


def install(project):
    rom = project.rom
    authorize(rom)
    mapper, move_table = dependencies(rom)
    if (project.adapter.get_record('abilities', ABILITY)['name'].strip() != '发号施令'
            or project.adapter.get_record('moves', MOVE)['name'].strip() != '上菜'
            or not all(rom.read(site, len(raw)) == raw for site, raw in HOOKS.items())):
        raise RomError('Commander requires the original native hooks and allocated ability and move')
    _party_dependencies(rom)
    sizes = programs(dict.fromkeys((*PARTS, 'party_guard'), 0), mapper, move_table, check_party=True, both_party=True)
    with rom.transaction('Commander and Order Up with native battle controllers'):
        addresses = {part: _allocate_best(rom, len(sizes[part]), 0, len(rom.source))
                     for part in sorted(sizes, key=lambda part: -len(sizes[part]))}
        for part, data in programs(addresses, mapper, move_table, check_party=True, both_party=True).items():
            rom.write(addresses[part], data)
        for site, part in TARGETS.items():
            rom.write(site, patch(site, addresses[part]))
        rom.write_pointer(project.ability_addition.layout['descriptions'] + 4 * ABILITY, addresses['ability_text'])
        rom.write_pointer(project.move_addition.offset('descriptions') + 4 * (MOVE - 1), addresses['move_text'])
        if issues := validate(project):
            raise RomError(issues[0]['message'])
    return {'ability': ABILITY, 'move': MOVE, 'state_offset': STATE, 'addresses': addresses,
            'bytes': sum(map(len, sizes.values()))}


def _party_dependencies(rom):
    for start, end in ((0xA6A30, 0xA6A44), (0x6A518, 0x6A560)):
        if rom.read(start, end - start) != rom.source[start:end]:
            raise RomError(f'Commander original party dependency differs at {start:#x}')


def upgrade_party_guard(project):
    """Upgrade an installed Commander directory while retaining its native hooks."""
    rom = project.rom
    addresses = owner(rom)
    if rom.read(addresses['entry'] + len(entry(0)), len(MAGIC)) != MAGIC:
        raise RomError('Commander already checks the original party member')
    _party_dependencies(rom)
    mapper, move_table = dependencies(rom)
    new_size = len(pending_with_party(GBA_BASE + addresses['pending']))
    with rom.transaction('Require the real party Tatsugiri for Commander'):
        addresses['party_guard'] = _allocate_best(rom, new_size, 0, len(rom.data))
        payloads = programs(addresses, mapper, move_table, check_party=True)
        for part in ('entry', 'pair', 'party_guard'):
            rom.write(addresses[part], payloads[part])
        owner(rom)
    return {'party_guard': addresses['party_guard'], 'bytes_added': new_size}


def upgrade_pair_identity(project):
    """Check both actors' party species using the exact V2 allocations."""
    rom = project.rom
    addresses = owner(rom)
    if rom.read(addresses['entry'] + len(entry(0)), len(PARTY_MAGIC)) != PARTY_MAGIC:
        raise RomError('Commander paired identity upgrade requires the exact V2 directory')
    mapper, move_table = dependencies(rom)
    payloads = programs(addresses, mapper, move_table, check_party=True, both_party=True)
    with rom.transaction('Resolve Commander partners from both original party members'):
        for part in ('entry', 'pair', 'party_guard'):
            rom.write(addresses[part], payloads[part])
        owner(rom)
    return {'pair': addresses['pair'], 'party_guard': addresses['party_guard'], 'bytes_added': 0}


def _order_up_dependencies(rom):
    # Native first-strike initialization and the move-end repeat transition.
    for start, end in ((0x1D56B94, 0x1D56BA8), (0x1D56BB8, 0x1D56BBC),
                       (0x1D591B6, 0x1D59216), (0x1D59438, 0x1D5943C), (0x1D59460, 0x1D59468)):
        if rom.read(start, end - start) != rom.source[start:end]:
            raise RomError(f'Order Up native repeat dependency differs at {start:#x}')


def upgrade_order_up(project):
    """Raise a commanded host's Attack once after the last Parental Bond hit."""
    rom = project.rom
    addresses = owner(rom)
    if rom.read(addresses['entry'] + len(entry(0)), len(PAIR_MAGIC)) != PAIR_MAGIC:
        raise RomError('Order Up upgrade requires the exact Commander V3 directory')
    _order_up_dependencies(rom)
    mapper, move_table = dependencies(rom)
    new_size = len(order_up_host(GBA_BASE + addresses['state']))
    with rom.transaction('Apply Order Up once in the native Parental Bond strike sequence'):
        addresses['order_up_host'] = _allocate_best(rom, new_size, 0, len(rom.data))
        payloads = programs(addresses, mapper, move_table, check_party=True, both_party=True, final_hit=True)
        for part in ('entry', 'secondary', 'order_up_host'):
            rom.write(addresses[part], payloads[part])
        owner(rom)
    return {'order_up_host': addresses['order_up_host'], 'bytes_added': new_size}


def _saved_form_tag(rom):
    from . import native_tatsugiri_pose

    tag = native_tatsugiri_pose.routes(rom).get('tag')
    if tag is None:
        raise RomError('Commander saved poses require the exact permanent Tatsugiri tag reader')
    return tag


def _form_dependencies(rom, *, saved_tag=None):
    if native_cud_chew.storage_size(rom) <= FORM_STATE:
        raise RomError('Commander forms require the owned battle heap including their form byte')
    _resident_forms(rom, include_additional_ids=saved_tag is None)


def _resident_forms(rom, *, include_additional_ids=True):
    from .capacity import total_counts
    from .species_native_limits import LIMITS

    highest = STRETCHY if include_additional_ids else COMMANDER
    if (total_counts(rom)['species'] <= highest
            or any(struct.unpack('<I', rom.read(at, 4))[0] < highest for at in LIMITS)):
        raise RomError('Commander forms require actual persistent Droopy and Stretchy species IDs')
    stats, abilities, national = (rom.pointer(ref) for ref in (0x1BC, 0x1D73A50, 0x6D448))
    for start, row_size, rows in ((stats, 28, highest+1), (abilities, 6, highest+1), (national, 2, highest)):
        if not any(a == start and a+row_size*rows <= b for a, b in rom.allocations):
            raise RomError('Commander forms require complete owned species and national tables')
    for species in ((COMMANDER, DROOPY, STRETCHY) if include_additional_ids else (COMMANDER,)):
        if (rom.read(stats+28*species, 8) != bytes((68, 50, 60, 82, 120, 95, 16, 11))
                or rom.read(abilities+6*species, 6) != struct.pack('<3H', ABILITY, ABILITY, 114)
                or rom.read(national+2*(species-1), 2) != struct.pack('<H', 978)):
            raise RomError(f'Tatsugiri persistent form data differs for species {species}')


def upgrade_forms(project, *, saved_poses=False):
    """Enable real party form IDs and preserve the binding's stat on its host."""
    rom = project.rom
    addresses = owner(rom)
    if rom.read(addresses['entry'] + len(entry(0)), len(ORDER_MAGIC)) != ORDER_MAGIC:
        raise RomError('Commander forms require the exact V4 directory')
    saved_tag = _saved_form_tag(rom) if saved_poses else None
    _form_dependencies(rom, saved_tag=saved_tag)
    if sha256(ORDER_RULES.read_bytes()).hexdigest() != ORDER_SHA256:
        raise RomError('Pinned Order Up stat rules differ')
    mapper, move_table = dependencies(rom)
    new_parts = {'form_identity': len(form_identity(0)), 'bound_sprite': len(bound_sprite(0, 0)),
                 'order_up_form': len(order_up_form(0))}
    with rom.transaction('Keep the original Tatsugiri form on the commanded host'):
        previous_party = addresses['party_guard']
        if saved_poses:
            new_parts['party_guard'] = len(saved_party_species(saved_tag))
        for part, size in new_parts.items():
            addresses[part] = _allocate_best(rom, size, 0, len(rom.data))
        payloads = programs(addresses, mapper, move_table, check_party=True, both_party=True,
                            final_hit=True, forms=True, saved_tag=saved_tag)
        for part in ('entry', 'pair', 'trigger', 'secondary', *new_parts):
            rom.write(addresses[part], payloads[part])
        owner(rom)
        if saved_poses and all(struct.pack('<I', GBA_BASE + previous_party + bit) not in rom.data for bit in (0, 1)):
            rom.release(previous_party, previous_party + len(pending_with_party(0)))
    return {'forms': (COMMANDER, DROOPY, STRETCHY), 'form_offset': FORM_STATE, 'bytes_added': sum(new_parts.values())}


def _healthbox_dependencies(rom):
    for start, end in ((0x72984, HEALTHBOX_SHOW_SITE),
                       (HEALTHBOX_SHOW_SITE + len(HEALTHBOX_BEFORE), 0x72A24),
                       (0x59714, 0x59720), (0x59740, 0x59744)):
        if rom.read(start, end-start) != rom.source[start:end]:
            raise RomError('Commander requires the native healthbox visibility and battler index')


def fix_visibility(project):
    """Pair the managed healthbox with the controller's existing body visibility."""
    rom = project.rom
    authorize(rom)
    addresses = owner(rom)
    marker = addresses['entry'] + len(entry(0))
    if rom.read(marker, len(SAVED_FORM_MAGIC)) != SAVED_FORM_MAGIC:
        raise RomError('Commander healthbox update requires the original saved-pose runtime')
    _healthbox_dependencies(rom)
    mapper, move_table = dependencies(rom)
    original, payload = addresses['sprite'], sprite(healthbox=True)
    with rom.transaction('Hide the healthbox while Commander is bound'):
        addresses['sprite'] = _allocate_best(rom, len(payload), 0, len(rom.data))
        addresses['healthbox_show'] = _allocate_best(rom, len(healthbox_show()), 0, len(rom.data))
        owned = programs(addresses, mapper, move_table, check_party=True, both_party=True,
                         final_hit=True, forms=True, saved_tag=_saved_form_tag(rom), healthbox=True)
        for part in ('sprite', 'entry', 'bound_sprite', 'faint', 'healthbox_show'):
            rom.write(addresses[part], owned[part])
        rom.write(HEALTHBOX_SHOW_SITE, _visibility_patch(addresses['healthbox_show']))
        owner(rom)
        if all(struct.pack('<I', GBA_BASE + original + bit) not in rom.data for bit in (0, 1)):
            rom.release(original, original + len(sprite()))
    return {'sprite': addresses['sprite'], 'redraw_gate': addresses['healthbox_show'],
            'bytes_added': len(payload) + len(healthbox_show()), 'healthbox_visible_when_released': True}


def _body_draw_dependencies(rom):
    for start, end in ((0x38420, BODY_DRAW_SITE), (BODY_DRAW_SITE + len(BODY_DRAW_BEFORE), 0x38438)):
        if rom.read(start, end-start) != rom.source[start:end]:
            raise RomError('Commander requires the native battle draw callback')


def fix_sprite_redraw(project):
    """Keep swallowed sprites out of the battle's OAM buffer."""
    rom = project.rom
    authorize(rom)
    addresses = owner(rom)
    marker = addresses['entry'] + len(entry(0))
    if rom.read(marker, len(HEALTHBOX_MAGIC)) != HEALTHBOX_MAGIC:
        raise RomError('Commander sprite redraw update requires the healthbox runtime')
    _body_draw_dependencies(rom)
    payload = body_draw()
    with rom.transaction('Hide swallowed Commander sprites during battle redraw'):
        draw = _allocate_best(rom, len(payload), 0, len(rom.data))
        rom.write(draw, payload)
        rom.write(BODY_DRAW_SITE, _visibility_patch(draw))
        rom.write(marker, BODY_DRAW_MAGIC)
        owner(rom)
    return {'body_draw': draw, 'site': BODY_DRAW_SITE, 'bytes_added': len(payload)}


def relocate_saved_pose_ids(project):
    """Separate the saved-pose branch tokens from next103's real species."""
    rom = project.rom
    count, = struct.unpack('<I', rom.read(0x1D00210, 4))
    if not STRETCHY < count <= PRIVATE_POSES[0]:
        raise RomError('Commander token migration needs the grown species layout')
    addresses = owner(rom)
    marker = addresses['entry'] + len(entry(0))
    if rom.read(marker, len(BODY_DRAW_MAGIC)) != BODY_DRAW_MAGIC:
        raise RomError('Commander token migration requires the verified V8 runtime')
    payloads = {
        'form_identity': form_identity(GBA_BASE + addresses['party_guard'], PRIVATE_POSES),
        'party_guard': saved_party_species(_saved_form_tag(rom), PRIVATE_POSES),
    }
    with rom.transaction('Separate Commander pose values from native Mega species'):
        for key, payload in payloads.items():
            start = addresses[key]
            if (start, start + len(payload)) not in rom.allocations:
                raise RomError(f'Commander {key} changed its verified allocation size')
            rom.write(start, payload)
        rom.write(marker, PRIVATE_POSE_MAGIC)
        owner(rom)
    return {'previous_ids': [DROOPY, STRETCHY], 'private_tokens': list(PRIVATE_POSES),
            'form_identity': addresses['form_identity'], 'party_guard': addresses['party_guard']}
