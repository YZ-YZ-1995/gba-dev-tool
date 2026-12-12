"""Reuse the native target stat-change script for Spicy Extract."""
import struct

from . import gen9
from .adapters import encode_text
from .move_addition import ANIMATIONS, DESCRIPTIONS
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256

MOVE, TEMPLATE, EFFECT_ID = 945, 207, 186
EFFECT = 0x1D04548 + EFFECT_ID * 4
ARENA = 0xA54584
BEFORE = bytes.fromhex('00000c000f00000032000209')
ROW = bytes.fromhex('ba000c000f00000032000209')
DESCRIPTION = '大幅提高对手攻击并大幅降低防御。'
PREFIX = bytes.fromhex('00831a001a9f2d08015e8a2d080000831f001a9f2d080203090a')
BODY = bytes.fromhex('2e8e4402022141046ed0092e8e440202a241046ed009284e8a2d08')
ORIGINAL = 0x1D048EA


def script():
    # shortcut: use Swagger animation until dedicated Spicy Extract art exists.
    dispatch = struct.pack('<BBIHI', 0x2A, 0, 0x020241EA, MOVE, GBA_BASE + ARENA + 17)
    return dispatch + bytes.fromhex('28ea48d009') + PREFIX + BODY


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256
            or rom.source[EFFECT:EFFECT+4] != struct.pack('<I', GBA_BASE + ORIGINAL)
            or rom.source[ORIGINAL:ORIGINAL+len(PREFIX)] != PREFIX
            or rom.source[0x1D06E04:0x1D06E0A] != bytes.fromhex('89005960d009')):
        raise RomError('Spicy Extract requires the verified native stat-change path')
    if not rom._writable(EFFECT, EFFECT+4):
        rom.authorize(EFFECT, EFFECT+4, 'UE55 Spicy Extract native script dispatch')


def approved_references(rom):
    """Allow only references owned by a completely installed payload."""
    payload, text = script(), encode_text(DESCRIPTION)
    text_at = (ARENA + len(payload) + 3) & ~3
    try:
        desc = rom.pointer(0x1C3EFC) + (MOVE-1)*4
        if (rom.read(EFFECT,4) != struct.pack('<I', GBA_BASE+ARENA)
                or rom.read(desc,4) != struct.pack('<I', GBA_BASE+text_at)
                or (ARENA, ARENA+len(payload)) not in rom.allocations
                or (text_at, text_at+len(text)) not in rom.allocations
                or rom.read(ARENA,len(payload)) != payload or rom.read(text_at,len(text)) != text):
            return {}
        return {EFFECT:GBA_BASE+ARENA, ARENA+8:GBA_BASE+ARENA+17,
                desc:GBA_BASE+text_at}
    except (RomError, ValueError, struct.error):
        return {}


def recognize(rom, ident, row, animation):
    return (ident == MOVE and row == ROW
            and animation == rom.source[ANIMATIONS+TEMPLATE*4:ANIMATIONS+(TEMPLATE+1)*4]
            and bool(approved_references(rom)))


def validate(project):
    rom, manager = project.rom, project.move_addition
    if rom.read(EFFECT,4) == rom.source[EFFECT:EFFECT+4]:
        return []
    try:
        row = rom.read(manager.offset('stats')+MOVE*12,12)
        animation = rom.read(ANIMATIONS+MOVE*4,4)
        if not recognize(rom,MOVE,row,animation):
            raise RomError('script, move, animation or description differs')
    except (RomError,ValueError,struct.error) as error:
        return [{'severity':'error','message':'Spicy Extract: '+str(error)}]
    return []


def install(project):
    rom, manager = project.rom, project.move_addition
    source = next(row for row in gen9.load_pack()['moves'] if row['key'] == 'spicy_extract')
    stats = manager.offset('stats')+MOVE*12
    desc = manager.offset('descriptions')+(MOVE-1)*4
    original_desc = struct.unpack_from('<I',rom.source,DESCRIPTIONS)[0]-GBA_BASE
    if (source['fields'] != {'power':0,'accuracy':0,'pp':15,'priority':0}
            or source['type_name'] != 'GRASS' or source['category_name'] != 'STATUS'
            or source['target'] != 'TARGET_SELECTED' or source['reference_effect'] != 'EFFECT_STAT_CHANGE'
            or project.adapter.get_record('moves', MOVE)['name'].strip() != '辣椒精华'
            or rom.read(stats,12) != BEFORE or rom.read(EFFECT,4) != rom.source[EFFECT:EFFECT+4]
            or rom.pointer(desc) != original_desc
            or rom.read(ANIMATIONS+MOVE*4,4) != rom.source[ANIMATIONS+4:ANIMATIONS+8]):
        raise RomError('Spicy Extract source data or untouched move differs')
    authorize(rom)
    with rom.transaction('Install Spicy Extract using native target stat changes'):
        payload, text = script(), encode_text(DESCRIPTION)
        text_at = (ARENA + len(payload) + 3) & ~3
        rom.allocate(len(payload),at=ARENA)
        rom.allocate(len(text),at=text_at)
        rom.write(ARENA,payload)
        rom.write(text_at,text)
        rom.write_pointer(EFFECT,ARENA)
        rom.write_pointer(desc,text_at)
        rom.write(stats,ROW)
        rom.write(ANIMATIONS+MOVE*4,rom.source[ANIMATIONS+TEMPLATE*4:ANIMATIONS+(TEMPLATE+1)*4])
        errors = validate(project)
        if errors:
            raise RomError(errors[0]['message'])
    return {'move':MOVE,'script':ARENA,'description':text_at}
