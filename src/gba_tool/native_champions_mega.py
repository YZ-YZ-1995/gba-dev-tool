"""Stone-specific Mega battle profiles over existing native appearances."""
import hashlib
from pathlib import Path
import struct

from . import aura_guard
from .adapters import decode_text, encode_text
from .dragonize import _allocate_best
from .item_addition import ITEM_TABLE, ITEM_STRIDE, VERIFIED_TEMPLATE, item_layout
from .item_numbering import MOVED, current_id, is_compact, legacy_id
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .validation import rom_proof
from .wind_abilities import _assemble, _call, _jump


# Held item, source species, existing Mega, ability, HP/Atk/Def/Spe/SpA/SpD/types.
FORMS = {
    1181: (376, 936, 79, bytes((65,154,60,151,75,60,17,7))),
    1182: (498, 946, 26, bytes((108,130,85,151,141,85,16,16))),
    1183: (501, 947, aura_guard.ABILITY, bytes((70,100,70,151,164,70,1,8))),
}
LUCARIO_STONE = 1183
V1_ITEMS = (1181,1182)
V2_ITEMS = (*V1_ITEMS,LUCARIO_STONE)
NAMES = {1181:'阿勃梭鲁石Z', 1182:'烈咬陆鲨石Z', 1183:'路卡利欧石Z'}
DESCRIPTIONS = {
    1181:'阿勃梭鲁持有时可超级进化为Z形态，沿用原有超级进化外观。',
    1182:'烈咬陆鲨持有时可超级进化为Z形态，沿用原有超级进化外观。',
    1183:'路卡利欧持有时可超级进化为Z形态，沿用原有超级进化外观。',
}
ORIGINAL_STONES = {1181:338, 1182:347, 1183:348}
CALCULATE, COMMIT, ARRIVE = 0x68D10, 0x1D5BA8C, 0x4C9A8
HOOKS = (CALCULATE, COMMIT, ARRIVE)
BEFORE = tuple(bytes.fromhex(value) for value in ('b93af009','fd22294b1a70f73a','30785af041f80006'))
MONS, ABILITIES, BATTLE = 0x02024084, 0x0203F000, 0x02024218
GET_MON_DATA, STOCK_CALC, CALC_CONTINUE = 0x0806A519, 0x09F03AB9, 0x09F03AEF
PARTS = ('calculate','projected','match','types','commit','arrive','profiles','absol_text','garchomp_text')
TEXT_PARTS = {1181:'absol_text', 1182:'garchomp_text', 1183:'lucario_text'}
ART_ITEMS = {key: item for item, key in TEXT_PARTS.items()}
ART_SPECIES = {'absol_text': '阿勃梭鲁', 'garchomp_text': '烈咬陆鲨', 'lucario_text': '路卡利欧'}
PARTS_V2 = (*PARTS,TEXT_PARTS[LUCARIO_STONE])
REVISIONS = {
    V1_ITEMS: (PARTS,b'MEGAZ01\0',struct.Struct('<9I')),
    V2_ITEMS: (PARTS_V2,b'MEGAZ02\0',struct.Struct('<10I')),
}
PROFILE = struct.Struct('<3H8s')
DEPENDENCIES = (
    (0x68D0C,0x68D10),        # Original CalculateMonStats indirect entry.
    (0x1F03AB8,0x1F03CF2),    # Shared original stat calculator/Hero continuation.
    (0x1D5BA78,0x1D5BA8C),   # Original committed form-change call.
    (0x1D5BA94,0x1D5BAC0),   # Original post-form native presentation.
    (0x1D6C474,0x1D6C4FC),   # Original active and party form updates.
    (0x1D6AC90,0x1D6ADBC),   # Effective item and target lookup.
    (0x1D6ADD4,0x1D6AE78),   # Key Stone, once-per-battle and menu selection.
    (0x1D0014C,0x1D001AC),   # Classic Mega reversion and stat recalculation.
    (0x4C9B0,0x4C9BA),       # Original switch data continuation.
)
SOURCE = Path(__file__).resolve().parents[2] / 'references/ue56-upstream'
SOURCE_HASHES = {
    'src/data/pokemon/species_info/gen_3_families.h':'d170eba0c1aa2ed8d4c613868b4734b05fb85bd0288c7539c98968f7637bcd7e',
    'src/data/pokemon/species_info/gen_4_families.h':'3b6b6c30d7b1aa12e0576fc530e37b3885131fd601fcd9e4353ca19c1b0e3cae',
    'src/data/pokemon/form_change_tables.h':'5eb4f849b1d9668e905338ddf2c2b6e1e21e56da9c9717676efb75ee05d48ee2',
}


