"""Extend only four native ability restriction lists with pinned Gen9 flags.

Rules: rh-hideout/pokeemerald-expansion@201cbf9668b92cf66eabff8ba31aeef5314f6a1a,
src/data/abilities.h SHA256 c3b041279967171e55b55b8bd5fcd7d3c904cdf93120736cb98d211d331c97be.
The shared u16 membership function also serves unrelated tables; their results
and all original entries remain native. No new battle state is allocated.
"""
import hashlib
import struct

from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble

HOOK = 0x1D66E84
BEFORE = bytes.fromhex('054a0b88934204d0')
SUPPRESS, SWAP, OVERWRITE, COPY = (0x09D79DBE, 0x09D79DDA, 0x09D79DFC, 0x09D79E18)
RESTRICTED = (353, 354, 356, 357, 376, 377, 378, 379, 380)
IMMUTABLE = (353, 377)
NAMES = ('全能变身', '发号施令', '古代活性', '夸克充能', '面影辉映',
         '太晶变形', '太晶甲壳', '归零化境', '毒傀儡')
DEPENDENCIES = (
    (HOOK, 0x1D66EA0, 'dab912227262f321a8279578acc4e3a2d0bbf73729bad8846f1fd66cac0cd218'),
    (0x1D79DBE, 0x1D79DDA, '13229a42b42093ded996ea605e014f7ee5cab4559f453b9b10e75d2b51345fe2'),
    (0x1D79DDA, 0x1D79DFC, '5399c2aff3667f6fbcbe3e928ec4a3dace4bbbc4fe8a84daf3b71c77c3c2f930'),
    (0x1D79DFC, 0x1D79E18, '89e425cce2ad72694994e41dc4c65ce876cd366d3f1abace83573c32af9c1000'),
    (0x1D79E18, 0x1D79E48, 'ab99ae511de00578d6147812c24f07871e4090758127f29a67f7f84578758007'),
)


def entry():
    return _assemble([
        ('ldr', 2, SWAP), ('h', 0x4291), ('b', 0, 'copy'),
        ('ldr', 2, COPY), ('h', 0x4291), ('b', 0, 'copy'),
        ('ldr', 2, SUPPRESS), ('h', 0x4291), ('b', 0, 'immutable'),
        ('ldr', 2, OVERWRITE), ('h', 0x4291), ('b', 1, 'native'),
        ('label', 'immutable'),
        ('ldr', 2, 353), ('h', 0x4290), ('b', 0, 'yes'),
        ('ldr', 2, 377), ('h', 0x4290), ('b', 0, 'yes'), ('b', 14, 'native'),
        ('label', 'copy'),
        # Three unsigned ranges exactly cover the nine reviewed full u16 IDs.
        ('ldr', 2, 353), ('h', 0x1A83, 0x2B01), ('b', 9, 'yes'),
        ('ldr', 2, 356), ('h', 0x1A83, 0x2B01), ('b', 9, 'yes'),
        ('ldr', 2, 376), ('h', 0x1A83, 0x2B04), ('b', 9, 'yes'),
        ('label', 'native'), ('ldr', 2, 0xFFFF),
        ('label', 'loop'), ('h', 0x880B, 0x4293), ('b', 0, 'no'),
        ('h', 0x3102, 0x4283), ('b', 1, 'loop'),
        ('label', 'yes'), ('h', 0x2001, 0x4770),
        ('label', 'no'), ('h', 0x2000, 0x4770),
    ])


def hook(target):
    return bytes.fromhex('004b1847') + struct.pack('<I', GBA_BASE + target + 1)


def _dependencies(rom, installed):
    if rom.sha256 != VERIFIED_SHA256:
        raise RomError('Native ability restrictions source fingerprint differs')
    for start, end, digest in DEPENDENCIES:
        if hashlib.sha256(rom.source[start:end]).hexdigest() != digest:
            raise RomError('Native ability restriction source dependency differs')
        current = bytearray(rom.read(start, end - start))
        if installed and start == HOOK:
            current[:len(BEFORE)] = BEFORE
        if hashlib.sha256(current).hexdigest() != digest:
            raise RomError('Native ability restriction helper or original list differs')


def authorize(rom):
    _dependencies(rom, rom.read(HOOK, 8) != BEFORE)
    if not rom._writable(HOOK, HOOK + 8):
        rom.authorize(HOOK, HOOK + 8, 'Shared native full-width ability restrictions')


def approved_native_dependency(rom):
    """Accept the helper change only when its complete owned implementation matches."""
    if rom.read(HOOK, 8) == BEFORE:
        return False
    raw = rom.read(HOOK, 8)
    at = struct.unpack_from('<I', raw, 4)[0] - GBA_BASE - 1
    payload = entry()
    if (raw != hook(at) or (at, at + len(payload)) not in rom.allocations
            or rom.read(at, len(payload)) != payload):
        raise RomError('Native ability restrictions hook or complete owned runtime differs')
    _dependencies(rom, True)
    return True


def _identities(project):
    for ident, name in zip(RESTRICTED, NAMES):
        if project.adapter.get_record('abilities', ident)['name'].strip() != name:
            raise RomError('Native ability restriction identity differs')


def validate(project):
    try:
        if approved_native_dependency(project.rom):
            _identities(project)
        return []
    except (RomError, IndexError, KeyError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': 'Native ability restrictions: ' + str(error)}]


def install(project):
    rom = project.rom
    authorize(rom)
    if rom.read(HOOK, 8) != BEFORE:
        raise RomError('Native ability restriction hook has already changed')
    _identities(project)
    with rom.transaction('Extend native operation-specific ability restriction queries'):
        payload = entry()
        at = _allocate_best(rom, len(payload), 0, len(rom.data))
        rom.write(at, payload)
        rom.write(HOOK, hook(at))
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'abilities': list(RESTRICTED), 'code': at, 'bytes': len(payload),
            'suppression_and_overwrite': list(IMMUTABLE), 'copy_and_swap': list(RESTRICTED)}
