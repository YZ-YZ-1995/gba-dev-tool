"""Native lookup and transactional editing of packed resident evolution rows."""

from collections import Counter
from dataclasses import dataclass
import struct

from .rom import GBA_BASE, RomError, RomImage
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble


ROW_SIZE = 40
BASE_BLOCK_ROWS = 128
EDIT_BLOCK_ROWS = 32
EDIT_FLAG = 0x8000
EDIT_BLOCK_TAG = b'EVBT'
EDIT_ROW_TAG = b'EVRW'
EDIT_BLOCK_BYTES = EDIT_BLOCK_ROWS*4+len(EDIT_BLOCK_TAG)
EDIT_ROW_BYTES = ROW_SIZE+len(EDIT_ROW_TAG)
LOOKUP_ENTRY = 0x1D45238
LOOKUP_STOCK = bytes.fromhex('28225043014b1b6818187047')
LOOKUP_PREFIX = bytes.fromhex('004b1847')
LOOKUP_SUFFIX = bytes.fromhex('c046c046')


def decoder(species_count, base_count, index, directory, edit_directory, zero):
    """Build Thumb code taking a species ID in r0 and returning its row."""
    return _assemble([
        ('ldr', 1, species_count), ('h', 0x4288), ('b', 2, 'empty'),
        ('h', 0x0040), ('ldr', 1, index), ('h', 0x5A08, 0x0401), ('b', 4, 'edited'),
        ('ldr', 1, base_count), ('h', 0x4288), ('b', 2, 'empty'),
        ('h', 0x09C1, 0x0089), ('ldr', 2, directory),
        ('h', 0x5851, 0x0640, 0x0E40, 0x2228, 0x4350, 0x1808, 0x4770),
        ('label', 'edited'), ('h', 0x0440, 0x0C40), ('ldr', 1, species_count),
        ('h', 0x4288), ('b', 2, 'empty'), ('h', 0x0941, 0x0089), ('ldr', 2, edit_directory),
        ('h', 0x5851, 0x2900), ('b', 0, 'empty'),
        ('h', 0x06C0, 0x0EC0, 0x0080, 0x5808, 0x2800), ('b', 1, 'done'),
        ('label', 'empty'), ('ldr', 0, zero), ('label', 'done'), ('h', 0x4770),
    ])


