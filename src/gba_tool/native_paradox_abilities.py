"""Cached native Protosynthesis / Quark Drive and Booster Energy consumption.

Pinned rules: pokeemerald-expansion 201cbf9668b92cf66eabff8ba31aeef5314f6a1a.
Only the existing battle-tail halfword132 is used (four independent nibbles).
The fixed-ABI helpers are reproducible with scripts/build_native_helpers.py.
"""
import hashlib
from pathlib import Path
import struct

from .ability_summary_text import matches_text
from .adapters import decode_text, encode_text
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .shop_descriptions import matches_replacement
from .wind_abilities import _assemble, _call, _jump

PROTO, QUARK, ITEM, EFFECT = 356, 357, 833, 225
STATE = 0x132
COPY_END_FIELDS = (0x1D77214,0x1D77218,0x1D7721C)
COPY_END_NATIVE = 0x0804B665
COPY_MODE = 0x131
ENTRY, SCRIPT, ATTACK, DEFENSE, SPEED, SWITCH = (0x1D45F6C, 0x3DE18,
    0x1D5FB6C, 0x1D5FDF8, 0x1D5E5A0, 0x4C95C)
HOOKS = (ENTRY, SCRIPT, ATTACK, DEFENSE, SPEED, SWITCH)
BEFORE = tuple(bytes.fromhex(x) for x in ('013b1b0407900f00',
    '0749084800680078', '200008f099fd2d28', '200008f053fc4028',
    '0c4a1b06db15985c', '021c7a431219574b'))
TEXTS = ('晴天提高出场时最高能力，速度1.5倍，其他1.3倍。',
         '电场提高出场时最高能力，速度1.5倍，其他1.3倍。',
         '古代活性或夸克充能未获场地加成时消耗，维持最高能力加成至换下。')
HELPERS = (('highest',182,'569b108886ea85714bd147120b8a65b0589f13a89983f32eef19e44898145549'),
           ('core',448,'6e80ebadd6d7d8f5a490e2c36cce37e1ec4b40f6de95cf6ab49e6544c2a51487'))
# Each tuple is the complete executed native dependency or an exact call-site
# window. Source/current checks normalize only this module's own six hooks.
DEPENDENCIES = (
    (0x1D45F5C,0x1D45F82,'2c57cd57210b3d4fb46dc2068a566dab9ad681249ea74d0a8dcab9cec9e3a7a7'),
    (0x3DE10,0x3DE40,'fe9c11801023cd0d45a7257991937552fd91bf0dc5892651db221bb56d5fe96f'),
    (0x1D5FB60,0x1D5FB78,'0afbbda34729366b2db3a08a99d66348a4a9810caf4d24138ea180b69a465ed1'),
    (0x1D5FDF6,0x1D5FE04,'b8b749c5513512abe0cfc50b007eb26e80e726085232cf5018fdf8a0c34b8b8f'),
    (0x1D5E578,0x1D5E5BA,'66e8e943e101e910281bd9f6330a239fa804f11c64e071d3496fe6f543d2edda'),
    (0x4C95C,0x4C974,'563cf36ab2311a7e597fe223b749ef381bc8d43414196292b91798d74e71843b'),
    (0x1D45ABC,0x1D45B78,'203760218d546ea47232d5bb11e8cc5b2f5c0e8f8a91c23d06d5e28e3d329b57'),
    (0x1D686A4,0x1D68748,'7c90d262819276c50cf32c81e5e3efbde8fa7dcbc700ffab2167da36a18f2c26'),
    (0x1D77542,0x1D7755C,'c6c34d8722e2eaa9ffd74ef687d7d8eed1840134d03c756d59361ed2d03e6403'),
    (0x1D57E6C,0x1D57F14,'325dc5d7bec00e0a961afc45fc333c15c0a9bd05bbd1d04eeb2704033a0ce1ee'),
    (0x1D55584,0x1D555A8,'b3ca196a010056fc6368f99910f980787f37d62cd21f82addb622617cca09f92'),
    (0x1D57DFC,0x1D57E6C,'62440a2df69482007e9eda38f17f681a7304298274f46dedbd67f46a01987557'),
    (0x1D6A20C,0x1D6A2CC,'eb2655c56ee9fb7c75039703c0c05dada33324d3251c451baa3ea96fbe138387'),
    (0x1D5E2B2,0x1D5E2E0,'1dafa96348cc3f1789bdc7cba684b2d7b7e3b7175a107d32d62370a95be10eba'),
    (0x1D38052,0x1D3805A,'1742b73c867df5408f1794734fe13730c71532505cbd95fe8ad653e6203c4ed0'),
    (0x1D5E5D4,0x1D5E5D8,'aa21c4ea833ff945e1f29e4359200ecfd80e436283b25e93237f1adbc645c94a'),
    (0x1D5B0A4,0x1D5B0D8,'7d1b54a6c806f0095c3caa1dd84f2f10190e23731785f2d407a0be92dfab2daf'),
    (0x1D47972,0x1D47982,'a6d7b0ed5c07ca225bcfd8fb3cbd5e6f92bc9ba3bcede82b6da40b15346adc30'),
    (0x1D77214,0x1D77220,'d8009b07862985d124683407907dafb4f1e5996211c8bfb2ae2cce35262a59f4'),
    (0x1D4C144,0x1D4C16E,'a5f16335b34d3a716fc2e52190ceb26017bcf007033536a1c66c3877405ac1ab'),
    (0x1D4C46C,0x1D4C474,'9cf3b6cb67081835e161ce9c19157038f3ab19f554533b005fe4a983c8eb8a83'),
)