def _tail(address):
    return [('ldr',3,address|1),('h',0x4718)]


def _finish():
    return [('label','call'),('h',0x4718)]


def match_code(table):
    # r0 species and r1 stone -> matching profile, or zero.
    return _assemble([
        ('ldr',2,table),('label','next'),('h',0x8813,0x2B00),('b',0,'none'),
        ('h',0x4298),('b',1,'advance'),('h',0x8853,0x4299),('b',0,'found'),
        ('label','advance'),('h',0x3200|PROFILE.size),('b',14,'next'),
        ('label','found'),('h',0x0010,0x4770),('label','none'),('h',0x2000,0x4770),
    ])


def calculate_code(match, projected, items=V1_ITEMS):
    candidates = []
    for item in items[:-1]:
        candidates.extend((('ldr',1,FORMS[item][1]),('h',0x428D),('b',0,'stone')))
    candidates.extend((('ldr',1,FORMS[items[-1]][1]),('h',0x428D),('b',1,'old')))
    return _assemble([
        ('h',0xB570,0x0004),('ldr',0,BATTLE),('h',0x6800,0x2800),('b',0,'old'),
        ('h',0x0020,0x210B,0x2200),*_call(GET_MON_DATA),('h',0x0005),
        *candidates,
        ('label','stone'),('h',0x0020,0x210C,0x2200),*_call(GET_MON_DATA),
        ('h',0x0001,0x0028),*_call(match),('h',0x2800),('b',0,'old'),
        ('h',0x1D81,0x002A,0x0020,0xBC70,0xBC08,0x469E),*_tail(projected),
        ('label','old'),('h',0x0020,0xBC70,0xBC08,0x469E),*_tail(STOCK_CALC),
        *_finish(),
    ])


def projected_code():
    # r0 Pokemon*, r1 alternate base row, r2 existing Mega ID. As in the Hero
    # path, stock stat code uses both the row and a virtual table base.
    return _assemble([
        ('h',0xB5F0,0x4644,0x465F,0x4656,0x464D,0xB4F0,0xB087,0x4680),
        ('h',0x9201,0x00D4,0x9100,0x1AA3,0x009B,0x1ACB,0x9302),
        *_tail(CALC_CONTINUE),
    ])


def types_code(match):
    # r0 BattlePokemon*, r1 battler and r2 the species just committed/loaded.
    return _assemble([
        ('h',0xB570,0x0004,0x000D,0x0016,0x8DE1,0x0030),*_call(match),
        ('h',0x2800),('b',0,'done'),('h',0x0021,0x3120,0x7B02,0x704A,0x7B42,0x708A),
        ('h',0x8882,0x0069),('ldr',3,ABILITIES),('h',0x525A),
        ('label','done'),('h',0xBD70),*_finish(),
    ])


def commit_code(types):
    # r0 is the updated BattlePokemon*, r4 the battler, r6 the target form.
    return _assemble([
        ('h',0xB407,0x0021,0x0032),*_call(types),('h',0xBC07,0x22FD),
        ('ldr',3,0x02022F58),('h',0x701A,0x3AF7),*_jump(0x09D5BA95),*_finish(),
    ])


