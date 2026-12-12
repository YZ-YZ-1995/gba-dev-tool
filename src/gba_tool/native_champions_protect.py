"""Champions contact-ability protection damage and native shield retaliation.

Unseen Fist and the installed Piercing Drill keep their existing contact and
suppression checks. Native protection sets its normal contact-reaction bits,
then the marked call returns a bypass. Native Z-Move quarter damage is reused.
"""
import hashlib
from pathlib import Path
import struct

from . import piercing_drill, punching_glove, native_reuse_abilities as reuse
from .adapters import decode_text, encode_text
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call

CHECK, FINISH, DAMAGE = 0x1D48692,0x1D487C0,0x1D603D0
HOOKS = (CHECK,FINISH,DAMAGE)
BEFORE = tuple(bytes.fromhex(s) for s in (
    '002801d0002dd8d1504b','200005b0f0bdc046','039801f07dfd0028'))
MAGIC = b'CPQ1'
NAMES = ('predicate','check','finish','damage')
MOVE_ROOTS = (0x1D487D8,0x1D61F94,0x1D62070)
DEPENDENCIES = (
    (0x1D48628,0x1D487E4,'a7c6d03fc12594d2b234f8eedecc2d5a3f1705984b5cf1e9f9c0bb3120c7b4fa'),
    (0x1D603D0,0x1D603FC,'ba83b54b76e62bdd34a7e38e427340a6e5c0d368674d23c55f9a3ecc13a1ff59'),
    (0x1D61ED0,0x1D62088,'c8ef81949c82b7503bce99836ef86e499becea928b56759721d9b8a607e7a0e0'),
    (0x1D5F06C,0x1D5F098,'03e5c3fead539fa38b9949be8ae660dbbbd51780ea86c304de2a84b065136fa2'),
    (0x1D5F040,0x1D5F05C,'dab912227262f321a8279578acc4e3a2d0bbf73729bad8846f1fd66cac0cd218'),
    (0x1D497B8,0x1D497E0,'bc6e213ffd19cadddfda06f453345624aadcc9cc1ac344b509801eb87c46efaf'),
    (0x1D5E2B2,0x1D5E2DE,'fb3a66ea2f6548243ac63b07dc1ea0ff75932e45e503566f2acd3afdbedeea8a'),
)
RULES = (
    ('src/battle_util.c','7aa77ee929a02edebd76f388213d4d70d9d3aa7a1e65eebe1a2409d7300a4273'),
    ('src/battle_move_resolution.c','cc0a6af0c37621759fa633ab131e82c608ed032b52b1b5be25daa63dda1eb9de'),
)


def check():
    # The complete installed native ability check returns bool in r0. Its
    # native contact bool in r5 is consumed only by zero/nonzero comparisons
    # below this point, so 2 can mark a contact-ability bypass without new RAM.
    return _assemble([
        ('h',0x2800),('b',0,'native'),('h',0x2D00),('b',0,'native'),('h',0x2502),
        ('label','native'),('ldr',3,0x020241EA),('ldr',0,0x09D4869D),
        ('h',0x4700),
    ])


def finish():
    return _assemble([
        ('h',0x2D02),('b',1,'old'),
        # Max Guard exits before contact initializes r5. Explicit exclusion
        # preserves that early path even if its caller happened to have r5=2.
        ('ldr',0,0x02024218),('h',0x6800,0x7871,0x2330,0x4359,0x1840,0x78C0,0x2108,0x4208),
        ('b',1,'old'),('h',0x2400),
        ('label','old'),('h',0x0020,0xB005,0xBDF0),
    ])


def predicate():
    # r0=move, r1=actual attacker, r2=actual defender. Reuse the live native
    # move table/list, item-aware contact helper and effective ability helper.
    return _assemble([
        ('h',0xB5F0,0x0004,0x000D,0x0016),('ldr',7,0x02024218),
        ('h',0x683F,0x2330,0x4373,0x18FB,0x78D8,0x2108,0x4208),('b',1,'no'),
        ('h',0x2107,0x4208),('b',1,'single'),('h',0x7898,0x09C0),('b',1,'single'),
        ('ldr',0,0x0202433C),('h',0x0131,0x5C40,0x2101,0x4208),('b',0,'no'),
        ('label','single'),('ldr',1,0x09D487D8),('h',0x6809,0x200C,0x4360,0x1840,0x7A00,0x2102,0x4208),
        ('b',0,'no'),('h',0x0020),('ldr',1,0x09D487D4),('h',0x6809),*_call(0x09D5F041),
        ('h',0x2800),('b',1,'no'),('h',0x0028,0x21E5),*_call(0x09D497B9),
        ('h',0x2800),('b',1,'contact'),('h',0x0028),('ldr',1,381),*_call(0x09D497B9),
        ('h',0x2800),('b',0,'no'),('label','contact'),('h',0x0020,0x0029),*_call(0x09D5F065),
        ('h',0xBDF0),('label','no'),('h',0x2000,0xBDF0),('label','call'),('h',0x4718),
    ])