def _helper(index):
    name,size,digest = HELPERS[index]
    data = (Path(__file__).with_name('data')/('paradox_'+name+'.bin')).read_bytes()
    if len(data) != size or hashlib.sha256(data).hexdigest() != digest:
        raise RomError('Paradox fixed-ABI '+name+' helper differs')
    return data


def consume():
    return _assemble([
        ('h',0xB570),('ldr',4,0x02024064),('h',0x7824),
        ('ldr',5,0x02024208),('h',0x882D),('ldr',6,0x02024214),('h',0x6836),
        ('bl','remove'),('ldr',0,0x02024214),('h',0x6800,0x42B0),('b',1,'done'),
        # Restore caller selectors after plain consumption. A native subscript
        # such as Symbiosis needs its own item/battler selectors left in place.
        ('ldr',0,0x02024064),('h',0x7004),('ldr',0,0x02024208),('h',0x8005),
        ('label','done'),('h',0xBD70),
        # Enter the original nonzero-item body without advancing the caller's
        # bytecode twice. Native Recycle, controller and Symbiosis do the writes.
        ('label','remove'),
        ('h',0xB5F7,0x0004,0x2658,0x4366),('ldr',5,0x02024084),
        ('h',0x1976),*_jump(0x09D57E90),
    ])


def sync_all(core,highest,remove):
    return _assemble([
        ('h',0xB5F0,0x0005),('ldr',7,0x0202406C),('h',0x783F,0x2F04),
        ('b',9,'count'),('h',0x2704),('label','count'),('h',0x2400,0x2D00),('b',1,'numeric'),
        ('label','pending'),('h',0x42BC),('b',2,'order'),
        ('ldr',3,0x020242AE),('h',0x00A0,0x5C1B,0x061B),('b',5,'next_pending'),
        ('h',0x0020),*_call(0x09D5B0A5),('h',0x2800),('b',0,'next_pending'),
        # Let all currently pending switch-in abilities set the initial climate.
        ('h',0x2503),('b',14,'numeric'),('label','next_pending'),('h',0x3401),('b',14,'pending'),
        # The native order is usable once initialized as a full permutation.
        ('label','order'),('h',0x2400,0x2600),('ldr',3,0x0202407E),
        ('label','check_order'),('h',0x42BC),('b',2,'ordered'),
        ('h',0x5D18,0x42B8),('b',2,'numeric'),('h',0x2101,0x4081,0x420E),('b',1,'numeric'),
        ('h',0x430E,0x3401),('b',14,'check_order'),
        ('label','ordered'),('h',0x001E),('b',14,'start'),('label','numeric'),('h',0x2600),
        ('label','start'),('h',0x2400),('label','loop'),('h',0x42BC),('b',2,'done'),
        ('h',0x0020,0x2E00),('b',0,'actor'),('h',0x5D30),
        ('label','actor'),('h',0x0029,0xB440),('ldr',2,highest|1),('ldr',3,remove|1),
        ('ldr',6,core|1),('bl','call6'),('h',0xBC40,0x2808),('b',2,'consumed'),
        ('h',0x3401),('b',14,'loop'),('label','done'),('h',0x2000),
        ('label','consumed'),('h',0xBDF0),('label','call'),('h',0x4718),
        ('label','call6'),('h',0x4730),
    ])


def clear():
    return _assemble([
        ('h',0x2803),('b',8,'done'),('ldr',3,0x02024218),('h',0x681B,0x2B00),
        ('b',0,'done'),('ldr',2,STATE),('h',0x189B,0x0080,0x220F,0x4082,0x8818,0x4390,0x8018),
        ('label','done'),('h',0x4770),
    ])


