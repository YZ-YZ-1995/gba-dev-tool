"""Species-based Booster Energy, mask and Mega protection through native item gates.

The existing raw hold-effect, Sticky Hold, mail and form-item checks still run.
The native consumption opcode is unchanged. No battle state or assets are added.
"""
import hashlib
from pathlib import Path
import re
import struct

from . import gen9
from .adapters import decode_text
from .dragonize import _allocate_best
from .item_addition import item_layout, ITEM_STRIDE
from .item_numbering import current_id
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call

ITEM, EFFECT = 833, 225
GATE, TRANSFER = 0x1D4BEF0, 0x1D4B894
HOOKS = (GATE, TRANSFER)
BEFORE = (bytes.fromhex('2000fff797ff0028'), bytes.fromhex('58231a004a4370b5'))
MAGIC = b'BSTRV1\0\0'
MASK_MAGIC = b'OGRGATE\0'
MASK_DIRECTORY = struct.Struct('<II')
MASK_RECEIVER_CALLERS = (0x09D53A83, 0x09D53A93, 0x09D65343, 0x09D56253)
MEGA_MAGIC = b'MEGAOFF\0'
MEGA_DIRECTORY = struct.Struct('<II')
MEGA_EFFECT = 0x8B
MEGA_Z_MIN, MEGA_Z_MAX = 1181, 1183
MEGA_EXCEPTIONS = (693, 702)  # Ultimate Stone and Wishing Star, beyond Champions Mega rules.
KNOCK_OFF_CALLERS = (0x09D5F707, 0x09D5642F)
GET_FORM_ROWS, NATIVE_ITEM_TABLE = 0x09D45239, 0x080001C8
SPECIES = (*range(1278,1290),1299,1300,1303,1304,*range(1314,1318))
RULES = (
    ('src/battle_util.c','7aa77ee929a02edebd76f388213d4d70d9d3aa7a1e65eebe1a2409d7300a4273'),
    ('src/battle_script_commands.c','9579fa769ca54d9851f819d7c45d665179ac2cb6fc6a93ad58fa69a7cf583bc7'),
    ('src/battle_move_resolution.c','cc0a6af0c37621759fa633ab131e82c608ed032b52b1b5be25daa63dda1eb9de'),
    ('src/data/pokemon/species_info/gen_9_families.h','652cb3d1bbf2968d2e91a8ff7cad7274b15ac8fce3708efc3158c261b23217c1'),
)
MEGA_DEPENDENCIES = (
    (0x1D45238, 0x1D45248, '869768bfdf101e4e75397f1107aed9d2796d69031998397d552eee03dac3e765'),
    (0x1D686A4, 0x1D68734, '9463cfdde8fdd9f97039ac3b17b660474fe95a2295018a56b993454f3cce9211'),
)
DEPENDENCIES = (
    (0x1D4BE24,0x1D4BE54,'e01c36e6a295f005a7ba8e54499ec3ac0f4382600fc2496e3923c67e140e34e9'),
    (0x1D4BE78,0x1D4BFD0,'3da0f2e87ab0e1082d11f6928d8c4929e9d6a2d86b668b088c3c23c546cf2a53'),
    (0x1D4B804,0x1D4B8C0,'62d6f02879084f337a9e0816ff14793c8280338bd42912c4e34653c90399cba8'),
    (0x1D53A58,0x1D53A98,'2ee60e7a3e6178d145cd6593fb32bd9bb159985603a64ad83fd23e803f7faa32'),
    (0x1D56238,0x1D5625A,'9571b78d3f1ad8a7beaea1ff30acc682da59083fafbf3c0644c9f0fc7a84f9e0'),
    (0x1D56414,0x1D56434,'4f8bef4d8848e8d920f750360bd5720091dde50adf13e30a1fc82523e3be7c19'),
    (0x1D5F09C,0x1D5F0B8,'e24d3bcac6fa402c97428da45735e460c40f018932a1df483eca37d3926a826d'),
    (0x1D5F6EC,0x1D5F716,'b99357f5e74caf26aaf977e948fd389dd4546ea0e3a1cdfd5a82545227d41426'),
    (0x1D651C2,0x1D651EE,'4cecd88758b5c6b0c5cb3b73919bac413ffa96fc1c4f1e6c9cdf3f0a7f84bf97'),
    (0x1D6527E,0x1D6528E,'423a9f500d8f68f31cefe76f4da0a60c1878b3aa15cf601e50879a7429865af1'),
    (0x1D65318,0x1D65368,'ebafdf6c16bf65851938383dc00b5702d8d182ac35e9511ce25cc8e4cbcc5b62'),
    (0x1D710D2,0x1D71106,'47c1e42b2b444b86739eecbb7db19ea85e0e4b81dd5f17a5ceffe2cd0b7ef53c'),
    (0x1D474DC,0x1D47508,'4555a791a5536345ce50826e3fe47519e763849b32637582338247cd00650004'),
    (0x1D47892,0x1D478AE,'104d5be9683f69afd5062c0a1a2dd4e10478b4b4804a8114459099897dc4f3d8'),
    (0xD74DC,0xD74FC,'50bf5983df8dd0006d4f4a8fb03ab71219f687cc6cba6cc4c8e3fdbda4888ffa'),
)


