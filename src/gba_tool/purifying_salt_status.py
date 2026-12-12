"""Reuse the five native status-immunity checks for Purifying Salt.

Ghost-type damage reduction reuses the native modifier; rounding may differ from the original attack-stat reduction.
"""
import struct
from .ability_summary_text import matches_text
from .adapters import decode_text, encode_text
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256

ABILITY = 347
DESCRIPTION = '不易陷入异常，幽灵招式伤害减半。'
HOOK = 0x1D4AF54
BEFORE = bytes.fromhex('10b50c00c52808d1')

def code():
    # Native callers pass the enabled ability's low byte and the battler index.
    words = [0xB510, 0x000C, 0x285B, 0xD107, 0x4B06, 0x004A,
             0x5A9B, 0x4A06, 0x4293, 0xD101, 0x2001, 0xBD10,
             0x28C5, 0x4B04, 0xD000, 0x3312, 0x4718, 0x46C0]
    return struct.pack('<18H3I', *words, 0x0203F000, ABILITY, 0x09D4AF5D)

def hook(target):
    return struct.pack('<HHI', 0x4B00, 0x4718, GBA_BASE + target + 1)

def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or rom.source[HOOK:HOOK+8] != BEFORE:
        raise RomError('Purifying Salt needs the verified status-immunity dispatcher')
    rom.authorize(HOOK, HOOK+8, 'UE55 status-immunity dispatcher')

