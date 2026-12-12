"""Materialize verified next102 Mega overlays as ordinary species records."""

from dataclasses import asdict, dataclass, replace
from struct import iter_unpack, pack, unpack_from

from . import native_champions_mega as champions
from . import native_mega_baxcalibur_art as baxcalibur
from . import native_mega_feraligatr as mega
from . import native_mega_garchomp_z_art as mega_z
from . import native_mega_profile_art as profiles
from . import native_mega_raichu_art as raichu
from . import native_mega_tatsugiri as tatsugiri
from . import native_mega_z_weights as z_weights
from . import native_ogerpon_mask_art as art
from .adapters import decode_text, encode_text
from .item_numbering import current_id, legacy_id
from .resources import lz77_compress
from .rom import GBA_BASE, RomError
from .validation import reuse_rom_proofs


FIRST = 1320
LAST = 1366
METHOD = 0xFB
REVERT_METHOD = 0xFF
EVOLUTION_ROW = 40
NAME_SLOT = 11
EVOLUTION_FIELDS = '<4H'
EVOLUTION_CELL = 0x1D0020C
SPECIES_CELL = 0x1BC
NAMES_CELL = 0x144
NATIONAL_CELL = 0x6D448
FRONT_COORDS_CELL, BACK_COORDS_CELL = 0x2DC78, 0xA5E8C
BANKS = ('profile', 'profile_extra', 'profile_next', 'profile_more', 'profile_latest', 'next86_profiles')
ALIAS_LABELS = {721: '雄', 731: '雄', 964: '雌', 999: '雌'}


@dataclass(frozen=True)
class MegaArt:
    key: str
    rows: int
    front: int
    back: int
    normal: int
    shiny: int
    front_coords: str
    back_coords: str


@dataclass(frozen=True)
class MegaForm:
    species: int
    base_species: int
    stone: int
    legacy_stone: int
    previous_target: int
    route_slot: int | None
    name: str
    label: str
    stats: tuple[int, ...]
    ability: int
    weight: int
    national_dex: int
    art: MegaArt


def _bank(rom, addresses, key, record):
    start = addresses[key] - GBA_BASE
    end = dict(rom.allocations).get(start, start)
    if key == 'profile_latest':
        # The appended Tatsugiri payload owns a description-pointer footer
        # after the original zero species sentinel.
        footer_size = len(tatsugiri.MAGIC) + 4
        if rom.read(end - footer_size, len(tatsugiri.MAGIC)) != tatsugiri.MAGIC:
            raise RomError('Expected the latest verified Mega Tatsugiri bank')
        end -= footer_size
    size = end - start
    if size < record.size + 2 or (size - 2) % record.size or rom.read(end - 2, 2) != b'\0\0':
        raise RomError(f'Expected Mega bank {key} with its native sentinel')
    return record.iter_unpack(rom.read(start, size - 2))


def _art(rom, owned, key, donor, *, part=0):
    pointer = owned.get(key, 0) + part * 2 * art.ROW.size
    allocation = dict(rom.allocations)
    offset = pointer - GBA_BASE
    if allocation.get(offset) != offset + 2 * art.ROW.size:
        raise RomError(f'No verified normal/shiny battle artwork for {key}')
    front, back, normal, normal_copy = art.ROW.unpack(rom.read(offset, art.ROW.size))
    shiny = art.ROW.unpack(rom.read(offset + art.ROW.size, art.ROW.size))[2]
    if normal != normal_copy or any(not GBA_BASE <= ptr < GBA_BASE + len(rom.data) for ptr in
                                    (front, back, normal, shiny)):
        raise RomError(f'Unexpected Mega palette or picture pointers for {key}')
    coords = tuple(rom.read(rom.pointer(cell) + donor * 4, 4).hex()
                   for cell in (FRONT_COORDS_CELL, BACK_COORDS_CELL))
    return MegaArt(key, pointer, front, back, normal, shiny, *coords)


def _overlay_art(rom, owned, species, legacy_stone):
    if species == raichu.SPECIES:
        return _art(rom, owned, raichu.KEY, species, part=tuple(raichu.PROFILES).index(legacy_stone))
    if species == tatsugiri.SPECIES:
        return _art(rom, owned, 'mega_tatsugiri_rows', species)
    if species == baxcalibur.SPECIES:
        return _art(rom, owned, 'mega_baxcalibur_rows', species)
    source = next((entry for base, entry in profiles.PROFILES.items()
                   if species in (base, entry.get('alias'))), None)
    if source is None or source['stone'] != legacy_stone:
        raise RomError(f'No verified Mega artwork profile for species {species} and stone {legacy_stone}')
    return _art(rom, owned, f"mega_{source['name']}_rows", species)


def _names(rom, source, stone, direct):
    base = decode_text(rom.read(rom.pointer(NAMES_CELL) + source * NAME_SLOT, NAME_SLOT))
    letter = ''
    if direct:
        letter = 'Z'
    elif source == raichu.SPECIES:
        letter = 'XY'[tuple(raichu.PROFILES).index(stone)]
    label = f'超级{base}{letter}'
    if source in ALIAS_LABELS:
        label += f'（{ALIAS_LABELS[source]}）'
    name = base + letter
    encode_text(name, NAME_SLOT)
    return name, label