def damage(predicate_at):
    # First preserve the complete existing Z-Move test. A successful added
    # predicate enters the same native 0x400 multiply at603DA. The following
    # Max-Move test and the original rounding remain in their original order.
    return _assemble([
        ('h',0x9803),*_call(0x09D61ED1),('h',0x2800),('b',1,'done'),
        # Leave a native Max-Move success to the following original Max branch,
        # so a contact-marked Max move cannot receive both quarter multipliers.
        ('h',0x9803),*_call(0x09D61FA9),('h',0x2800),('b',0,'ability'),
        ('h',0x2000),('b',14,'done'),('label','ability'),
        ('h',0x9803,0x0029,0x0032),*_call(predicate_at),
        ('label','done'),('h',0x2800),('ldr',3,0x09D603D9),('h',0x4718),
        ('label','call'),('h',0x4718),
    ])


def programs(addresses):
    at={name:GBA_BASE+value for name,value in addresses.items()}
    result={'predicate':predicate(),'check':check(),'finish':finish(),'damage':damage(at['predicate'])}
    result['check']+=MAGIC+struct.pack('<4I',*(at[key] for key in NAMES))
    return result


def hook(site,target):
    value=struct.pack('<I',GBA_BASE+target+1)
    return bytes.fromhex('014b1847c046')+value if site&2 else bytes.fromhex('004b1847')+value


def _source(rom):
    if rom.sha256!=VERIFIED_SHA256:raise RomError('Champions protection source fingerprint differs')
    root=Path(__file__).resolve().parents[2]/'references/ue56-upstream'
    for path,digest in RULES:
        if hashlib.sha256((root/path).read_bytes()).hexdigest()!=digest:
            raise RomError('Champions protection fixed rule differs')
    for start,end,digest in DEPENDENCIES:
        if hashlib.sha256(rom.source[start:end]).hexdigest()!=digest:
            raise RomError('Champions protection native source dependency differs')


def _piercing_owner(rom):
    from .ability_summary_text import matches_text
    raw=rom.read(piercing_drill.HOOK,8);at=rom.pointer(piercing_drill.HOOK+4)-1
    data=piercing_drill.code()
    if ((at,at+len(data)) not in rom.allocations or raw!=piercing_drill.hook(at) or rom.read(at,len(data))!=data):
        raise RomError('Champions protection requires the complete existing Piercing Drill owner')
    names,descs=rom.pointer(0x1C0),rom.pointer(0x1C4)
    text=encode_text(piercing_drill.DESCRIPTION);desc=rom.pointer(descs+4*381)
    if (decode_text(rom.read(names+13*229,13))!='无形拳'
            or decode_text(rom.read(names+13*381,13))!='贯穿钻'
            or (desc,desc+len(text)) not in rom.allocations or not matches_text(rom,desc,text)):
        raise RomError('Champions protection existing ability identities or description differ')