def entry(core,highest):
    # The source prologue has already preserved its registers and allocated
    # the original frame. r2=EA is the only value displaced by this jump.
    return _assemble([
        ('h',0xB40F,0x2818),('b',1,'old'),('h',0x0008,0x2101),
        ('ldr',2,highest|1),*_call(core),
        ('label','old'),('h',0xBC0F,0x9B04,0x3B01,0x041B,0x9007,0x000F,0x22EA),
        *_jump(0x09D45F74),('label','call'),('h',0x4718),
    ])


def script(all_at):
    return _assemble([
        ('ldr',0,0x02024068),('h',0x6800,0x2800),('b',1,'busy'),
        ('ldr',0,0x02024214),('h',0x6800,0x7801,0x293D),('b',3,'field'),
        ('h',0x293F),('b',8,'field'),
        ('bl','copy_first'),('h',0x2801),('b',0,'busy'),('h',0x2800),('b',0,'sync'),
        ('label','field'),('h',0x2003),
        # End/End2/End3 are boundaries after the caller's item-dependent commands.
        ('label','sync'),*_call(all_at),('h',0x2800),('b',1,'busy'),
        ('ldr',1,0x09D77120),('ldr',0,0x02024214),('h',0x6800,0x7800),
        *_jump(0x0803DE20),('label','busy'),*_jump(0x0803DE2A),
        ('label','call'),('h',0x4718),
        ('label','copy_first'),('h',0xB510),('ldr',0,GBA_BASE+COPY_END_FIELDS[0]),('h',0x6800),
        ('ldr',1,COPY_END_NATIVE),('h',0x4288),('b',0,'no_copy'),
        # These fields are legal only after full Stat-copy ownership validation.
        ('ldr',4,0x02024218),('h',0x6824,0x2C00),('b',0,'no_copy'),
        ('ldr',1,COPY_MODE),('h',0x5C61,0x2900),('b',1,'copy_busy'),
        # Reuse the dispatch ABI. A rejected queue falls through to Booster on
        # this same command, without replaying or prematurely ending the script.
        ('h',0x3801,0x6A41,0x6A82,0x6AC3,0x6B04,0x2001),('bl','call4'),('h',0xBD10),
        ('label','copy_busy'),('h',0x2002,0xBD10),
        ('label','no_copy'),('h',0x2000,0xBD10),('label','call4'),('h',0x4720),
    ])


def stat(index,core,highest):
    return _assemble([
        ('h',0xB40F,0x0020,0x2102),('ldr',2,highest|1),*_call(core),
        ('h',0x9A07,0x0052,0x3201+index,0x4290),('b',1,'old'),
        ('h',0x0030 if index == 0 else 0x0028),('ldr',1,0x14CD-index),
        *_call(0x09D5E2B3),('h',0x0006 if index == 0 else 0x0005),
        ('label','old'),('h',0xBC0F,0x0020),*_call(0x09D686A5),
        ('h',0x282D if index == 0 else 0x2840),*_jump(0x09D5FB74 if index == 0 else 0x09D5FE00),
        ('label','call'),('h',0x4718),
    ])


def speed(core,highest):
    return _assemble([
        # Finish native stage rounding before applying the selected 1.5x.
        ('ldr',2,0x09D77542),('h',0x061B,0x15DB,0x5C98,0x18D3,0x4360,0x7859),
        *_call(0x09D38057),('h',0x0004,0x0028,0x2158),*_call(0x09D38057),
        # r5 is still the native 88-byte battle-mon offset, not a battler ID.
        ('h',0x2102),('ldr',2,highest|1),*_call(core),('h',0x2805),('b',1,'old'),
        ('h',0x2096,0x4360,0x2164),*_call(0x09D38057),('b',14,'resume'),
        ('label','old'),('h',0x0020),('label','resume'),*_jump(0x09D5E5B2),
        ('label','call'),('h',0x4718),
    ])


def switch(clear_at):
    return _assemble([
        ('h',0xB40F),*_call(clear_at),('h',0xBC0F,0x1C02,0x437A,0x1912),
        ('ldr',3,0x0804CAC0),('h',0x681B),*_jump(0x0804C964),('label','call'),('h',0x4718),
    ])


NAMES = ('highest','core','consume','sync_all','clear','entry','script',
         'attack','defense','speed','switch','text0','text1','text2')
TAG = b'PXD1'