def forms(project):
    """Read the 44 self-target routes and three shared-ID Z routes before relocation."""
    rom = project.rom
    base_count = unpack_from('<I', rom.data, EVOLUTION_CELL + 4)[0]
    if base_count != FIRST:
        raise RomError('Mega overlay inputs require the 1320-species next102 layout')
    with reuse_rom_proofs(rom):
        artifact = art._owner(rom)
        profile = mega._owner(rom)
        z_profiles, _ = champions._owner(rom)
    bank = {(source, stone): (ability, weight, tuple(stats))
            for key in BANKS for source, stone, ability, weight, stats in _bank(rom, profile, key, mega.PROFILE)}
    evo = rom.pointer(EVOLUTION_CELL)
    national = rom.pointer(NATIONAL_CELL)
    updates = []
    for source in range(1, FIRST):
        entries = rom.read(evo + source * EVOLUTION_ROW, EVOLUTION_ROW)
        for slot, (method, stone, target, extra) in enumerate(iter_unpack(EVOLUTION_FIELDS, entries)):
            if (method, target) != (METHOD, source):
                continue
            if extra or (source, stone) not in bank:
                raise RomError(f'Expected the matching live Mega overlay for species {source} item {stone}')
            old_id = legacy_id(rom, stone)
            ability, weight, stats = bank.pop((source, stone))
            name, label = _names(rom, source, old_id, False)
            updates.append(MegaForm(0, source, stone, old_id, target, slot, name, label, stats, ability,
                                    weight, unpack_from('<H', rom.read(national + (source - 1) * 2, 2))[0],
                                    _overlay_art(rom, artifact, source, old_id)))
    if len(updates) != 44 or bank:
        raise RomError(f'Expected all 44 self-target routes; untouched native profiles: {sorted(bank)}')

    # Z replaces a held-item selector for existing Mega 936/946/947. Previous
    # Absol Z used the native weight of the original Mega #936. The other
    # two Z forms override that lookup in the next102 battle engine.
    records = {(target, item): (ability, stats)
               for target, item, ability, stats in _bank(rom, z_profiles, 'profiles', champions.PROFILE)}
    for old_id, (source, old_target, _, _) in sorted(champions.FORMS.items()):
        stone = current_id(rom, old_id)
        ability, stats = records.pop((old_target, stone))
        weight = {1181: 490, 1182: z_weights.GARCHOMP_WEIGHT, 1183: z_weights.LUCARIO_WEIGHT}[old_id]
        name, label = _names(rom, source, old_id, True)
        key = f"mega_{mega_z.PROFILES[old_id]['name']}_z_rows"
        updates.append(MegaForm(0, source, stone, old_id, old_target, None, name, label, tuple(stats),
                                ability, weight, unpack_from('<H', rom.read(national + (source - 1) * 2, 2))[0],
                                _art(rom, artifact, key, old_target)))
    if len(updates) != LAST - FIRST + 1 or records:
        raise RomError('The next103 independent Mega ID inventory differs')
    return tuple(replace(record, species=FIRST + index) for index, record in enumerate(updates))


def forms_metadata(catalogue):
    return [asdict(form) for form in catalogue]


def rows(project, catalogue, *, allocate):
    """Build ordinary species rows with verified GBA pointers from allocate(data)."""
    rom = project.rom
    fields = ('species_names', 'species', 'species_abilities', 'evolutions', 'front', 'back',
              'normal', 'shiny', 'front_coords', 'back_coords')
    result = {name: {} for name in fields}
    allocation = dict(rom.allocations)
    packed = {}

    def picture(pointer, front):
        key = pointer, front
        if key not in packed:
            decoded = art._allocated_picture(rom, allocation, pointer)
            # Native generic front loaders may request their second frame.
            # Preserve the exact displayed frame in both slots.
            payload = lz77_compress(decoded * (2 if front else 1))
            placed = allocate(payload)
            if type(placed) is not int or not GBA_BASE <= placed <= GBA_BASE + len(rom.data) - len(payload):
                raise RomError('Mega picture storage did not return a valid GBA pointer')
            packed[key] = placed
        return packed[key]

    stats = rom.pointer(SPECIES_CELL)
    for form in catalogue:
        ident = form.species
        native = bytearray(rom.read(stats + 28 * form.base_species, 28))
        native[:8] = bytes(form.stats)
        result['species_names'][ident] = encode_text(form.name, NAME_SLOT)
        result['species'][ident] = bytes(native)
        result['species_abilities'][ident] = pack('<3H', *([form.ability] * 3))
        result['evolutions'][ident] = pack(EVOLUTION_FIELDS, REVERT_METHOD, 0, form.base_species, 0).ljust(
            EVOLUTION_ROW, b'\0')
        result['front'][ident] = pack('<IHH', picture(form.art.front, True), 2048, ident)
        result['back'][ident] = pack('<IHH', picture(form.art.back, False), 2048, ident)
        result['normal'][ident] = pack('<IHH', form.art.normal, ident, 0)
        result['shiny'][ident] = pack('<IHH', form.art.shiny, ident, 0)
        result['front_coords'][ident] = bytes.fromhex(form.art.front_coords)
        result['back_coords'][ident] = bytes.fromhex(form.art.back_coords)
    return result