def validate(project):
    try:
        rom = project.rom
        actual = rom.read(HOOK, 8)
        if actual == BEFORE:
            return []
        if actual[:4] != bytes.fromhex('004b1847'):
            raise RomError('Unexpected status-immunity hook')
        target = struct.unpack('<I', actual[4:])[0] - GBA_BASE - 1
        payload = code()
        if (target, target + len(payload)) not in rom.allocations or rom.read(target, len(payload)) != payload:
            raise RomError('Status-immunity code differs from its allocation')
        names = project.ability_addition.layout['names']
        if project.adapter.ability_count <= ABILITY or decode_text(rom.read(names + 13 * ABILITY, 13)) != '洁净之盐':
            raise RomError('Purifying Salt ability ID does not match')
        return []
    except (RomError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Purifying Salt status immunity: {error}'}]

def install(project):
    rom = project.rom
    authorize(rom)
    if rom.read(HOOK, 8) != BEFORE:
        raise RomError('Status-immunity dispatcher has already changed')
    names = project.ability_addition.layout['names']
    if project.adapter.ability_count <= ABILITY or decode_text(rom.read(names + 13 * ABILITY, 13)) != '洁净之盐':
        raise RomError('Purifying Salt ability ID does not match')
    with rom.transaction('Reuse status immunity for Purifying Salt'):
        payload = code()
        target = rom.allocate(len(payload), 4)
        rom.write(target, payload)
        rom.write(HOOK, hook(target))
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return target


def damage_code(aura_at):
    # Reuse the defender's existing effective move type and native half-damage path.
    words = [0x4806, 0x4283, 0xD105, 0x2D07, 0xD001, 0x4A05, 0x4710,
             0x4A05, 0x4710, 0x4806, 0x4283, 0x4A04, 0x4710, 0x46C0]
    return struct.pack('<14H4I', *words, ABILITY, 0x09D5F409, 0x09D5F3DB,
                       GBA_BASE + aura_at + 5) + struct.pack('<I', 387)

def damage_entry(aura_at):
    return bytes.fromhex('08bcc046') + damage_code(aura_at)

def damage_install(project):
    from . import aura_guard
    from .rocky_payload import _bl
    rom = project.rom
    if aura_guard.validate(project):
        raise RomError('Purifying Salt requires the verified Aura Guard handler')
    hook = rom.read(aura_guard.HOOK, 8)
    if hook == aura_guard.BEFORE:
        raise RomError('Purifying Salt requires Aura Guard to be installed first')
    aura_at = struct.unpack('<I', hook[4:])[0] - GBA_BASE - 1
    original = aura_guard.code()
    if rom.read(aura_at, len(original)) != original:
        raise RomError('Aura Guard handler has already been changed')
    lower, upper = aura_at + 4 - (1 << 22), aura_at + 4 + (1 << 22)
    from .dragonize import _allocate_best
    from .thermal_exchange import veneer
    with rom.transaction('Reuse native Ghost damage reduction for Purifying Salt'):
        payload = damage_entry(aura_at)
        near = _allocate_best(rom, 12, lower, upper)
        target = _allocate_best(rom, len(payload), 0, len(rom.data))
        rom.write(target, payload)
        rom.write(near, veneer(GBA_BASE + target))
        rom.write(aura_at, _bl(GBA_BASE + aura_at, GBA_BASE + near))
        description = encode_text(DESCRIPTION)
        text = _allocate_best(rom, len(description), 0, len(rom.data))
        rom.write(text, description)
        rom.write_pointer(project.ability_addition.layout['descriptions'] + 4 * ABILITY, text)
        issues = damage_validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return near, target, text

def damage_validate(project):
    from . import aura_guard
    try:
        issues = aura_guard.validate(project)
        if issues:
            return issues
        hook = project.rom.read(aura_guard.HOOK, 8)
        if hook == aura_guard.BEFORE:
            return []
        aura_at = struct.unpack('<I', hook[4:])[0] - GBA_BASE - 1
        if project.rom.read(aura_at, 4) == aura_guard.code()[:4]:
            return []
        text = project.rom.pointer(project.ability_addition.layout['descriptions'] + 4 * ABILITY)
        expected = encode_text(DESCRIPTION)
        if (text, text+len(expected)) not in project.rom.allocations or not matches_text(project.rom, text, expected):
            raise RomError('Purifying Salt description differs from its allocation')
        return []
    except (RomError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Purifying Salt damage: {error}'}]

SLEEP_HOOKS = (0x1D5407A, 0x1D551D8)
SLEEP_BEFORE = (bytes.fromhex('0df043fc'), bytes.fromhex('0cf094fb'))

def sleep_code():
    from .rocky_payload import _bl
    words = [0xB507, 0x4B09, 0, 0, 0x2800, 0xD109, 0xBC07, 0x2A0F,
             0xD104, 0x4A06, 0x4B04, 0, 0, 0xBD00, 0x2000, 0xBD00,
             0xB003, 0xBD00, 0x4718, 0x46C0]
    data = bytearray(struct.pack('<20H2I', *words, 0x09D61905, ABILITY))
    for offset in (4, 22):
        data[offset:offset+4] = _bl(offset, 36)
    return bytes(data)

def sleep_entry():
    return bytes.fromhex('08bcc046') + sleep_code()

def sleep_authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or any(rom.source[a:a+4] != b for a,b in zip(SLEEP_HOOKS, SLEEP_BEFORE)):
        raise RomError('Purifying Salt requires verified Rest and ability-check dispatch')
    for at in SLEEP_HOOKS:
        rom.authorize(at, at+4, 'UE55 sleep immunity checks')

def sleep_validate(project):
    from .rocky_payload import _bl_target
    from .thermal_exchange import veneer
    rom = project.rom
    try:
        hooks = [rom.read(a, 4) for a in SLEEP_HOOKS]
        if tuple(hooks) == SLEEP_BEFORE:
            return []
        targets = [_bl_target(GBA_BASE + a, raw) - GBA_BASE for a, raw in zip(SLEEP_HOOKS, hooks)]
        if targets[0] != targets[1]:
            raise RomError('Sleep immunity hooks have different targets')
        near = targets[0]
        raw = rom.read(near, 12)
        target = struct.unpack('<I', raw[8:])[0] - GBA_BASE - 1
        payload = sleep_entry()
        if ((near, near+12) not in rom.allocations or raw != veneer(GBA_BASE + target)
                or (target, target+len(payload)) not in rom.allocations or rom.read(target, len(payload)) != payload):
            raise RomError('Sleep immunity extension differs from its allocations')
        return []
    except (RomError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Purifying Salt sleep immunity: {error}'}]

def sleep_install(project):
    from .rocky_payload import _bl
    from .dragonize import _allocate_best
    from .thermal_exchange import veneer
    rom = project.rom
    sleep_authorize(rom)
    if tuple(rom.read(a, 4) for a in SLEEP_HOOKS) != SLEEP_BEFORE:
        raise RomError('Sleep-immunity hooks have already changed')
    lower = max(a + 4 - (1 << 22) for a in SLEEP_HOOKS)
    upper = min(a + 4 + (1 << 22) for a in SLEEP_HOOKS)
    with rom.transaction('Reuse native sleep immunity for Rest and Yawn'):
        near = _allocate_best(rom, 12, lower, upper)
        target = _allocate_best(rom, len(sleep_entry()), 0, len(rom.data))
        rom.write(target, sleep_entry())
        rom.write(near, veneer(GBA_BASE + target))
        for at in SLEEP_HOOKS:
            rom.write(at, _bl(GBA_BASE + at, GBA_BASE + near))
        issues = sleep_validate(project)
        if issues: raise RomError(issues[0]['message'])
    return near, target


def damage_entry_stat_mode(aura_at):
    """Preserve the old Aura Guard extension but move Salt to the stat path."""
    payload = bytearray(damage_entry(aura_at))
    if payload[32:36] != struct.pack('<I', ABILITY):
        raise RomError('Purifying Salt old damage branch layout differs')
    payload[32:36] = struct.pack('<I', 0xffff)
    return bytes(payload)


def stat_attack_entry(shared):
    """Apply the native Ruin multiplier and then the target's Ghost attack modifier."""
    from .ruin_abilities import _assemble
    return _assemble([
        ('h',0xbc08,0xb50e,0x0021),  # restore veneer r3; preserve original attack arguments
        ('ldr',3,492),('h',0x429e),('b',1,'normal'),('h',0x9909),
        ('label','normal'),('h',0x9b07,0x2b00),('b',1,'special'),
        ('ldr',2,361),('b',14,'ruin'),('label','special'),('ldr',2,359),
        ('label','ruin'),('ldr',3,shared|1),('bl','call'),
        ('h',0xb401),  # preserve calculated attack while native helpers run
        ('ldr',3,0x09d4b135),('bl','call'),('h',0x2807),('b',1,'unchanged'),
        ('h',0x980a,0x2101),('ldr',3,0x09d45abd),('bl','call'),
        ('h',0x2800),('b',0,'unchanged'),
        ('h',0x9a0a,0x0052),('ldr',3,0x0203f000),('h',0x5a9a),
        ('ldr',3,ABILITY),('h',0x429a),('b',1,'unchanged'),
        ('h',0xbc01,0x0840,0x2800),('b',1,'finish'),('h',0x2001),('b',14,'finish'),
        ('label','unchanged'),('h',0xbc01),
        ('label','finish'),('h',0xbc0e,0xbc08,0x469e,0x2100,0x0405,0x4770),
        ('label','call'),('h',0x4718),
    ])


def stat_attack_veneer(target):
    return struct.pack('<4HI', 0xb408,0x4b01,0x4718,0x46c0,target|1)


def stat_timing_owner(rom):
    """Recognize both the historical damage mode and the complete stat-mode owner."""
    from . import aura_guard, ruin_abilities
    from .rocky_payload import _bl_target
    attack = _bl_target(GBA_BASE+ruin_abilities.HOOKS[0], rom.read(ruin_abilities.HOOKS[0],4))-GBA_BASE
    attack_size = len(ruin_abilities.attack(0))
    shared = rom.pointer(attack+attack_size-4)-1
    original_attack = ruin_abilities.attack(GBA_BASE+shared)
    if (attack,attack+attack_size) not in rom.allocations:
        raise RomError('Ruin attack stub is not an owned allocation')
    aura = rom.pointer(aura_guard.HOOK+4)-1
    near = _bl_target(GBA_BASE+aura,rom.read(aura,4))-GBA_BASE
    old_damage = rom.pointer(near+8)-1
    before, after = damage_entry(aura), damage_entry_stat_mode(aura)
    if ((old_damage,old_damage+len(before)) not in rom.allocations
            or rom.read(old_damage,len(before)) not in (before,after)):
        raise RomError('Purifying Salt original damage owner differs')
    attack_data = rom.read(attack,attack_size)
    if attack_data == original_attack and rom.read(old_damage,len(before)) == before:
        return None
    if attack_data[12:] != original_attack[12:] or rom.read(old_damage,len(after)) != after:
        raise RomError('Purifying Salt stat and damage modes must be installed together')
    target = struct.unpack_from('<I',attack_data,8)[0]-GBA_BASE-1
    code = stat_attack_entry(GBA_BASE+shared)
    if (target % 4 or (target,target+len(code)) not in rom.allocations
            or attack_data[:12] != stat_attack_veneer(GBA_BASE+target)
            or rom.read(target,len(code)) != code):
        raise RomError('Purifying Salt stat owner differs from its allocation')
    return {'attack':attack, 'shared':shared, 'old_damage':old_damage, 'entry':target, 'aura':aura}


def validate_stat_timing(project):
    try: stat_timing_owner(project.rom)
    except (RomError,ValueError,struct.error) as error:
        return [{'severity':'error','message':f'Purifying Salt stat timing: {error}'}]
    return []


def install_stat_timing(project):
    from . import aura_guard, ruin_abilities
    from .dragonize import _allocate_best
    rom = project.rom
    if aura_guard.validate(project) or ruin_abilities.validate(project):
        raise RomError('Purifying Salt stat timing needs the complete original Aura Guard and Ruin owners')
    if stat_timing_owner(rom) is not None:
        raise RomError('Purifying Salt stat timing is already installed')
    from .rocky_payload import _bl_target
    attack = _bl_target(GBA_BASE+ruin_abilities.HOOKS[0],rom.read(ruin_abilities.HOOKS[0],4))-GBA_BASE
    shared = rom.pointer(attack+len(ruin_abilities.attack(0))-4)-1
    aura = rom.pointer(aura_guard.HOOK+4)-1
    near = _bl_target(GBA_BASE+aura,rom.read(aura,4))-GBA_BASE
    old_damage = rom.pointer(near+8)-1
    code = stat_attack_entry(GBA_BASE+shared)
    with rom.transaction('Apply Purifying Salt during native attack calculation'):
        target = _allocate_best(rom,len(code),0,len(rom.data))
        rom.write(target,code)
        rom.write(attack,stat_attack_veneer(GBA_BASE+target))
        rom.write(old_damage,damage_entry_stat_mode(aura))
        owner = stat_timing_owner(rom)
        if owner is None: raise RomError('Purifying Salt stat timing did not activate')
    return {'entry':target, 'bytes':len(code), 'attack_stub':attack, 'old_damage':old_damage}
