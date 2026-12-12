"""Relocate the verified UE55 egg table without changing its native search bound."""

import struct

from .rom import RomError


SOURCE_SHA256 = "54fcca2edaeb359867d7bd3fc5bd88687e84ea069488be1b0a011bb3eefae6cc"
SOURCE_OFFSET, SOURCE_WORDS = 0x1D780CC, 3036
POINTERS = (0x703F0, 0x70468)
BOUND_OFFSET, NATIVE_LAST_INDEX = 0x70464, 3896
# The search ignores FFFF and reads index 3896 before BHI exits. Its relocated
# allocation therefore needs one more halfword than this inclusive bound.
NATIVE_READ_WORDS, MAX_PAYLOAD_WORDS = 3897, 3896
NATIVE_EVIDENCE = ((0x703E0, "034d2988"),
                   (0x703FE, "1948194d824209d8"),
                   (0x70406, "500040190188"),
                   (0x70446, "0f2a05d8"),
                   (BOUND_OFFSET, "380f0000"))
SPLIT_HOOKS = ((0x703E0, bytes.fromhex("034d2988034fd819")),
               (0x703FC, bytes.fromhex("020c1948194d8242")))


def _split_code(base, table, words):
    """Build two Thumb trampolines; all constants are in the same allocation."""
    code = []
    literals = []

    def op(value):
        code.append(value)

    def ldr(register, value):
        literals.append((len(code), register, value))
        op(0)

    ldr(0, 1200)
    op(0x4283)  # cmp r3, r0
    op(0xD301)  # bcc old
    ldr(5, 0x08000000 + table)
    op(0xE000)  # b selected
    ldr(5, 0x08000000 + SOURCE_OFFSET)
    op(0x8829)  # ldrh r1, [r5]
    ldr(7, 20000)
    op(0x19D8)  # adds r0, r3, r7
    ldr(4, 0x080703E9)
    op(0x46A6)  # mov lr, r4
    op(0x2400)
    op(0x4770)  # bx lr
    second = len(code) * 2
    op(0x0C02)  # lsrs r2, r0, #16
    ldr(0, 1200)
    op(0x4283)
    op(0xD301)
    ldr(0, words - 1)
    op(0xE000)
    ldr(0, NATIVE_LAST_INDEX)
    op(0x4282)  # cmp r2, r0; preserve flags through return
    ldr(1, 0x08070405)
    op(0x4708)
    if len(code) % 2:
        op(0x46C0)
    data = bytearray(struct.pack(f"<{len(code)}H", *code))
    for index, register, value in literals:
        at = len(data)
        pc = (base + index * 2 + 4) & ~3
        displacement = base + at - pc
        if displacement < 0 or displacement % 4 or displacement > 1020:
            raise RomError("Split egg reader literal out of range")
        struct.pack_into("<H", data, index * 2, 0x4800 | register << 8 | displacement // 4)
        data += struct.pack("<I", value)
    return bytes(data), second


def _validate_payload(payload, species_count=1201, move_count=939):
    if (type(species_count) is not int or not 1 <= species_count < 45535
            or type(move_count) is not int or not 1 <= move_count <= 20000):
        raise RomError("Egg table species/move limits are invalid")
    if not isinstance(payload, (bytes, bytearray, memoryview)) or len(payload) < 2 or len(payload) % 2:
        raise RomError("Egg payload must contain complete little-endian halfwords")
    words = struct.unpack(f"<{len(payload) // 2}H", payload)
    try:
        terminal = words.index(65535)
    except ValueError:
        raise RomError("Egg payload has no terminating FFFF") from None
    if terminal + 1 > MAX_PAYLOAD_WORDS or any(word != 65535 for word in words[terminal + 1:]):
        raise RomError("Egg payload exceeds the verified native search capacity or contains data after its terminator")
    seen, species = set(), None
    for value in words[:terminal]:
        if 20001 <= value < 20000 + species_count:
            species = value - 20000
            if species in seen:
                raise RomError("Duplicate egg species marker")
            seen.add(species)
        elif species is None or not 1 <= value < move_count:
            raise RomError("Egg table contains an invalid marker or move ID")
    return bytes(payload[:(terminal + 1) * 2])


class EggExpansion:
    def __init__(self, rom):
        if rom.sha256 != SOURCE_SHA256 or len(rom.source) != 0x2000000:
            raise RomError("Egg expansion requires the exact verified UE55 source")
        self.rom = rom
        for at, expected in NATIVE_EVIDENCE:
            if rom.source[at:at + len(expected) // 2] != bytes.fromhex(expected):
                raise RomError("Egg native search evidence differs")
        for at in POINTERS:
            if struct.unpack_from("<I", rom.source, at)[0] != SOURCE_OFFSET + 0x08000000:
                raise RomError("Egg native pointer evidence differs")
            rom.authorize(at, at + 4, "UE55 verified egg table pointer")
        for at, original in SPLIT_HOOKS:
            if not rom._writable(at, at + len(original)):
                rom.authorize(at, at + len(original), "UE55 split egg reader hook")

    @property
    def split_active(self):
        return self.rom.read(SPLIT_HOOKS[0][0], 2) == bytes.fromhex("0048")

    def split_layout(self):
        if not self.split_active:
            return None
        rom = self.rom
        hook = rom.read(SPLIT_HOOKS[0][0], 8)
        if hook[:4] != bytes.fromhex("00480047"):
            raise RomError("Invalid split egg reader first hook")
        code = struct.unpack_from("<I", hook, 4)[0] - 0x08000001
        allocation = next(((a, b) for a, b in rom.allocations if a == code), None)
        if allocation is None:
            raise RomError("Split egg reader has no code allocation")
        raw = rom.read(* (code, allocation[1] - code))
        # Table pointer and bound are stored in the verified literal pool.
        if len(raw) < 8:
            raise RomError("Split egg reader code is truncated")
        def literal(index):
            opcode = struct.unpack_from("<H", raw, index * 2)[0]
            target = ((code + index * 2 + 4) & ~3) + (opcode & 255) * 4 - code
            if target < 0 or target + 4 > len(raw):
                raise RomError("Split egg reader literal is outside its allocation")
            return struct.unpack_from("<I", raw, target)[0]
        table = literal(3) - 0x08000000
        words = literal(17) + 1
        expected, second = _split_code(code, table, words)
        if raw != expected or rom.read(SPLIT_HOOKS[1][0], 8) != bytes.fromhex("00490847") + struct.pack("<I", 0x08000001 + code + second):
            raise RomError("Split egg reader code or second hook differs")
        if (table, table + words * 2) not in rom.allocations or not 1 <= words <= MAX_PAYLOAD_WORDS:
            raise RomError("Split egg table has no bounded allocation")
        return {"code": code, "table": table, "words": words}

    def install_split(self, words):
        if type(words) is not int or not 1 <= words <= MAX_PAYLOAD_WORDS:
            raise RomError("Split egg table capacity is invalid")
        if self.active or self.split_active or self.validate():
            raise RomError("Split egg reader requires an unmodified native egg table")
        original = _validate_payload(self.rom.read(SOURCE_OFFSET, SOURCE_WORDS * 2), *self._counts())
        values = struct.unpack(f"<{len(original) // 2}H", original)
        if any(21200 <= value < 20000 + self._counts()[0] for value in values):
            raise RomError("Original egg table already contains new species; migrate those records before splitting")
        for at, original in SPLIT_HOOKS:
            if self.rom.source[at:at + len(original)] != original or self.rom.read(at, len(original)) != original:
                raise RomError("Split egg reader source instructions differ")
        with self.rom.transaction("Install bounded split egg reader"):
            table = self.rom.allocate(words * 2)
            # Calculate code size independently of its allocated address.
            template, _ = _split_code(0, table, words)
            code = self.rom.allocate(len(template))
            payload, second = _split_code(code, table, words)
            self.rom.write(code, payload)
            self.rom.write(SPLIT_HOOKS[0][0], bytes.fromhex("00480047") + struct.pack("<I", 0x08000001 + code))
            self.rom.write(SPLIT_HOOKS[1][0], bytes.fromhex("00490847") + struct.pack("<I", 0x08000001 + code + second))
            if self.validate():
                raise RomError(self.validate()[0]["message"])
        return self.split_layout()

    @property
    def offset(self):
        return self.rom.pointer(POINTERS[0])

    @property
    def active(self):
        return self.offset != SOURCE_OFFSET

    @property
    def word_count(self):
        if not self.active:
            return SOURCE_WORDS
        for start, end in self.rom.allocations:
            if start == self.offset and end - start == NATIVE_READ_WORDS * 2:
                return NATIVE_READ_WORDS
        raise RomError("Relocated egg table has no complete approved native-read allocation")

    @property
    def capacity(self):
        return MAX_PAYLOAD_WORDS if self.active else SOURCE_WORDS

    def _counts(self):
        from .capacity import MAX_NEW_IDS, new_id_count
        species, moves = (new_id_count(self.rom, category) for category in ("species", "moves"))
        if species > MAX_NEW_IDS["species"]:
            from .native_next103_species import grown_layout

            if grown_layout(self.rom) is None:
                raise RomError("Egg table native species capacity signal is invalid")
        if species < 0 or not 0 <= moves <= MAX_NEW_IDS["moves"]:
            raise RomError("Egg table native species/move capacity signals are invalid")
        return 1200 + species, 938 + moves

    def relocate(self, payload):
        if self.split_active:
            raise RomError("A split egg table cannot be relocated as one contiguous table")
        payload = _validate_payload(payload, *self._counts())
        errors = self.validate()
        if errors:
            raise RomError(errors[0]["message"])
        with self.rom.transaction("Expand egg table with bounded native reads"):
            if self.active:
                offset = self.offset
            else:
                recovery = getattr(self, "space_recovery", None)
                if recovery is not None and recovery.active:
                    recovery.retire_tables([(SOURCE_OFFSET, SOURCE_OFFSET + SOURCE_WORDS * 2)])
                offset = self.rom.allocate(NATIVE_READ_WORDS * 2)
            self.rom.write(offset, payload + b"\xff" * (NATIVE_READ_WORDS * 2 - len(payload)))
            for at in POINTERS:
                self.rom.write_pointer(at, offset)
            errors = self.validate()
            if errors:
                raise RomError(errors[0]["message"])
        return self.offset, self.word_count

    def validate(self):
        try:
            offset, count = self.offset, self.word_count
            if self.rom.pointer(POINTERS[1]) != offset:
                raise RomError("Egg native pointers disagree")
            split = self.split_layout()
            if split and offset != SOURCE_OFFSET:
                raise RomError("Split egg table cannot use a relocated original table")
            if not split:
                for at, original in SPLIT_HOOKS:
                    if self.rom.read(at, len(original)) != original:
                        raise RomError("Egg native reader instructions differ")
            for at, expected in NATIVE_EVIDENCE:
                if split and at in (0x703E0, 0x703FE):
                    continue
                if self.rom.read(at, len(expected) // 2) != bytes.fromhex(expected):
                    raise RomError("Egg native search code or bound changed")
            original = _validate_payload(self.rom.read(offset, count * 2), *self._counts())
            if split:
                words = struct.unpack(f"<{len(original) // 2}H", original)
                if any(21200 <= value < 20000 + self._counts()[0] for value in words):
                    raise RomError("Original egg table contains a new species marker in split mode")
                raw = _validate_payload(self.rom.read(split["table"], split["words"] * 2), *self._counts())
                words = struct.unpack(f"<{len(raw) // 2}H", raw)
                if any(20001 <= value < 21200 for value in words):
                    raise RomError("Split egg table contains an original species marker")
            return []
        except (RomError, struct.error) as exc:
            return [{"severity": "error", "message": f"Egg expansion: {exc}"}]