def arrive_code(types):
    # The switch command has just imported the new battler and cached ability.
    return _assemble([
        ('h',0x7831,0x2058,0x4348),('ldr',2,MONS),('h',0x1880,0x8802),*_call(types),
        ('h',0x7830),*_call(0x080A6A31),('h',0x0600),*_jump(0x0804C9B1),*_finish(),
    ])


def programs(at, items=V1_ITEMS, *, compact=False):
    parts,magic,directory = REVISIONS[items]
    profiles = []
    descriptions = {}
    for item in items:
        _,target,ability,stats = FORMS[item]
        profiles.append(PROFILE.pack(target,MOVED[item] if compact else item,ability,stats))
        descriptions[TEXT_PARTS[item]] = encode_text(DESCRIPTIONS[item])
    result = {
        'calculate':calculate_code(at['match'],at['projected'],items), 'projected':projected_code(),
        'match':match_code(at['profiles']), 'types':types_code(at['match']),
        'commit':commit_code(at['types']), 'arrive':arrive_code(at['types']),
        'profiles':b''.join(profiles) + b'\0\0', **descriptions,
    }
    result['calculate'] += magic + directory.pack(*(at[key] for key in parts))
    return result


def _hooks(at):
    return (struct.pack('<I',at['calculate']+1),
            *(bytes.fromhex('004b1847')+struct.pack('<I',at[key]+1) for key in ('commit','arrive')))


def _dependencies(rom):
    if (rom.sha256 != VERIFIED_SHA256
            or tuple(rom.source[at:at+len(raw)] for at,raw in zip(HOOKS,BEFORE)) != BEFORE):
        raise RomError('Champions Mega requires the verified native calculator and form paths')
    feraligatr_view = None
    for start,end in DEPENDENCIES:
        current = rom.read(start, end - start)
        if start == 0x1D6ADD4 and current != rom.source[start:end]:
            from .native_terastal_selection import selector_view
            current = selector_view(rom)
        if start == 0x1F03AB8 and current != rom.source[start:end]:
            from . import native_oinkologne_form as oinkologne
            current = oinkologne.stat_calculator_view(rom)
        if current != rom.source[start:end] and start in (0x4C9B0, 0x1D6AC90, 0x1D0014C):
            if feraligatr_view is None:
                from . import native_mega_feraligatr as feraligatr
                if feraligatr.native_dependency_hooks(rom):
                    feraligatr_view = feraligatr._NativeView(rom)
            if feraligatr_view is not None:
                current = feraligatr_view.read(start, end - start)
        if current != rom.source[start:end]:
            raise RomError(f'Champions Mega native dependency differs at {start:#x}')


def _check_rows(rom, installed, items=V1_ITEMS):
    table,count = item_layout(rom)
    if count + 800 <= max(current_id(rom, item) for item in items):
        raise RomError('Champions Mega stone slots are absent')
    evolution = rom.pointer(0x1D0020C)
    original = ITEM_TABLE+VERIFIED_TEMPLATE*ITEM_STRIDE
    tail = rom.source[original+24:original+40]
    for item in items:
        base,target,_,_ = FORMS[item]
        legacy = ORIGINAL_STONES[item]
        current = current_id(rom, item)
        old = table+legacy*ITEM_STRIDE
        row = rom.read(table+current*ITEM_STRIDE,ITEM_STRIDE)
        if (rom.read(evolution+40*base,8) != struct.pack('<4H',0xFB,legacy,target,0)
                or rom.read(evolution+40*target,8) != struct.pack('<4H',0xFF,0,base,0)
                or rom.read(old+18,1) != b'\x8B' or rom.read(old+40,4) != struct.pack('<I',target)
                or decode_text(row[:14]) != NAMES[item] or row[14:20] != struct.pack('<HHBB',current,0,139 if installed else 0,0)
                or row[24:40] != tail or struct.unpack_from('<I',row,40)[0] != (target if installed else 0)):
            raise RomError(f'Champions Mega stone or matching legacy form differs for {item}')
    return table


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256
            or tuple(rom.source[at:at+len(raw)] for at,raw in zip(HOOKS,BEFORE)) != BEFORE):
        raise RomError('Champions Mega requires the verified native hook bytes')
    if any(hashlib.sha256((SOURCE/path).read_bytes()).hexdigest() != digest for path,digest in SOURCE_HASHES.items()):
        raise RomError('Champions Mega pinned form data differs')
    for at,raw in zip(HOOKS,BEFORE):
        if not rom._writable(at,at+len(raw)):
            rom.authorize(at,at+len(raw),'Champions Mega battle profile')


