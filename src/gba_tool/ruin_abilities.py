"""Apply four Ruin abilities using the native per-battler stat calculation."""
from .gimmighoul_evolution import _assemble as _original_assemble
import struct

def _assemble(ins):
 data=bytearray(_original_assemble(ins));pos=0
 for op,*args in ins:
  if op=='b' and args[0]==14:
   v=struct.unpack_from('<H',data,pos*2)[0];delta=v&255
   if delta&128:delta|=0x700
   struct.pack_into('<H',data,pos*2,0xe000|delta)
  pos += len(args) if op=='h' else 0 if op=='label' else 2 if op=='bl' else 1
 return bytes(data)

# shortcut: reduction is rounded before other native stat modifiers; revisit when combining modifiers for exact generation-nine rounding.
def helper():
    return _assemble([
        ('h', 0xb570, 0x0004, 0x000d, 0x0016),  # stat, affected battler, ability
        ('ldr', 3, 0x0203f000), ('h', 0x0068, 0x5a1b, 0x42b3), ('b', 1, 'search'),
        ('h', 0x0028, 0x2100), ('ldr', 3, 0x09d45abd), ('bl', 'call'),
        ('h', 0x2800), ('b', 1, 'done'),
        ('label', 'search'), ('h', 0x0030, 0x2103, 0x2200),
        ('ldr', 3, 0x09d45985), ('bl', 'call'), ('h', 0x2800), ('b', 0, 'done'),
        ('h', 0x20c0, 0x0100, 0x0021), ('ldr', 3, 0x09d5e2c9), ('bl', 'call'),
        ('h', 0x0004), ('label', 'done'), ('h', 0x0020, 0xbd70),
        ('label', 'call'), ('h', 0x4718)])
def attack(helper_at):
 return _assemble([
 ('h',0xb50e,0x0021), # push r1,r2,r3,lr; subject r4
 ('ldr',3,492),('h',0x429e),('b',1,'normal'),('h',0x9909), # [sp+0x24], target
 ('label','normal'),('h',0x9b07,0x2b00),('b',1,'special'),('ldr',2,361),('b',14,'invoke'),
 ('label','special'),('ldr',2,359),('label','invoke'),('ldr',3,helper_at|1),('bl','call'),
 ('h',0xbc0e,0xbc08,0x469e,0x2100,0x0405,0x4770),('label','call'),('h',0x4718)])

def defense(helper_at):
 return _assemble([
 ('h',0xb50e,0x0021,0x2e00),('b',1,'special'),('ldr',2,360),('b',14,'invoke'),
 ('label','special'),('ldr',2,362),('label','invoke'),('ldr',3,helper_at|1),('bl','call'),
 ('h',0xbc0e,0xbc08,0x469e,0x9b03,0x0007,0x4770),('label','call'),('h',0x4718)])


from .ability_summary_text import _description_table, matches_text
from .adapters import decode_text, encode_text
from .dragonize import _allocate_best
from .rocky_payload import _bl, _bl_target
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256

HOOKS = (0x1D5F90A, 0x1D5FD30)
BEFORE = (bytes.fromhex('00210504'), bytes.fromhex('039b0700'))
ABILITIES = ((359, '灾祸之鼎', '降低其他特攻'),
             (360, '灾祸之剑', '降低其他防御'),
             (361, '灾祸之简', '降低其他攻击'),
             (362, '灾祸之玉', '降低其他特防'))
DESCRIPTIONS = {ident: f'在场其他宝可梦\n{stat}降25%，同特性除外'
                for ident, stat in ((359, '特攻'), (360, '防御'), (361, '攻击'), (362, '特防'))}


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or any(rom.source[at:at+4] != old for at, old in zip(HOOKS, BEFORE)):
        raise RomError('Ruin abilities require the verified native stat calculation')
    for at in HOOKS:
        if not rom._writable(at, at+4):
            rom.authorize(at, at+4, 'UE55 ruin stat calculation')



def attack_matches(rom, target, shared):
    expected = attack(GBA_BASE+shared)
    if (target,target+len(expected)) not in rom.allocations: return False
    if rom.read(target,len(expected)) == expected: return True
    from .purifying_salt_status import stat_timing_owner
    owner = stat_timing_owner(rom)
    return owner is not None and owner['attack'] == target and owner['shared'] == shared

