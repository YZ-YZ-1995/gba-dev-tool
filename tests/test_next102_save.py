"""Exercise migration of duplicated item IDs in both Flash generations."""

import struct
import unittest

from scripts.releases import next102_save as migration
from gba_tool import native_compact_item_save as compact


def serialize(data, counter, rotation):
    sections = []
    for logical, (primary, extra, _) in enumerate(migration.SECTIONS):
        body = data[primary] + data[extra]
        tag = migration._tag(body, logical, counter)
        sections.append(body + migration.FOOTER.pack(tag, logical, 1, migration.SIGNATURE, counter))
    return b''.join(sections[rotation:] + sections[:rotation])


def deserialize(save, slot):
    ram = bytearray(migration.EWRAM_SIZE)
    physical = slot * migration.GENERATION_SIZE
    for _ in migration.SECTIONS:
        sector = save[physical:physical + migration.SECTOR_SIZE]
        logical, = struct.unpack_from('<H', sector, compact.LOGICAL)
        primary, extra, size = migration.SECTIONS[logical]
        ram[primary], ram[extra] = sector[:size], sector[size:compact.DATA_END]
        physical += migration.SECTOR_SIZE
    return ram


class SaveMigrationTests(unittest.TestCase):
    def setUp(self):
        self.data = bytearray(migration.EWRAM_SIZE)
        self.expected = bytearray(migration.EWRAM_SIZE)
        self.put_word = struct.Struct('<H').pack_into
        self.encryption_key = 0xE2D9
        self.flash_tail = bytes(range(256)) * 64 + bytes(range(16))
        self.base = migration._location(compact.SB1 | 1, 0)
        self.base2 = migration._location(compact.SB2 | 1, 0)
        for memory in (self.data, self.expected):
            self.put_word(memory, self.base2 + 0xAC, self.encryption_key)

    def set_slot(self, address, *, old, new, key):
        for ram, (item, count) in ((self.data, old), (self.expected, new)):
            migration.SLOT.pack_into(ram, address, item, count ^ key)

    def set_mon(self, address, *, old, new):
        for ram, item in ((self.data, old), (self.expected, new)):
            ram[address + 19] = 2
            self.put_word(ram, address + 32, 25)
            self.put_word(ram, address + 34, item)
            self.put_word(ram, address + 28, 25 + item)

    def payload(self, rtc=True):
        tail = self.flash_tail if rtc else self.flash_tail[:-16]
        return serialize(self.data, 21, 12) + serialize(self.data, 20, 1) + tail

    def test_complete_mapping_and_merged_stacks_preserve_both_generations(self):
        bag = 0x0203D030 - migration.EWRAM
        berries = 0x0203D308 - migration.EWRAM
        pc = self.base + 0x498
        box = migration._location(compact.STORAGE | 1, 4)
        berry_ids = {762, 763, 764, 765}
        for index, (old, new) in enumerate(migration.ITEM_MAP.items()):
            pocket = berries if old in berry_ids else bag
            quantity = 17 if old == 762 else 10
            self.set_slot(pocket + 4 * index, old=(old, 10), new=(new, quantity), key=self.encryption_key)
            self.set_slot(pc + 4 * index, old=(old, 2), new=(new, 7), key=0)
            self.set_slot(pc + 4 * (index + 20), old=(new, 5), new=(0, 0), key=0)
            self.set_mon(box + 80 * index, old=old, new=new)

        self.set_slot(berries + 4 * 17, old=(141, 7), new=(0, 0), key=self.encryption_key)
        self.set_slot(berries + 4 * 18, old=(139, 11), new=(139, 11), key=self.encryption_key)
        self.set_mon(self.base + 0x238, old=754, new=533)
        self.set_mon(0x0203D644 - migration.EWRAM, old=767, new=538)
        self.data[self.base + 8] = self.expected[self.base + 8] = 99
        self.data[box + 19 + 80 * 14] = self.expected[box + 19 + 80 * 14] = 1
        self.put_word(self.data, box + 34 + 80 * 14, 761)
        self.put_word(self.expected, box + 34 + 80 * 14, 761)
        payload = self.payload()
        revised, report = migration.migrate(payload)

        self.assertEqual(revised[2 * migration.GENERATION_SIZE:], self.flash_tail)
        for slot, generation in enumerate(report['generations']):
            self.assertEqual(deserialize(revised, slot), self.expected)
            self.assertEqual(generation['counter'], 21 - slot)
            self.assertEqual(set(generation['bag']), set(migration.ITEM_MAP))
            self.assertEqual(set(generation['pc']), set(migration.ITEM_MAP))
            self.assertEqual(set(generation['held']), set(migration.ITEM_MAP))
        for at in range(0, 2 * migration.GENERATION_SIZE, migration.SECTOR_SIZE):
            tail = slice(at + compact.LOGICAL, at + migration.SECTOR_SIZE)
            self.assertEqual(revised[tail], payload[tail])
        self.assertEqual(migration.migrate(revised)[0], revised)

    def test_nested_checksums_and_invalid_backup(self):
        facility = self.base2 + compact.FACILITIES[0][0]
        gift = self.base + compact.GIFT_SCRIPT
        for ram, item in ((self.data, 765), (self.expected, 715)):
            self.put_word(ram, facility + 0x36, item)
            struct.pack_into('<I', ram, facility + 0xE8, item << 16)
            ram[gift], ram[gift + 15] = 0x79, 2
            self.put_word(ram, gift + 4, item)
            crc = migration._crc(ram[gift:gift + migration.GIFT_BYTES])
            struct.pack_into('<I', ram, self.base + compact.GIFT_CRC, crc)
        save = self.payload(rtc=False)
        revised, _ = migration.migrate(save)
        self.assertEqual(deserialize(revised, 0), self.expected)
        self.assertEqual(deserialize(revised, 1), self.expected)
        damaged = bytearray(save)
        damaged[migration.GENERATION_SIZE + 1] ^= 1
        with self.assertRaisesRegex(ValueError, 'Flash slot 1'):
            migration.migrate(damaged)

    def test_overflow_is_rejected_and_blank_backup_is_preserved(self):
        start = self.base + 0x498
        self.set_slot(start, old=(762, 998), new=(141, 998), key=0)
        self.set_slot(start + 4, old=(141, 2), new=(141, 2), key=0)
        with self.assertRaisesRegex(ValueError, 'exceed 999'):
            migration.migrate(self.payload())
        self.set_slot(start + 4, old=(141, 1), new=(141, 1), key=0)
        save = serialize(self.data, 1, 0) + b'\xff' * migration.GENERATION_SIZE + self.flash_tail
        revised, report = migration.migrate(save)
        self.assertEqual(revised[migration.GENERATION_SIZE:], save[migration.GENERATION_SIZE:])
        self.assertEqual(len(report['generations']), 1)
        self.assertEqual(migration.SLOT.unpack_from(deserialize(revised, 0), start), (141, 999))
