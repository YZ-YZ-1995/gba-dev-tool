"""Replay a used berry through the native forced-consumption handler."""
import struct

from . import battle_party_tail as tail, native_stat_copy_storage as previous
from .adapters import decode_text
from .dragonize import _allocate_best
from .item_addition import item_layout
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call, _jump


ABILITY = 366
SIZE, TIMER = 0x14C, 0x148
REMOVE, SCRIPTED_REMOVE, END_TURN, SWITCH = 0x1D772C8, 0x1D566C4, 0x1D460E4, 0x4CA78
HOOKS = (REMOVE, SCRIPTED_REMOVE, END_TURN, SWITCH)
BEFORE = tuple(bytes.fromhex(x) for x in (
    '6d7ed509', 'c885147000930223', '6b4b724a1b881770', '19480e4b1a78c275'))
BATTLE = 0x02024218
SCRIPT = 0x02024214
USED_ITEMS = 0x0202449C
LAST_ITEM = 0x02024208
MONS = 0x02024084
POCKET = 0x080D7591
END_SCRIPT = 0x09D06F6D  # Existing berry callback's end2 instruction.
CURRENT_MOVE = 0x020241EA
STUFF_CHEEKS, TEATIME = 748, 753


TERA_STORAGE_START, TERA_STORAGE_SIZE = 0x15C, 0x180
BATTLE_ALLOCATION_SIZES = (SIZE, 0x150, TERA_STORAGE_START, TERA_STORAGE_SIZE)