def _dependencies(rom):
    _source(rom);_piercing_owner(rom)
    if not punching_glove.approved_references(rom):
        raise RomError('Champions protection requires the complete existing item-aware contact helper')
    # The common effective-ability getter already has its complete Mycelium
    # Might/Eelevate wrapper. Normalize that exact installed owner only.
    reuse_data,reuse_offsets=reuse._parts()
    reuse_at=rom.pointer(reuse.HOOKS[0]+4)-1
    if ((reuse_at,reuse_at+len(reuse_data)) not in rom.allocations
            or rom.read(reuse_at,len(reuse_data))!=reuse_data
            or any(rom.read(site,8)!=reuse.hook(reuse_at+offset)
                   for site,offset in zip(reuse.HOOKS,reuse_offsets))
            or rom.read(reuse.RECORD,2)!=reuse.RECORD_AFTER):
        raise RomError('Champions protection requires the complete existing native ability getter wrapper')
    for start,end,digest in DEPENDENCIES:
        data=bytearray(rom.read(start,end-start))
        for site,before in (*zip(HOOKS,BEFORE),(piercing_drill.HOOK,piercing_drill.BEFORE),*zip(reuse.HOOKS,reuse.BEFORE)):
            if start<=site and site+len(before)<=end:data[site-start:site-start+len(before)]=before
        for field in MOVE_ROOTS:
            if start<=field and field+4<=end:
                if rom.pointer(field)!=rom.pointer(0x1CC):
                    raise RomError('Champions protection live move-table root differs')
                data[field-start:field-start+4]=rom.source[field:field+4]
        if hashlib.sha256(data).hexdigest()!=digest:
            raise RomError('Champions protection native protection/contact/quarter path differs')
    # The native fully bypassing list retains its original complete encoding.
    base=rom.pointer(0x1D487D4)
    original=struct.unpack_from('<I',rom.source,0x1D487D4)[0]-GBA_BASE
    if base!=original or rom.read(base,10)!=rom.source[original:original+10]:
        raise RomError('Champions protection native full-bypass move list differs')


def authorize(rom):
    _source(rom)
    for site,before in zip(HOOKS,BEFORE):
        if rom.source[site:site+len(before)]!=before:raise RomError('Champions protection source hook differs')
        if not rom._writable(site,site+len(before)):
            rom.authorize(site,site+len(before),'Native Champions quarter protection and contact reactions')


def _owner(rom):
    _dependencies(rom)
    at=rom.pointer(CHECK+6)-1
    directory=rom.read(at+len(check()),20)
    if directory[:4]!=MAGIC:raise RomError('Champions protection complete runtime directory differs')
    addresses=dict(zip(NAMES,(p-GBA_BASE for p in struct.unpack('<4I',directory[4:]))))
    if addresses['check']!=at or len(set(addresses.values()))!=len(NAMES):
        raise RomError('Champions protection runtime identities overlap')
    for key,data in programs(addresses).items():
        start=addresses[key]
        if start<0 or start%4 or (start,start+len(data)) not in rom.allocations or rom.read(start,len(data))!=data:
            raise RomError('Champions protection complete owned '+key+' runtime differs')
    for site,key in zip(HOOKS,('check','finish','damage')):
        if rom.read(site,len(BEFORE[HOOKS.index(site)]))!=hook(site,addresses[key]):
            raise RomError('Champions protection native dispatch differs')
    return addresses


def approved_references(rom):
    try:
        addresses=_owner(rom)
        return {site+(6 if site&2 else 4):GBA_BASE+addresses[key]+1
                for site,key in zip(HOOKS,('check','finish','damage'))}
    except (RomError,ValueError,struct.error):return {}


def native_dependency_hooks(rom):
    if tuple(rom.read(a,len(b)) for a,b in zip(HOOKS,BEFORE))==BEFORE:return []
    _owner(rom)
    return list(zip(HOOKS,BEFORE))


def validate(project):
    rom=project.rom
    if tuple(rom.read(a,len(b)) for a,b in zip(HOOKS,BEFORE))==BEFORE:return []
    try:
        _owner(rom)
        return []
    except (RomError,ValueError,struct.error) as error:
        return [{'severity':'error','message':'Champions protection: '+str(error)}]


def install(project):
    rom=project.rom
    authorize(rom);_dependencies(rom)
    if tuple(rom.read(a,len(b)) for a,b in zip(HOOKS,BEFORE))!=BEFORE:
        raise RomError('Champions protection hooks are already edited')
    sizes={key:len(data) for key,data in programs(dict.fromkeys(NAMES,0)).items()}
    with rom.transaction('Reuse native quarter damage and contact shield reactions for Champions abilities'):
        addresses={key:_allocate_best(rom,size,0,len(rom.data)) for key,size in sizes.items()}
        for key,data in programs(addresses).items():rom.write(addresses[key],data)
        for site,key in zip(HOOKS,('check','finish','damage')):rom.write(site,hook(site,addresses[key]))
        issues=validate(project)
        if issues:raise RomError(issues[0]['message'])
    return {'abilities':[229,381],'addresses':addresses,'bytes':sum(sizes.values()),
            'largest_owner':max(sizes.values()),'protection_damage_multiplier':'0.25',
            'native_contact_retaliation':True,'native_z_max_quarter_preserved':True,
            'fixed_damage':'pinned upstream early-return path','new_ram_bytes':0}