@dataclass(frozen=True)
class PackedEvolutionRows:
    rom: RomImage
    species_count: int
    base_count: int
    index: int
    directory: int
    edit_directory: int
    zero: int

    @property
    def edit_blocks(self):
        return (self.species_count+EDIT_BLOCK_ROWS-1)//EDIT_BLOCK_ROWS

    def _word(self, address):
        return struct.unpack('<I', self.rom.read(address, 4))[0]

    def _owned(self, address, size):
        if address & 3 or (address, address+size) not in self.rom.allocations:
            raise RomError(f'Packed evolution rows lack the expected allocation at {address:#x}')

    def _index_address(self, species):
        if type(species) is not int or not 0 <= species < self.species_count:
            raise RomError('Packed evolution species ID is out of range')
        return self.index+species*2

    def _base_cells(self):
        count = (self.base_count+BASE_BLOCK_ROWS-1)//BASE_BLOCK_ROWS
        self._owned(self.directory, count*4)
        rows = {}
        for block in range(count):
            first = block*BASE_BLOCK_ROWS
            size = min(BASE_BLOCK_ROWS, self.base_count-first)
            at = self.rom.pointer(self.directory+block*4)
            self._owned(at, size*ROW_SIZE)
            rows.update((first+i, at+i*ROW_SIZE) for i in range(size))
        return rows

    def _edit_cells(self):
        blocks, rows = {}, {}
        self._owned(self.edit_directory, self.edit_blocks*4)
        for block in range(self.edit_blocks):
            cell = self.edit_directory+block*4
            if self._word(cell) == 0:
                continue
            at = self.rom.pointer(cell)
            self._owned(at, EDIT_BLOCK_BYTES)
            if (self.rom.read(at+EDIT_BLOCK_ROWS*4, len(EDIT_BLOCK_TAG)) != EDIT_BLOCK_TAG
                    or self.rom.read(at, EDIT_BLOCK_ROWS*4) == bytes(EDIT_BLOCK_ROWS*4)):
                raise RomError('Packed evolution edit block identity differs')
            blocks[block] = at
            for inner in range(EDIT_BLOCK_ROWS):
                slot = block*EDIT_BLOCK_ROWS+inner
                pointer = at+inner*4
                if self._word(pointer) == 0:
                    continue
                if slot >= self.species_count:
                    raise RomError('Packed evolution edit token is outside the species range')
                row = self.rom.pointer(pointer)
                self._owned(row, EDIT_ROW_BYTES)
                if self.rom.read(row+ROW_SIZE, len(EDIT_ROW_TAG)) != EDIT_ROW_TAG:
                    raise RomError('Packed evolution edit row identity differs')
                rows[EDIT_FLAG+slot] = row
        return blocks, rows

    def _state(self):
        self._owned(self.index, self.species_count*2)
        self._owned(self.zero, ROW_SIZE)
        if self.rom.read(self.zero, ROW_SIZE) != bytes(ROW_SIZE):
            raise RomError('Packed evolution fallback row must remain empty')
        tokens = struct.unpack(f'<{self.species_count}H', self.rom.read(self.index, self.species_count*2))
        blocks, edits = self._edit_cells()
        rows = {**self._base_cells(), **edits}
        if len(set(rows.values())) != len(rows) or set(tokens)-rows.keys() or edits.keys()-set(tokens):
            raise RomError('Packed evolution references do not match their owned rows')
        return tokens, blocks, rows

    def validate(self):
        self._state()

    def locate(self, species):
        token, = struct.unpack('<H', self.rom.read(self._index_address(species), 2))
        if token < self.base_count:
            block, inner = divmod(token, BASE_BLOCK_ROWS)
            return self.rom.pointer(self.directory+block*4)+inner*ROW_SIZE
        if EDIT_FLAG <= token < EDIT_FLAG+self.species_count:
            block, inner = divmod(token-EDIT_FLAG, EDIT_BLOCK_ROWS)
            return self.rom.pointer(self.rom.pointer(self.edit_directory+block*4)+inner*4)
        raise RomError('Packed evolution record has an invalid row token')

    def _store_edit(self, blocks, rows, payload):
        used = {token-EDIT_FLAG for token in rows if token >= EDIT_FLAG}
        free = [slot for slot in range(self.species_count) if slot not in used]
        if not free:
            raise RomError('Packed evolution edits have no unused record token')
        slot = min(free, key=lambda value: (value//EDIT_BLOCK_ROWS not in blocks, value))
        block, inner = divmod(slot, EDIT_BLOCK_ROWS)
        at = blocks.get(block)
        if at is None:
            at = self.rom.allocate(EDIT_BLOCK_BYTES)
            self.rom.write(at, bytes(EDIT_BLOCK_ROWS*4)+EDIT_BLOCK_TAG)
            self.rom.write_pointer(self.edit_directory+block*4, at)
        row = self.rom.allocate(EDIT_ROW_BYTES)
        self.rom.write(row, payload+EDIT_ROW_TAG)
        self.rom.write_pointer(at+inner*4, row)
        return EDIT_FLAG+slot

    def _release_edit(self, token, blocks, row):
        block, inner = divmod(token-EDIT_FLAG, EDIT_BLOCK_ROWS)
        at = blocks[block]
        self.rom.write(at+inner*4, bytes(4))
        self.rom.release(row, row+EDIT_ROW_BYTES)
        if self.rom.read(at, EDIT_BLOCK_ROWS*4) == bytes(EDIT_BLOCK_ROWS*4):
            self.rom.write(self.edit_directory+block*4, bytes(4))
            self.rom.release(at, at+EDIT_BLOCK_BYTES)

    def write(self, species, payload):
        """Change one complete five-slot record, preserving every other species."""
        cell = self._index_address(species)
        if not isinstance(payload, (bytes, bytearray)) or len(payload) != ROW_SIZE:
            raise RomError('Packed evolution editing requires a complete five-slot row')
        payload = bytes(payload)
        if species == 133:
            raise RomError('Eevee evolution editing uses its native ten-slot record')
        with self.rom.transaction(f'Edit evolutions {species}'):
            tokens, blocks, rows = self._state()
            old = tokens[species]
            if self.rom.read(rows[old], ROW_SIZE) == payload:
                return
            if species in (0, 412):
                raise RomError('Reserved evolution records cannot be repurposed')
            references = Counter(tokens)
            shared = next((token for token in references if self.rom.read(rows[token], ROW_SIZE) == payload), None)
            if shared is None:
                if references[old] == 1:
                    self.rom.write(rows[old], payload)
                    return
                shared = next((token for token in range(self.base_count) if not references[token]), None)
                if shared is None:
                    shared = self._store_edit(blocks, rows, payload)
                else:
                    self.rom.write(rows[shared], payload)
            self.rom.write(cell, struct.pack('<H', shared))
            if old >= EDIT_FLAG and references[old] == 1:
                self._release_edit(old, blocks, rows[old])

    def native_code(self):
        offsets = self.index, self.directory, self.edit_directory, self.zero
        return decoder(self.species_count, self.base_count, *(GBA_BASE+at for at in offsets))


def discover(rom):
    """Recover the editable row shape from the complete installed native decoder."""
    if rom.sha256 != VERIFIED_SHA256 or rom.source[LOOKUP_ENTRY:LOOKUP_ENTRY+12] != LOOKUP_STOCK:
        return None
    hook = rom.read(LOOKUP_ENTRY, 12)
    if hook[:4] != LOOKUP_PREFIX or hook[8:] != LOOKUP_SUFFIX:
        return None
    reference, = struct.unpack_from('<I', hook, 4)
    address = reference-GBA_BASE-1
    template_values = tuple(0x721234A0+i for i in range(6))
    template = decoder(*template_values)
    if (address, address+len(template)) not in rom.allocations:
        return None
    payload = rom.read(address, len(template))
    locations = (template.index(struct.pack('<I', value)) for value in template_values)
    count, base_count, *pointers = (struct.unpack_from('<I', payload, offset)[0] for offset in locations)
    if (not 1322 <= count < EDIT_FLAG or not 0 < base_count <= count
            or any(pointer & 3 or not GBA_BASE <= pointer < GBA_BASE+len(rom.source) for pointer in pointers)):
        return None
    rows = PackedEvolutionRows(rom, count, base_count, *(pointer-GBA_BASE for pointer in pointers))
    if payload != rows.native_code():
        return None

    # Trust the installed native species capacity, not just the decoder's
    # own count. This reader does not itself authorize species expansion.
    from .capacity import SPECIES_COUNT_LITERALS
    from .species_native_limits import LIMITS

    total, *maximums = SPECIES_COUNT_LITERALS
    if (rows._word(total) != count
            or any(rows._word(at) != count-1 for at in (*maximums, *LIMITS))):
        return None
    base_blocks = (base_count+BASE_BLOCK_ROWS-1)//BASE_BLOCK_ROWS
    extents = ((rows.index, count*2), (rows.directory, base_blocks*4),
               (rows.edit_directory, rows.edit_blocks*4), (rows.zero, ROW_SIZE))
    if any((at, at+size) not in rom.allocations for at, size in extents):
        return None
    return rows