def programs(addresses):
    """Fourteen exact independent owners, without a near veneer."""
    at={name:GBA_BASE+addresses[name] for name in NAMES}
    result={'highest':_helper(0),'core':_helper(1),'consume':consume(),
            'sync_all':sync_all(at['core'],at['highest'],at['consume']),
            'clear':clear(),'entry':entry(at['core'],at['highest']),
            'script':script(at['sync_all']),'switch':switch(at['clear'])}
    for i,name in enumerate(('attack','defense')):result[name]=stat(i,at['core'],at['highest'])
    result['speed']=speed(at['core'],at['highest'])
    for i,text in enumerate(TEXTS):result['text'+str(i)]=encode_text(text)
    result['entry']+=TAG+struct.pack('<14I',*(GBA_BASE+addresses[name] for name in NAMES))
    return result


def hook(target,register=3):
    return struct.pack('<HHI',0x4800+(register<<8),0x4700+(register<<3),GBA_BASE+target+1)


def _dependencies(rom,storage=True):
    if rom.sha256 != VERIFIED_SHA256 or not DEPENDENCIES:
        raise RomError('Paradox immutable source fingerprint differs')
    for start,end,digest in DEPENDENCIES:
        current=bytearray(rom.read(start,end-start))
        for at,old in zip(HOOKS,BEFORE):
            if start <= at and at+len(old) <= end:current[at-start:at-start+len(old)]=old
        if start==COPY_END_FIELDS[0] and current!=rom.source[start:end]:
            from . import native_stat_copy as copy
            probe=(0x08110000,0x08220000,0x08330000,0x08440000,COPY_END_NATIVE)
            if copy.storage.MODE != COPY_MODE:
                raise RomError('Paradox Stat-copy mode layout differs')
            if struct.unpack_from('<5I',copy.gate(*probe),36)!=(probe[2],probe[3],probe[1]+1,probe[0]+1,probe[4]):
                raise RomError('Paradox Stat-copy drain ABI differs')
            approved=dict(copy.native_dependency_hooks(rom))
            for at in COPY_END_FIELDS:
                original=rom.source[at:at+4]
                if approved.get(at)!=original:
                    raise RomError('Paradox requires the complete Stat-copy terminal owner')
                current[at-start:at-start+4]=original
        if (hashlib.sha256(rom.source[start:end]).hexdigest()!=digest
                or hashlib.sha256(current).hexdigest()!=digest):
            raise RomError('Paradox exact native dependency differs at '+hex(start))
    from . import native_syrup_bomb_storage
    if storage and not native_syrup_bomb_storage.approved_storage(rom):
        raise RomError('Paradox requires the complete existing 134-byte battle tail')


def authorize(rom):
    _dependencies(rom,False)
    for at,old in zip(HOOKS,BEFORE):
        if rom.source[at:at+len(old)] != old:raise RomError('Paradox source hook differs')
        if not rom._writable(at,at+len(old)):rom.authorize(at,at+len(old),'Native Paradox cached stats and Booster Energy')


def _runtime(rom):
    entry_at=rom.pointer(ENTRY+4)-1
    map_at=entry_at+len(entry(0,0))
    if rom.read(map_at,4)!=TAG:raise RomError('Paradox complete owned address map is missing')
    addresses=dict(zip(NAMES,(x-GBA_BASE for x in struct.unpack('<14I',rom.read(map_at+4,56)))))
    if addresses['entry']!=entry_at:raise RomError('Paradox entry identity differs')
    payloads=programs(addresses)
    if len(set(addresses.values()))!=len(NAMES):raise RomError('Paradox owners overlap')
    for name,payload in payloads.items():
        at=addresses[name]
        if (at,at+len(payload)) not in rom.allocations:
            raise RomError('Paradox complete '+name+' owner differs')
        if rom.read(at,len(payload))!=payload:
            if name in ('text0', 'text1') and matches_text(rom, at, payload):
                continue
            if name == 'text2' and matches_replacement(rom, ITEM, at, payload):
                continue
            if name == 'sync_all':
                from .native_booster_recovery import approved_sync
                if approved_sync(rom, addresses, payload):
                    continue
            raise RomError('Paradox complete '+name+' owner differs')
    if any(rom.read(site,8)!=hook(addresses[name],2 if site in (ENTRY,SPEED) else 3)
           for site,name in zip(HOOKS,('entry','script','attack','defense','speed','switch'))):
        raise RomError('Paradox six native hooks differ')
    _dependencies(rom)
    return addresses