@rom_proof
def _owner(rom):
    from .item_panel_descriptions import matches_replacement
    from .next103_mega_validation import legacy_view

    rom = legacy_view(rom)
    start = rom.pointer(CALCULATE)-1
    for items,(parts,magic,directory) in REVISIONS.items():
        offset = start+len(calculate_code(0,0,items))
        if rom.read(offset,len(magic)) == magic:
            break
    else:
        raise RomError('Champions Mega runtime directory differs')
    at = dict(zip(parts,directory.unpack(rom.read(offset+len(magic),directory.size))))
    if at['calculate'] != GBA_BASE+start or len(set(at.values())) != len(parts):
        raise RomError('Champions Mega runtime addresses differ')
    for key,blob in programs(at,items,compact=is_compact(rom)).items():
        pos = at[key]-GBA_BASE
        actual = rom.read(pos,len(blob))
        if pos & 3 or (pos,pos+len(blob)) not in rom.allocations:
            raise RomError(f'Champions Mega complete owned {key} differs')
        if actual != blob:
            if key not in ART_ITEMS:
                raise RomError(f'Champions Mega complete owned {key} differs')
            display = art_description(key, blob)
            if (actual != display
                    and not matches_replacement(rom, current_id(rom, ART_ITEMS[key]), pos, display)):
                raise RomError(f'Champions Mega complete owned {key} differs')
    if tuple(rom.read(site,len(raw)) for site,raw in zip(HOOKS,BEFORE)) != _hooks(at):
        raise RomError('Champions Mega calculator, commitment or switch dispatch differs')
    _dependencies(rom)
    table = _check_rows(rom,True,items)
    for item in items:
        if rom.pointer(table+current_id(rom, item)*ITEM_STRIDE+20)+GBA_BASE != at[TEXT_PARTS[item]]:
            raise RomError(f'Champions Mega description ownership differs for {item}')
    return at,table


def art_description(key, original):
    return encode_text(f'让{ART_SPECIES[key]}在战斗中{{换行}}超级进化为Z形态。', len(original))


def garchomp_z_description(original):
    return art_description('garchomp_text', original)


def approved_item_target(rom,item,*,owner=None):
    if current_id(rom, item) != item:
        return None
    item = legacy_id(rom, item)
    if item not in FORMS:
        return None
    try:
        at,_ = (owner or _owner)(rom)
        return FORMS[item][1] if TEXT_PARTS[item] in at else None
    except (RomError,ValueError,struct.error):
        return None


def approved_references(rom):
    try:
        at,table = _owner(rom)
        references = {CALCULATE:at['calculate']+1,COMMIT+4:at['commit']+1,ARRIVE+4:at['arrive']+1}
        references.update({table+current_id(rom, item)*ITEM_STRIDE+20:at[key]
                           for item,key in TEXT_PARTS.items() if key in at})
        return references
    except (RomError,ValueError,struct.error):
        return {}


def validate(project):
    rom = project.rom
    try:
        if tuple(rom.read(site,len(raw)) for site,raw in zip(HOOKS,BEFORE)) != BEFORE:
            at,_ = _owner(rom)
            if TEXT_PARTS[LUCARIO_STONE] in at:
                _check_aura_guard(project)
        return []
    except (RomError,ValueError,struct.error) as error:
        return [{'severity':'error','message':f'Champions Mega: {error}'}]