def pair():
    # r0/r1 are actual battler indices. Read the current native species, which
    # also gives the pinned rule after Transform. No ability lookup is involved.
    return _assemble([
        ('h',0x2258,0x4350,0x4351),('ldr',3,0x02024084),
        ('h',0x5A18,0x5A59),('ldr',2,1278),('h',0x1A80,0x1A89,0x2202),
        ('label','next'),('h',0x280B),('b',9,'blocked'),
        ('h',0x3815,0x2801),('b',9,'blocked'),
        ('h',0x3804,0x2801),('b',9,'blocked'),
        ('h',0x380B,0x2803),('b',9,'blocked'),
        ('h',0x0008,0x3A01),('b',1,'next'),('h',0x2001,0x4770),
        ('label','blocked'),('h',0x2000,0x4770),
    ])


def gate(pair_at):
    # Native BE78 already owns its 40-byte frame. Its original LR is at +36.
    # Native BE24 remains the first operation, including its raw-effect getter.
    return _assemble([
        ('h',0x0020),*_call(0x09D4BE25),('h',0x2800),('b',0,'done'),
        ('ldr',1,ITEM),('h',0x428E),('b',1,'done'),
        ('h',0x9B09,0x0021),('ldr',2,0x09D65289),('h',0x4293),('b',0,'check'),
        ('ldr',2,0x09D710F1),('h',0x4293),('b',0,'check'),
        ('ldr',2,0x09D5F707),('h',0x4293),('b',1,'script'),
        # Knock Off's native damage API receives attacker in r2, saved at its
        # caller's SP+12. Its defender is native BE78's r4. Global selectors can
        # refer to another simulated battler during damage/AI calculations.
        ('h',0x990D),('b',14,'check'),
        ('label','script'),('ldr',2,0x0202420B),('h',0x7811,0x42A1),('b',1,'check'),
        ('h',0x7851),('label','check'),('h',0x0020),*_call(pair_at),
        ('label','done'),('h',0x2800),('ldr',3,0x09D4BEF9),('h',0x4718),
        ('label','call'),('h',0x4718),
    ])


def transfer(pair_at):
    # Native receiver/donor helper is also used by Pickpocket, Magician and
    # Symbiosis. Its caller's actual battlers are retained through the check.
    return _assemble([
        ('h',0xB503,0x2258,0x434A),('ldr',3,0x020240B2),('h',0x5AD2),
        ('ldr',3,ITEM),('h',0x429A),('b',1,'old'),
        *_call(pair_at),('h',0x2800),('b',1,'old'),
        ('h',0xBC0B,0x2000,0x4718),
        ('label','old'),('h',0xBC07,0x4696,0x2358,0x001A,0x434A,0xB570),
        ('ldr',4,0x09D4B89D),('h',0x4720),('label','call'),('h',0x4718),
    ])