def _identities(project,installed=False):
    rom=project.rom
    if (project.ability_addition.record_width != 'added_ids_u16'
            or project.ability_addition.new_id_count <= QUARK-342
            or project.item_addition.new_id_count <= ITEM-800):
        raise RomError('Paradox expanded ability/item identities are missing')
    for ident,name in ((PROTO,'古代活性'),(QUARK,'夸克充能')):
        if decode_text(rom.read(project.ability_addition.layout['names']+13*ident,13))!=name:
            raise RomError('Paradox ability identity differs')
    row=project.item_addition.offset+44*ITEM
    if (decode_text(rom.read(row,14))!='驱劲能量'
            or rom.read(row+18,2)!=bytes((EFFECT if installed else 0,0))):
        raise RomError('Booster Energy identity or held effect differs')
    for i in range(800+project.item_addition.new_id_count):
        if i!=ITEM and rom.read(project.item_addition.offset+44*i+18,1)==bytes((EFFECT,)):
            raise RomError('Booster Energy held effect is assigned to another item')


def approved_native_dependency(rom):
    if all(rom.read(a,8)==b for a,b in zip(HOOKS,BEFORE)):return False
    addresses=_runtime(rom)
    from .item_addition import item_layout
    names,descriptions=rom.pointer(0x1C0),rom.pointer(0x1C4)
    table,count=item_layout(rom)
    if count<=ITEM-800:raise RomError('Booster Energy owned item slot is missing')
    for i,(ident,name) in enumerate(((PROTO,'古代活性'),(QUARK,'夸克充能'))):
        if (decode_text(rom.read(names+13*ident,13))!=name
                or rom.pointer(descriptions+4*ident)!=addresses['text'+str(i)]):
            raise RomError('Paradox ability identity/description differs')
    if (decode_text(rom.read(table+44*ITEM,14))!='驱劲能量'
            or rom.read(table+44*ITEM+18,2)!=bytes((EFFECT,0))
            or rom.pointer(table+44*ITEM+20)!=addresses['text2']):
        raise RomError('Booster Energy identity/description differs')
    if any(i!=ITEM and rom.read(table+44*i+18,1)==bytes((EFFECT,)) for i in range(800+count)):
        raise RomError('Booster Energy effect ownership differs')
    return True


def native_dependency_hooks(rom):
    return dict(zip(HOOKS,BEFORE)) if approved_native_dependency(rom) else {}


def validate(project):
    try:
        raw=tuple(project.rom.read(at,8) for at in HOOKS)
        if raw==BEFORE:
            if project.item_addition.new_id_count>ITEM-800:
                if project.rom.read(project.item_addition.offset+44*ITEM+18,1)==bytes((EFFECT,)):
                    raise RomError('Booster Energy held effect is active without runtime')
            return []
        _identities(project,True)
        approved_native_dependency(project.rom)
        return []
    except (RomError,ValueError,struct.error,OSError) as error:
        return [{'severity':'error','message':'Paradox abilities: '+str(error)}]


def install(project):
    rom=project.rom
    authorize(rom);_identities(project)
    if any(rom.read(at,8)!=old for at,old in zip(HOOKS,BEFORE)):
        raise RomError('Paradox native hooks have already changed')
    _dependencies(rom)
    with rom.transaction('Cache native Paradox highest stats and consume Booster Energy'):
        templates=programs(dict.fromkeys(NAMES,0))
        addresses={name:_allocate_best(rom,len(templates[name]),0,len(rom.data)) for name in NAMES}
        payloads=programs(addresses)
        for name,blob in payloads.items():rom.write(addresses[name],blob)
        for site,name in zip(HOOKS,('entry','script','attack','defense','speed','switch')):
            rom.write(site,hook(addresses[name],2 if site in (ENTRY,SPEED) else 3))
        descriptions=project.ability_addition.layout['descriptions']
        for i,ident in enumerate((PROTO,QUARK)):rom.write_pointer(descriptions+4*ident,addresses['text'+str(i)])
        row=project.item_addition.offset+44*ITEM
        rom.write_pointer(row+20,addresses['text2']);rom.write(row+18,bytes((EFFECT,0)))
        issues=validate(project)
        if issues:raise RomError(issues[0]['message'])
    return {'abilities':[PROTO,QUARK],'item':ITEM,'effect':EFFECT,'addresses':addresses,
            'bytes':sum(map(len,payloads.values())),'largest_owner':max(map(len,payloads.values())),
            'heap_bytes':0,'state_offset':STATE,'state_bytes':2,'ruleset':'GEN_CHAMPIONS',
            'limitations':['Booster Energy transfer/removal protection for Paradox species is not included',
                           'No separate activation popup']}
