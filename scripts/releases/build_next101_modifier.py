"""Build a separate next101 ROM with the local 5.5 Key Item editor."""

from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import struct

from release_tools import ROOT

from gba_tool.adapters import encode_text
from gba_tool.item_addition import ICON_REFERENCES
from gba_tool.project import atomic_write
from gba_tool.rom import GBA_BASE
from next101_modifier_items import apply as apply_item_icons, patches as item_preview_patches
from next101_modifier_portrait import apply as apply_portraits, patches as portrait_patches


BASE_ROM = ROOT / 'artifacts/ue56-next101-development/究极绿宝石V5.5.1.gba'
DONOR_ROM = ROOT / 'workspace/base/究极绿宝石5.5.gba'
OUTPUT = ROOT / 'outputs/究极绿宝石V5.5.1交付/究极绿宝石V5.5.1（next101）-含修改器.gba'
BASE_SHA = '897a89c6bb29ed8fdca6c75d6e0f0c0cfc2a2fac89774c0b893de461ba8f3bc5'
DONOR_SHA = '2c33a082a8d8d3ee70e8ba36f9f565572d4ac0510b4b9b31099de0413702a8ac'
RUNTIME, RUNTIME_END = 0x1F7C9A0, 0x1F8172C
ITEM, ITEM_SIZE, DONOR_ITEM = 72, 44, 0xFC38DC
ITEM_POINTER, ABILITY_POINTER = 0x1C8, 0x1D73A50
ITEM_BEFORE = bytes.fromhex('3d3d3d3d3d3d3d3dff0000000000480000000000a0fe57080000010421e80f08000000000000000000000000')
ITEM_NAME = '修改器'
DESCRIPTION = '修改宝可梦和\n背包等数据'
ITEM_ICON_SOURCE = 363  # 声音记录器
PC_SCRIPT = 0x08271D92
PC_REFERENCES = (0x09C26C, 0x09C570)
PC_CONFIRMATION = '修改器在背包的重要道具中。'
EDITOR_LABELS = (
    (0x1F815C1, bytes.fromhex('fc010ff9150f740b3bff')),
    (0x1F815CB, bytes.fromhex('fc010fd6d9e8d500a1ada5a9ff')),
)
LABEL_CHECKSUM = 0x1F7CD78


def read_checked(path, fingerprint):
    data = path.read_bytes()
    if len(data) != 0x2000000 or sha256(data).hexdigest() != fingerprint:
        raise ValueError(f'Unexpected ROM version: {path}')
    return data


def label_checksum(base, labels):
    # Match the native editor startup's checksum over the two label strings.
    table = struct.unpack_from('<256H', base, 0x32A3D8)
    state = 0x1121
    for byte in labels:
        state = (state >> 8) ^ table[(state ^ byte) & 255]
    return state ^ 0xFFFF


def editor_patches(base, donor):
    runtime = bytearray(donor[RUNTIME:RUNTIME_END])
    # The target stores each species' three ability IDs as halfwords.
    struct.pack_into('<H', runtime, 0x1F801DA - RUNTIME, 0x8805)
    struct.pack_into('<I', runtime, 0x1F80238 - RUNTIME, struct.unpack_from('<I', base, ABILITY_POINTER)[0])
    label_at = EDITOR_LABELS[0][0] - RUNTIME
    label_size = sum(len(label) for _, label in EDITOR_LABELS)
    label_end = label_at + label_size
    checksum_at = LABEL_CHECKSUM - RUNTIME
    if label_checksum(base, runtime[label_at:label_end]) != struct.unpack_from('<I', runtime, checksum_at)[0]:
        raise ValueError('The source editor label checksum differs')
    for address, label in EDITOR_LABELS:
        at = address - RUNTIME
        if runtime[at:at + len(label)] != label:
            raise ValueError(f'Unexpected editor label at {address:#x}')
        runtime[at:at + len(label)] = encode_text(' ' * (len(label) - 1))
    struct.pack_into('<I', runtime, checksum_at, label_checksum(base, runtime[label_at:label_end]))
    apply_portraits(runtime, RUNTIME)
    apply_item_icons(runtime, RUNTIME)
    runtime += encode_text(DESCRIPTION)
    row = bytearray(donor[DONOR_ITEM:DONOR_ITEM+ITEM_SIZE])
    row[:14] = encode_text(ITEM_NAME, 14)
    struct.pack_into('<I', row, 20, GBA_BASE + RUNTIME_END)
    item_at = struct.unpack_from('<I', base, ITEM_POINTER)[0] - GBA_BASE + ITEM_SIZE * ITEM
    return [(RUNTIME, bytes([255]) * len(runtime), bytes(runtime)), (item_at, ITEM_BEFORE, bytes(row))]