PAIR_OFFSET = 16
GATE_OFFSET = PAIR_OFFSET+len(pair())
TRANSFER_OFFSET = GATE_OFFSET+len(gate(0))
SIZE = TRANSFER_OFFSET+len(transfer(0))


def program(at):
    base=GBA_BASE+at
    return (MAGIC+struct.pack('<4H',SIZE,PAIR_OFFSET,GATE_OFFSET,TRANSFER_OFFSET)
            +pair()+gate(base+PAIR_OFFSET)+transfer(base+PAIR_OFFSET))


def hook(target):
    return bytes.fromhex('004b1847')+struct.pack('<I',GBA_BASE+target+1)


def mask_pair():
    from .native_ogerpon_masks import SPECIES as OGERPON
    return _assemble([
        ('h', 0x2258, 0x4350, 0x4351), ('ldr', 3, 0x02024084),
        ('h', 0x5A18, 0x5A59), ('ldr', 2, OGERPON),
        ('h', 0x4290), ('b', 0, 'block'),
        ('h', 0x4291), ('b', 0, 'block'),
        ('h', 0x2001, 0x4770), ('label', 'block'), ('h', 0x2000, 0x4770),
    ])


def mask_gate(previous, pair_at):
    from .native_ogerpon_masks import MASKS
    return _assemble([
        ('ldr', 3, min(MASKS)), ('h', 0x1AF3, 0x2B00 | (len(MASKS) - 1)),
        ('b', 8, 'original'),
        ('h', 0x0020), *_call(0x09D4BE25), ('h', 0x2800), ('b', 0, 'done'),
        # The native holder is r4. Only moves that pass the item to another
        # battler also use the counterparty. Knock Off and Fling check r4 only.
        ('h', 0x0020, 0x0021, 0x9A09),
        *(entry for lr in MASK_RECEIVER_CALLERS
          for entry in (('ldr', 3, lr), ('h', 0x429A), ('b', 0, 'both'))),
        ('b', 14, 'check'),
        ('label', 'both'), ('ldr', 2, 0x0202420B), ('h', 0x7811, 0x42A1),
        ('b', 1, 'check'), ('h', 0x7851),
        ('label', 'check'), *_call(pair_at),
        ('label', 'done'), ('h', 0x2800), ('ldr', 3, 0x09D4BEF9), ('h', 0x4718),
        ('label', 'original'), ('ldr', 3, GBA_BASE + previous + GATE_OFFSET + 1), ('h', 0x4718),
        ('label', 'call'), ('h', 0x4718),
    ])


def mask_transfer(previous, pair_at):
    from .native_ogerpon_masks import MASKS
    return _assemble([
        ('h', 0xB503, 0x2258, 0x434A), ('ldr', 3, 0x020240B2), ('h', 0x5AD2),
        ('ldr', 3, min(MASKS)), ('h', 0x1AD2, 0x2A00 | (len(MASKS) - 1)),
        ('b', 8, 'original'),
        *_call(pair_at), ('h', 0x2800), ('b', 1, 'original'),
        ('h', 0xBC0B, 0x2000, 0x4718),
        ('label', 'original'), ('h', 0xBC07, 0x4696),
        ('ldr', 3, GBA_BASE + previous + TRANSFER_OFFSET + 1), ('h', 0x4718),
        ('label', 'call'), ('h', 0x4718),
    ])


def mask_programs(gate_at, transfer_at, previous):
    directory_size = len(MASK_MAGIC) + MASK_DIRECTORY.size
    pair_at = GBA_BASE + gate_at + len(mask_gate(0, 0)) + directory_size
    return (mask_gate(previous, pair_at) + MASK_MAGIC
            + MASK_DIRECTORY.pack(previous, transfer_at) + mask_pair(),
            mask_transfer(previous, pair_at))