def validate(project):
    rom = project.rom
    try:
        raw = tuple(rom.read(at, 4) for at in HOOKS)
        if raw == BEFORE:
            return []
        targets = [_bl_target(GBA_BASE+at, branch)-GBA_BASE for at, branch in zip(HOOKS, raw)]
        # The helper pointer is the final literal in both stubs.
        first = rom.read(targets[0], len(attack(0)))
        shared = struct.unpack_from('<I', first, len(first)-4)[0] - GBA_BASE - 1
        if not attack_matches(rom, targets[0], shared):
            raise RomError('Ruin attack or Purifying Salt extension differs')
        for target, payload in ((targets[1], defense(GBA_BASE+shared)),
                                (shared, helper())):
            if (target, target+len(payload)) not in rom.allocations or rom.read(target, len(payload)) != payload:
                raise RomError('Ruin code or allocation differs')
        names = project.ability_addition.layout['names']
        descriptions = project.ability_addition.layout['descriptions']
        for ident, name, description in ABILITIES:
            if decode_text(rom.read(names + 13*ident, 13)) != name:
                raise RomError('Ruin ability identity differs')
            text = rom.pointer(descriptions + 4*ident)
            expected = (encode_text(description), encode_text(DESCRIPTIONS[ident]))
            if not any((text, text + len(payload)) in rom.allocations and matches_text(rom, text, payload)
                       for payload in expected):
                raise RomError('Ruin ability description differs')
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity':'error', 'message':f'Ruin abilities: {error}'}]


def install(project):
    rom = project.rom
    authorize(rom)
    if tuple(rom.read(at, 4) for at in HOOKS) != BEFORE:
        raise RomError('Ruin abilities require untouched native stat hooks')
    names = project.ability_addition.layout['names']
    descriptions = project.ability_addition.layout['descriptions']
    for ident, name, _ in ABILITIES:
        if decode_text(rom.read(names + 13*ident, 13)) != name:
            raise RomError('Ruin ability identity differs')
    with rom.transaction('Reuse native attack and defense for four Ruin abilities'):
        shared = _allocate_best(rom, len(helper()), 0, len(rom.data))
        near = [_allocate_best(rom, len(build(GBA_BASE+shared)), at+4-(1<<22), at+4+(1<<22))
                for at, build in zip(HOOKS, (attack, defense))]
        rom.write(shared, helper())
        for hook, target, build in zip(HOOKS, near, (attack, defense)):
            rom.write(target, build(GBA_BASE+shared))
            rom.write(hook, _bl(GBA_BASE+hook, GBA_BASE+target))
        for ident, _, description in ABILITIES:
            text = encode_text(description)
            target = _allocate_best(rom, len(text), 0, len(rom.data))
            rom.write(target, text)
            rom.write_pointer(descriptions + 4*ident, target)
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'helper': shared, 'stubs': near, 'abilities':[x[0] for x in ABILITIES]}


def install_descriptions(project):
    from .icon_space_compaction import _references

    rom = project.rom
    table = _description_table(project)
    if tuple(rom.read(at, 4) for at in HOOKS) == BEFORE or validate(project):
        raise RomError('Ruin descriptions require the installed four-ability stat modifier')
    changes = []
    for ident, _, description in ABILITIES:
        cell = table + 4 * ident
        start = rom.pointer(cell)
        original = encode_text(description)
        old = (start, start + len(original))
        if old not in rom.allocations or rom.read(start, len(original)) != original:
            raise RomError(f'Original Ruin description owner differs for ability {ident}')
        changes.append((ident, cell, old, encode_text(DESCRIPTIONS[ident])))
    spans = [old for _, _, old, _ in changes]
    expected = {cell: GBA_BASE + start for _, cell, (start, _), _ in changes}
    if len(set(spans)) != len(changes) or dict(_references(rom.data, spans)) != expected:
        raise RomError('Unreviewed reference into a Ruin ability description')

    addresses = {}
    with rom.transaction('Explain the four Ruin abilities in the native summary'):
        for ident, cell, _, payload in changes:
            target = _allocate_best(rom, len(payload), 0, len(rom.data))
            rom.write(target, payload)
            rom.write_pointer(cell, target)
            addresses[ident] = target
        for start, end in spans:
            rom.release(start, end)
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'descriptions': DESCRIPTIONS, 'addresses': addresses,
            'allocated_bytes': sum(len(payload) for _, _, _, payload in changes),
            'released_bytes': sum(end - start for start, end in spans)}