def item_icon_patches(base):
    table, second = (struct.unpack_from('<I', base, ref)[0] - GBA_BASE for ref in ICON_REFERENCES)
    row = table + ITEM * 8
    source = table + ITEM_ICON_SOURCE * 8
    fallback = base[table:table + 8]
    icon = base[source:source + 8]
    if table != second or base[row:row + 8] != fallback or icon == fallback:
        raise ValueError('Unexpected modifier icon table')
    return [(row, fallback, icon)]


def pc_patches(base):
    start = (RUNTIME_END + len(encode_text(DESCRIPTION)) + 3) & ~3
    branch_at = GBA_BASE + start + struct.calcsize('<8H3I')
    grant_at = branch_at + struct.calcsize('<BIBI')
    prefix = b'\x69' + struct.pack('<BHHBHH', 0x47, ITEM, 1, 0x21, 0x800D, 1)
    add = struct.pack('<BHHBHH', 0x44, ITEM, 1, 0x21, 0x800D, 0)
    success_at = grant_at + len(prefix) + len(add) + 2 * struct.calcsize('<BBI')
    failure_at = success_at + 10
    success_text = encode_text(PC_CONFIRMATION)
    failure_text = encode_text('重要道具口袋已满。')

    def message(address):
        return struct.pack('<BBI4B', 0x0F, 0, address, 0x09, 0x04, 0x6C, 0x02)

    # R changes the field script pointer; an ordinary A press follows the original PC script.
    hook = struct.pack('<8H3I', 0x4803, 0x8800, 0x05C0, 0xD502, 0x4802, 0x4903, 0x6001,
                       0x4770, 0x030022EC, 0x03000E48, grant_at)
    branch = struct.pack('<BIBI', 0x23, GBA_BASE + start + 1, 0x05, PC_SCRIPT)
    grant = prefix + struct.pack('<BBI', 0x06, 1, success_at) + add + struct.pack('<BBI', 0x06, 1, failure_at)
    text_at = failure_at + 10
    payload = hook + branch + grant + message(text_at) + message(text_at + len(success_text))
    payload += success_text + failure_text
    if base[PC_SCRIPT-GBA_BASE:PC_SCRIPT-GBA_BASE+12] != bytes.fromhex('69160480000025d9002f0400'):
        raise ValueError('The original PC script differs')
    pointers = [(ref, struct.pack('<I', PC_SCRIPT), struct.pack('<I', branch_at)) for ref in PC_REFERENCES]
    return [(start, b'\xff' * len(payload), payload), *pointers]


def overlay(base, patches):
    image = bytearray(base)
    previous_end = 0
    for start, before, after in sorted(patches):
        end = start + len(after)
        if start < previous_end or len(before) != len(after) or base[start:end] != before:
            raise ValueError(f'Unexpected or overlapping patch range at {start:#x}')
        image[start:end] = after
        previous_end = end
    return bytes(image)


def modifier_patches(base, donor):
    return (editor_patches(base, donor) + item_icon_patches(base)
            + pc_patches(base) + portrait_patches() + item_preview_patches())


def candidate(base_rom=BASE_ROM, base_sha=BASE_SHA):
    base = read_checked(base_rom, base_sha)
    donor = read_checked(DONOR_ROM, DONOR_SHA)
    return overlay(base, modifier_patches(base, donor))


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('output', nargs='?', type=Path, default=OUTPUT)
    out = parser.parse_args().output
    image = candidate()
    atomic_write(out, image)
    print(f'{out.resolve()}  {sha256(image).hexdigest()}')