def mega_gate(previous, matcher):
    # Native r5/r6/r7 are the current holder's species, raw item and raw effect.
    # Other users of the shared item gate keep the entire previous rule.
    # The Champions battle test in Smogon post 11035208 confirms that a
    # compatible attacker can still remove the item from an incompatible holder.
    return _assemble([
        ('h', 0x2F00 | MEGA_EFFECT), ('b', 1, 'original'), ('h', 0x9909),
        ('ldr', 0, KNOCK_OFF_CALLERS[0]), ('h', 0x4281), ('b', 0, 'knock'),
        ('ldr', 0, KNOCK_OFF_CALLERS[1]), ('h', 0x4281), ('b', 1, 'original'),
        ('label', 'knock'),
        *(entry for item in MEGA_EXCEPTIONS
          for entry in (('ldr', 0, item), ('h', 0x4286), ('b', 0, 'original'))),
        ('ldr', 3, GBA_BASE + matcher + 1), ('h', 0x4718),
        ('label', 'original'), ('h', 0x0031), ('ldr', 3, GBA_BASE + previous + 1), ('h', 0x4718),
    ])


def mega_matcher(previous, minimum=MEGA_Z_MIN):
    return _assemble([
        # Match the holder's native five 8-byte evolution rows, including
        # same-ID Mega profiles and species which share the same Mega Stone.
        ('h', 0x0028), *_call(GET_FORM_ROWS), ('h', 0x1C01, 0x3128),
        ('label', 'row'), ('h', 0x8802, 0x2AFB), ('b', 1, 'next'),
        ('h', 0x8842, 0x4296), ('b', 0, 'original'),
        ('label', 'next'), ('h', 0x3008, 0x4288), ('b', 1, 'row'),
        # The held row contains the actual Mega species. A distinct, already
        # evolved form has method 0xFF. For the three alternate Z profiles,
        # the same reverse row also identifies the compatible ordinary form.
        ('ldr', 0, NATIVE_ITEM_TABLE), ('h', 0x6800, 0x232C, 0x4373, 0x18C0, 0x3028, 0x8801),
        ('h', 0x2900), ('b', 0, 'allow'),
        ('h', 0x0008), *_call(GET_FORM_ROWS), ('h', 0x8803, 0x2BFF), ('b', 1, 'allow'),
        ('h', 0x42A9), ('b', 0, 'original'),
        ('ldr', 3, minimum), ('h', 0x1AF3, 0x2B00 | (MEGA_Z_MAX - MEGA_Z_MIN)),
        ('b', 8, 'allow'), ('h', 0x8883, 0x42AB), ('b', 0, 'original'),
        ('label', 'allow'), ('h', 0x2001, 0x2800), ('ldr', 3, 0x09D4BEF9), ('h', 0x4718),
        ('label', 'original'), ('h', 0x0031), ('ldr', 3, GBA_BASE + previous + 1), ('h', 0x4718),
        ('label', 'call'), ('h', 0x4718),
    ])


def mega_programs(previous, matcher, minimum=MEGA_Z_MIN):
    return (
        mega_gate(previous, matcher) + MEGA_MAGIC + MEGA_DIRECTORY.pack(previous, matcher),
        mega_matcher(previous, minimum),
    )


def _rules():
    root=Path(__file__).resolve().parents[2]/'references/ue56-upstream'
    for path,digest in RULES:
        if hashlib.sha256((root/path).read_bytes()).hexdigest()!=digest:
            raise RomError('Booster Energy fixed source rule differs')
    text=(root/RULES[-1][0]).read_text(encoding='utf8')
    blocks=re.findall(r'\[(SPECIES_[A-Z0-9_]+)\]\s*=\s*\{(.*?)(?=\n\s*\[SPECIES_|\Z)',text,re.S)
    flagged={symbol for symbol,body in blocks if re.search(r'\.isParadox\s*=\s*TRUE',body)}
    rows={1200+row['national_dex']-906:row for row in gen9.load_pack()['species']
          if row['source_symbol'] in flagged}
    if len(flagged)!=20 or tuple(rows)!=SPECIES:
        raise RomError('Booster Energy fixed Paradox species mapping differs')
    return rows