def _check_aura_guard(project):
    if project.rom.read(aura_guard.HOOK,len(aura_guard.BEFORE)) == aura_guard.BEFORE:
        raise RomError('Mega Lucario Z requires the installed Aura Guard ability')
    issues = aura_guard.validate(project)
    if issues:
        raise RomError(issues[0]['message'])


def _check_placeholders(rom,table,items):
    placeholder = encode_text('效果待实现')
    for item in items:
        if rom.read(rom.pointer(table+item*ITEM_STRIDE+20),len(placeholder)) != placeholder:
            raise RomError(f'Champions Mega stone {item} no longer uses its original placeholder text')


def _write_stone(rom,table,item,at):
    row = table+item*ITEM_STRIDE
    rom.write(row+18,b'\x8B')
    rom.write_pointer(row+20,at[TEXT_PARTS[item]]-GBA_BASE)
    rom.write(row+40,struct.pack('<I',FORMS[item][1]))


def install(project):
    rom = project.rom
    authorize(rom)
    _dependencies(rom)
    if tuple(rom.read(site,len(raw)) for site,raw in zip(HOOKS,BEFORE)) != BEFORE:
        raise RomError('Champions Mega requires the untouched native dispatch')
    table = _check_rows(rom,False)
    _check_placeholders(rom,table,V1_ITEMS)
    sizes = {key:len(blob) for key,blob in programs(dict.fromkeys(PARTS,0)).items()}
    with rom.transaction('Add Champions Mega Z battle profiles using native Mega confirmation'):
        at = {key:GBA_BASE+_allocate_best(rom,sizes[key],0,len(rom.data))
              for key in sorted(PARTS,key=sizes.get,reverse=True)}
        for key,blob in programs(at).items():
            rom.write(at[key]-GBA_BASE,blob)
        for site,raw in zip(HOOKS,_hooks(at)):
            rom.write(site,raw)
        for item in V1_ITEMS:
            _write_stone(rom,table,item,at)
        _owner(rom)
    return {'items':list(V1_ITEMS),'addresses':at,'bytes':sum(sizes.values()),'extra_ram':0,
            'display':'reuse the matching existing Mega appearances'}


def install_lucario_z(project):
    """Extend the verified V1 install, with rollback restoring its original directory."""
    rom = project.rom
    authorize(rom)
    previous,table = _owner(rom)
    text = TEXT_PARTS[LUCARIO_STONE]
    if text in previous:
        raise RomError('Mega Lucario Z is already installed')
    _check_aura_guard(project)
    _check_rows(rom,False,(LUCARIO_STONE,))
    _check_placeholders(rom,table,(LUCARIO_STONE,))
    old_code = programs(previous)
    replacement = ('calculate','profiles')
    new_parts = (*replacement,text)
    at = previous.copy()
    at[text] = 0
    sizes = {key:len(blob) for key,blob in programs(at,V2_ITEMS).items() if key in new_parts}
    with rom.transaction('Add Mega Lucario Z to the existing native Mega profiles'):
        for key in replacement:
            pos = previous[key]-GBA_BASE
            rom.release(pos,pos+len(old_code[key]))
        for key in sorted(new_parts,key=sizes.get,reverse=True):
            at[key] = GBA_BASE+_allocate_best(rom,sizes[key],0,len(rom.data))
        new_code = programs(at,V2_ITEMS)
        for key in (*new_parts,'match'):
            rom.write(at[key]-GBA_BASE,new_code[key])
        rom.write(CALCULATE,_hooks(at)[0])
        _write_stone(rom,table,LUCARIO_STONE,at)
        _owner(rom)
    return {'items':[LUCARIO_STONE],'addresses':at,'bytes':sum(sizes.values()),'extra_ram':0,
            'display':'reuse the matching existing Mega appearance'}