def storage_entry(size=SIZE):
    code = previous.entry()
    if size not in BATTLE_ALLOCATION_SIZES or len(code) != 32 or code[:4] != bytes.fromhex('a4204000'):
        raise RomError('Cud Chew requires the reviewed 0x148 battle allocation')
    return bytes((size // 2, 0x20)) + code[2:]


def approved_storage(rom):
    return bool(storage_size(rom))


def storage_size(rom):
    """Recognize each exact heap initializer without calling an older owner."""
    raw = rom.read(tail.HOOK, 8)
    if raw in (tail.SOURCE_BEFORE, tail.BEFORE):
        return 0
    at = struct.unpack_from('<I', raw, 4)[0] - GBA_BASE - 1
    if (rom.sha256 != VERIFIED_SHA256 or at < 0 or at & 3 or raw != tail.hook(at)
            or (at, at+32) not in rom.allocations):
        raise RomError('Cud Chew battle allocation owner differs')
    code = rom.read(at, 32)
    if code in (tail.entry(), previous.previous.entry(), previous.entry()):
        return 0
    for size in BATTLE_ALLOCATION_SIZES:
        if code == storage_entry(size):
            tail._dependencies(rom)
            return size
    raise RomError('Cud Chew battle allocation payload differs')


def install_tera_storage(project):
    from . import champions_freeze

    rom = project.rom
    if storage_size(rom) != TERA_STORAGE_START:
        raise RomError('Terastallization requires the existing 0x15C battle allocation')
    champions_freeze._owner(rom)
    at = rom.pointer(tail.HOOK + 4) - 1
    with rom.transaction('Reserve native battle state for Terastallization'):
        rom.write(at, storage_entry(TERA_STORAGE_SIZE))
        if storage_size(rom) != TERA_STORAGE_SIZE:
            raise RomError('Terastallization battle allocation size differs')
    return {'start': TERA_STORAGE_START, 'end': TERA_STORAGE_SIZE, 'allocator': at}


def timer():
    # Other packed timers are retained. Tick returns the previous value.
    return _assemble([
        ('h',0xB570,0x2803),('b',8,'none'),('h',0x0040),('ldr',2,BATTLE),
        ('h',0x6812,0x2A00),('b',0,'none'),('ldr',3,TIMER),('h',0x18D6,0x7832),
        ('h',0x0014,0x40C4,0x2503,0x402C,0x4085,0x43AA,0x2900),('b',0,'store'),
        ('h',0x2901),('b',1,'tick'),('h',0x2502),('b',14,'merge'),
        ('label','tick'),('h',0x2C00),('b',0,'none'),('h',0x1E65),
        ('label','merge'),('h',0x4085,0x432A),('label','store'),('h',0x7032,0x0020,0xBD70),
        ('label','none'),('h',0x2000,0xBD70),
    ])


def arm(clock):
    # Input is the eater and the berry actually removed from its own slot.
    # The original scripted moves do not populate the Recycle/Harvest slot.
    return _assemble([
        ('h',0xB530,0x0004,0x000D,0x2C03),('b',8,'done'),('h',0x0028),*_call(POCKET),
        ('h',0x2804),('b',1,'done'),('h',0x0020),('ldr',1,ABILITY),*_call(0x09D497B9),
        ('h',0x2800),('b',0,'done'),('ldr',2,USED_ITEMS),('h',0x6812,0x2A00),('b',0,'done'),
        ('h',0x0020,0x305C,0x0040,0x5215,0x0020,0x2101),*_call(clock),
        ('label','done'),('h',0xBD30),('label','call'),('h',0x4718),
    ])


def removed(arm_at):
    return _assemble([
        ('h',0xB5F0),('ldr',0,SCRIPT),('h',0x6800,0x7840),*_call(0x09D4AFA9),
        ('h',0x0004,0x2500,0x2C03),('b',8,'native'),('h',0x2058,0x4360),
        ('ldr',1,MONS),('h',0x1840,0x8DC5),
        ('label','native'),*_call(0x09D57E6D),('h',0x2D00),('b',0,'done'),
        ('h',0x0020,0x0029),*_call(arm_at),
        ('label','done'),('h',0xBDF0),('label','call'),('h',0x4718),
    ])


def scripted_remove(arm_at):
    # Teatime and Stuff Cheeks consume their own berries here. The same native
    # write is shared by Bug Bite, Incinerate and other effects that take an item.
    return _assemble([
        ('h',0x2000,0xB40F),('ldr',0,CURRENT_MOVE),('h',0x8800),('ldr',1,STUFF_CHEEKS),
        ('h',0x4288),('b',0,'eat'),('ldr',1,TEATIME),('h',0x4288),('b',1,'old'),
        ('label','eat'),('h',0x0020),('ldr',1,LAST_ITEM),('h',0x8809),*_call(arm_at),
        ('label','old'),('h',0xBC0F,0x85C8,0x7014,0x9300,0x2302),*_jump(0x09D566CD),
        ('label','call'),('h',0x4718),
    ])


def replay():
    # Enter the existing Bug Bite / Pluck berry dispatcher with its original
    # stack frame and the explicit consumer. The held-item field stays untouched.
    return _assemble([('h',0xB57F,0x0004),('ldr',3,0x09D69FCB),('h',0x4718)])


def tick(clock, replay_at):
    # The forced-berry scripts normally return to a move's bytecode cursor.
    # End of turn needs the native interpreter callback and an end2 to unwind it.
    return _assemble([
        ('h',0xB570,0x0038,0x2102),*_call(clock),
        ('h',0x2801),('b',1,'none'),('ldr',4,USED_ITEMS),('h',0x6824,0x2C00),
        ('b',0,'none'),('h',0x0038,0x305C,0x0040,0x1824,0x8825,0x0028),*_call(POCKET),
        ('h',0x2804),('b',1,'none'),('ldr',0,LAST_ITEM),('h',0x8005,0x2100,0x8021),
        ('ldr',6,SCRIPT),('h',0x6835),('ldr',0,END_SCRIPT),('h',0x6030,0x0038),*_call(replay_at),
        ('h',0x6830),('ldr',1,END_SCRIPT),('h',0x4288),('b',0,'restore'),*_call(0x09D4B089),
        ('h',0x2001,0xBD70),('label','restore'),('h',0x6035),
        ('label','none'),('h',0x2000,0xBD70),('label','call'),('h',0x4718),
    ])


def end_turn(tick_at):
    return _assemble([
        ('ldr',3,0x0203F008),('ldr',2,0x0202420B),('h',0x881B,0x7017,0xB401),
        ('ldr',0,ABILITY),('h',0x4283,0xBC01),('b',1,'old'),*_call(tick_at),
        ('h',0x2800),('b',0,'none'),*_jump(0x09D48575),
        ('label','none'),*_jump(0x09D4854D),('label','old'),*_jump(0x09D460ED),
        ('label','call'),('h',0x4718),
    ])


def switch(clock):
    return _assemble([
        ('ldr',0,0x02024064),('h',0x7800,0x2100),*_call(clock),
        ('ldr',0,0x02024474),('ldr',3,0x02024064),('h',0x781A,0x75C2),
        *_jump(0x0804CA81),('label','call'),('h',0x4718),
    ])


PARTS = ('clock','replay','tick','arm','removed','scripted_remove','end_turn','switch')
OWNER_FORMAT = f'<{len(PARTS)}I'


def programs(addrs):
    at = {k:GBA_BASE+v for k,v in addrs.items()}
    result = dict(clock=timer(), replay=replay(), tick=tick(at['clock'],at['replay']),
                  arm=arm(at['clock']),removed=removed(at['arm']),scripted_remove=scripted_remove(at['arm']),
                  end_turn=end_turn(at['tick']),switch=switch(at['clock']))
    # Next to the remove handler's literal pool so validation follows exactly
    # this installed owner, without asking a scanner to trust a byte coincidence.
    result['removed'] += b'CDCW'+struct.pack(OWNER_FORMAT,*(at[key] for key in PARTS))
    return result


WINDOWS = ((0x1D460B8,0x1D46112), (0x1D46280,0x1D462B4),
           (0x1D4854C,0x1D4857E), (0x4CA78,0x4CAA4), (0x4CAE0,0x4CAE4),
           (0x1D69FCA,0x1D6A1C0), (0x1D6A1CC,0x1D6A20C),
           (0x1D57E6C,0x1D57F14), (0x1D4AFA8,0x1D4B018),
          (0x1D566B6,0x1D566D8), (0x1D56848,0x1D56860),
          (0x1D06F68,0x1D06F6E), (0x1D4B050,0x1D4B0A8))


def _dependencies(rom):
    if rom.sha256 != VERIFIED_SHA256:
        raise RomError('Cud Chew requires the verified native base')
    for start,end in WINDOWS:
        raw = bytearray(rom.read(start,end-start))
        for site,before in zip(HOOKS,BEFORE):
            if start <= site < end:
                raw[site-start:site-start+len(before)] = before
        if raw != rom.source[start:end]:
            raise RomError(f'Cud Chew native dependency differs at 0x{start:X}')
    table,_ = item_layout(rom)
    if (rom.read(0xD7590,0x20) != rom.source[0xD7590:0xD75B0]
            or rom.pointer(0xD75B0) != table):
        raise RomError('Cud Chew native berry pocket reader differs')


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256
            or tuple(rom.source[a:a+len(b)] for a,b in zip(HOOKS,BEFORE)) != BEFORE):
        raise RomError('Cud Chew requires the verified native consumption and end-turn paths')
    for at,before in zip(HOOKS,BEFORE):
        if not rom._writable(at,at+len(before)):
            rom.authorize(at,at+len(before),'Native Cud Chew berry replay')


def _hooks(at):
    header = bytes.fromhex('004b1847')
    return (struct.pack('<I',GBA_BASE+at['removed']+1),
            bytes.fromhex('00480047')+struct.pack('<I',GBA_BASE+at['scripted_remove']+1),
            *(header+struct.pack('<I',GBA_BASE+at[key]+1) for key in ('end_turn','switch')))


def _owned(rom):
    at = rom.pointer(REMOVE)-1
    raw = rom.read(at+len(removed(GBA_BASE)),4+struct.calcsize(OWNER_FORMAT))
    if raw[:4] != b'CDCW':
        raise RomError('Cud Chew complete owner table is missing')
    addrs = dict(zip(PARTS,(p-GBA_BASE for p in struct.unpack(OWNER_FORMAT,raw[4:]))))
    if addrs['removed'] != at or len(set(addrs.values())) != len(PARTS):
        raise RomError('Cud Chew owner table differs')
    for key,blob in programs(addrs).items():
        start = addrs[key]
        if (start,start+len(blob)) not in rom.allocations or rom.read(start,len(blob)) != blob:
            raise RomError('Cud Chew complete owned runtime differs')
    if tuple(rom.read(a,len(b)) for a,b in zip(HOOKS,BEFORE)) != _hooks(addrs):
        raise RomError('Cud Chew native dispatch differs')
    if not approved_storage(rom) or decode_text(rom.read(rom.pointer(0x1C0)+13*ABILITY,13)) != '反刍':
        raise RomError('Cud Chew capacity or ability identity differs')
    _dependencies(rom)
    return addrs


def validate(project):
    rom = project.rom
    try:
        if tuple(rom.read(a,len(b)) for a,b in zip(HOOKS,BEFORE)) != BEFORE:
            _owned(rom)
        elif approved_storage(rom):
            raise RomError('Cud Chew timer is reserved without its runtime')
        return []
    except (RomError,ValueError,struct.error) as exc:
        return [{'severity':'error','message':'Cud Chew: '+str(exc)}]


def install(project):
    rom = project.rom
    authorize(rom); _dependencies(rom)
    if (not previous.approved_storage(rom) or approved_storage(rom)
            or tuple(rom.read(a,len(b)) for a,b in zip(HOOKS,BEFORE)) != BEFORE
            or project.adapter.get_record('abilities',ABILITY)['name'] != '反刍'):
        raise RomError('Cud Chew requires the inert ability and owned 0x148 battle allocation')
    with rom.transaction('Reuse native forced berry consumption for Cud Chew'):
        rom.write(rom.pointer(tail.HOOK+4)-1, storage_entry())
        sizes = programs(dict.fromkeys(PARTS,0))
        addrs = {k:_allocate_best(rom,len(blob),0,len(rom.data)) for k,blob in sizes.items()}
        for key,blob in programs(addrs).items():
            rom.write(addrs[key],blob)
        for site,blob in zip(HOOKS,_hooks(addrs)):
            rom.write(site,blob)
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'ability':ABILITY,'addresses':addrs,'bytes':sum(map(len,sizes.values())),
            'timer_offset':TIMER,'battle_struct_size':SIZE,'extra_heap_bytes':SIZE-previous.SIZE}