def _dependencies(rom,current=True):
    if rom.sha256!=VERIFIED_SHA256:
        raise RomError('Booster Energy source fingerprint differs')
    rows=_rules()
    for start,end,digest in DEPENDENCIES:
        if hashlib.sha256(rom.source[start:end]).hexdigest()!=digest:
            raise RomError('Booster Energy native source dependency differs')
        if current:
            data=bytearray(rom.read(start,end-start))
            for site,before in zip(HOOKS,BEFORE):
                if start<=site and site+8<=end:data[site-start:site-start+8]=before
            if hashlib.sha256(data).hexdigest()!=digest:
                raise RomError('Booster Energy native item-gate dependency differs')
    if not current:return
    names=rom.pointer(0x144)
    if not any(a==names and b>=names+1320*11 for a,b in rom.allocations):
        raise RomError('Booster Energy requires the owned species name table')
    for ident,row in rows.items():
        if decode_text(rom.read(names+ident*11,11)).strip()!=row['name']:
            raise RomError('Booster Energy installed Paradox species ID differs')
    items,count=item_layout(rom)
    row=rom.read(items+ITEM*ITEM_STRIDE,ITEM_STRIDE)
    if (count<=ITEM-800 or struct.unpack_from('<H',row,14)[0]!=ITEM or row[18]!=EFFECT
            or decode_text(row[:14]).strip()!='驱劲能量'):
        raise RomError('Booster Energy requires item 833 with its raw hold effect')


def authorize(rom):
    # Source-only authorization also runs before a cold journal replay.
    _dependencies(rom,current=False)
    for site,before in zip(HOOKS,BEFORE):
        if rom.source[site:site+8]!=before:raise RomError('Booster Energy source hook differs')
        if not rom._writable(site,site+8):
            rom.authorize(site,site+8,'Native Booster Energy item-transfer protection')


def _mega_dependencies(rom):
    for start, end, digest in MEGA_DEPENDENCIES:
        if (hashlib.sha256(rom.source[start:end]).hexdigest() != digest
                or hashlib.sha256(rom.read(start, end-start)).hexdigest() != digest):
            raise RomError('Knock Off Mega Stone native dependency differs')
    items, _ = item_layout(rom)
    if rom.pointer(NATIVE_ITEM_TABLE-GBA_BASE) != items:
        raise RomError('Knock Off and Mega selection use different item tables')


def _mega_previous(rom, gate_at):
    directory = gate_at + len(mega_gate(0, 0))
    if rom.read(directory, len(MEGA_MAGIC)) != MEGA_MAGIC:
        return gate_at
    previous, matcher = MEGA_DIRECTORY.unpack(rom.read(directory+len(MEGA_MAGIC), MEGA_DIRECTORY.size))
    if len({gate_at, previous, matcher}) != 3:
        raise RomError('Knock Off Mega Stone runtime addresses overlap')
    for start, expected in zip((gate_at, matcher), mega_programs(previous, matcher, current_id(rom, MEGA_Z_MIN))):
        if (start % 4 or (start, start+len(expected)) not in rom.allocations
                or rom.read(start, len(expected)) != expected):
            raise RomError('Knock Off complete Mega Stone rule differs')
    _mega_dependencies(rom)
    return previous


def _owner(rom):
    _dependencies(rom)
    gate_at = rom.pointer(GATE + 4) - 1
    if rom.read(GATE, 8) != hook(gate_at):
        raise RomError('Native item protection gate differs')
    gate_at = _mega_previous(rom, gate_at)
    transfer_at = rom.pointer(TRANSFER + 4) - 1
    at = gate_at - GATE_OFFSET
    if (at, at + SIZE) in rom.allocations and rom.read(at, SIZE) == program(at):
        if rom.read(TRANSFER, 8) == hook(at + TRANSFER_OFFSET):
            return at

    from .native_ogerpon_masks import MASKS, recognized
    directory = gate_at + len(mask_gate(0, 0))
    if rom.read(directory, len(MASK_MAGIC)) != MASK_MAGIC:
        raise RomError('Booster Energy complete owned runtime or item gates differ')
    at, saved_transfer = MASK_DIRECTORY.unpack(rom.read(directory + len(MASK_MAGIC), MASK_DIRECTORY.size))
    if (saved_transfer != transfer_at or (at, at + SIZE) not in rom.allocations
            or rom.read(at, SIZE) != program(at) or not recognized(rom, min(MASKS))):
        raise RomError('Ogerpon mask gates require the owned Booster runtime and mask items')
    if rom.read(TRANSFER, 8) != hook(transfer_at):
        raise RomError('Ogerpon mask transfer gate differs')
    for start, expected in zip((gate_at, transfer_at), mask_programs(gate_at, transfer_at, at)):
        if (start % 4 or (start, start + len(expected)) not in rom.allocations
                or rom.read(start, len(expected)) != expected):
            raise RomError('Ogerpon complete mask item gates differ')
    return at


def approved_references(rom):
    try:
        _owner(rom)
        return {site + 4: GBA_BASE + rom.pointer(site + 4) for site in HOOKS}
    except (ValueError,RomError,struct.error):return {}


def validate(project):
    if tuple(project.rom.read(a,8) for a in HOOKS)==BEFORE:return []
    try:
        _owner(project.rom)
        return []
    except (ValueError,RomError,struct.error) as error:
        return [{'severity':'error','message':'Booster Energy protection: '+str(error)}]


def install(project):
    rom=project.rom
    authorize(rom)
    _dependencies(rom)
    if tuple(rom.read(a,8) for a in HOOKS)!=BEFORE:
        raise RomError('Booster Energy item gates are already edited')
    with rom.transaction('Protect Paradox Booster Energy through native item-transfer gates'):
        at=_allocate_best(rom,SIZE,0,len(rom.data))
        rom.write(at,program(at))
        rom.write(GATE,hook(at+GATE_OFFSET))
        rom.write(TRANSFER,hook(at+TRANSFER_OFFSET))
        issues=validate(project)
        if issues:raise RomError(issues[0]['message'])
    return {'runtime':at,'runtime_bytes':SIZE,'item':ITEM,'paradox_species':list(SPECIES),
            'native_consumption':'unchanged','extra_ram':0}


def extend_for_ogerpon(project):
    from .native_ogerpon_masks import MASKS, recognized
    rom = project.rom
    previous = _owner(rom)
    if rom.read(GATE, 8) != hook(previous + GATE_OFFSET) or not recognized(rom, min(MASKS)):
        raise RomError('Mask protection requires the original Booster gates and installed masks')
    sizes = tuple(map(len, mask_programs(0, 0, previous)))
    with rom.transaction('Protect held Ogerpon masks through the native item gates'):
        starts = tuple(_allocate_best(rom, size, 0, len(rom.data)) for size in sizes)
        for site, start, code in zip(HOOKS, starts, mask_programs(*starts, previous)):
            rom.write(start, code)
            rom.write(site, hook(start))
        _owner(rom)
    return {'items': list(MASKS), 'runtime_bytes': sum(sizes), 'extra_ram': 0}


def extend_for_champions_knock_off(project):
    rom = project.rom
    authorize(rom)
    _owner(rom)
    _mega_dependencies(rom)
    previous = rom.pointer(GATE + 4) - 1
    if _mega_previous(rom, previous) != previous:
        raise RomError('Knock Off Mega Stone rule is already installed')
    gate_size, matcher_size = tuple(map(len, mega_programs(0, 0)))
    with rom.transaction('Use Champions Mega Stone holder rule for Knock Off'):
        matcher = _allocate_best(rom, matcher_size, 0, len(rom.data))
        gate_at = _allocate_best(rom, gate_size, 0, len(rom.data))
        gate_code, matcher_code = mega_programs(previous, matcher, current_id(rom, MEGA_Z_MIN))
        rom.write(gate_at, gate_code)
        rom.write(matcher, matcher_code)
        rom.write(GATE, hook(gate_at))
        _owner(rom)
    return {'gate': gate_at, 'matcher': matcher, 'runtime_bytes': gate_size+matcher_size, 'extra_ram': 0}
