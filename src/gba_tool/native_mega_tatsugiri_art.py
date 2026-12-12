"""Use one battle picture profile for Mega Tatsugiri."""

from hashlib import sha256
import struct

from . import native_mega_feraligatr as mega, native_ogerpon_mask_art as art
from . import native_ogerpon_mask_summary as summary, native_saved_form_art as saved
from . import native_tatsugiri_pose as poses
from .compressed_map_rows import _references
from .native_mega_battle_art import selector_code
from .rom import GBA_BASE, RomError


PATH = 'graphics/pokemon/tatsugiri'
PICTURE_FOLDERS = ('mega', 'droopy/mega', 'stretchy/mega')
FILES = ('front.png', 'back.png', 'normal.pal', 'shiny.pal')
SOURCES = (
    ('b50a147386291c1fc0145265791d2b3db9ccec47db3674f55609578def7bb0a4',
     '4364a1fa833f6964654e981b701c5a356a7df34ad99795006141cf71ffc1e6d0'),
    ('244d7a32a710a6260ab286a567f0b055128480f59aecd057c1e65da428549d7e',
     'f194e504cf2511c4a4659cceee6eef0bd838facf6b8253ef201ec43020e616b4'),
    ('67ba5422bba2a628004b4723bf2a2d4bd77ad0442673ddc9fc064fcd53d5a947',
     '7394d9d70da2d0335218a6b7c0a22b39e5c825c068849d521b6e80ec4e3a3b5a'),
)
PALETTE_SOURCES = ('7e4f8c8221cabf439880bfdb9329c4aaabe005b3539454f9bb943d07506eef2a',
                   '37152a9763898ec5231e4778ee0c93aae95d6f55d4c6d9728fd0280e196436b1')
PALETTES = ('25f2512381ffd83f20ea64dae333aff7dffd855dc758e2e1f739371932f85719',
            '656cf7d929fd3dafc6543458b02797e918503bbf5281be02da4e6b208df62b42')
PICTURES = (
    ('28c510ab97a70ea6f0c49723d4b659efae83c803ef9073c22939cf107b15fdb2',
     'aa43170556fa3d0d934a5029479d30c347a8148dd68608655eb8178f8960254a'),
    ('2a893f2ddc32ca6713835539ef74e28e6980703679002de831c56c467ce721e3',
     '8d5946ee6c605e0ce38013dda90a5cc8c836699a194389ab0916cd6e0727dbce'),
    ('8205a240996c36277410b67611e20da152b5114c2ac1f61411db1ad1b8a934cd',
     'eeb41cd2587a1a6e77bc92e53dc10b0c7650471457abd39550c7fac8f561dd2c'),
)
FRONT_AT_MEGA_OFFSET = ('21aafe2b840adcaeab7026c5e2abd65e25b68648fc847fc410640b8c5a1c56ef',
                        '7252364df305184ced957cf124663aca185f673ff0b2077b7576a51d72a13ccc',
                        'bb4c3b06125b9298f4baaccff37ae7a039e13755ff59a53cbb9b57e060184ce6')
MAGIC = b'TATMEGAR'
CANONICAL_MAGIC = b'TATMEGA2'
DIRECTORY = struct.Struct('<8s4I')


def _profile(index):
    folder, hashes, decoded = PICTURE_FOLDERS[index], SOURCES[index], PICTURES[index]
    paths = tuple(f'{PATH}/{folder}/{name}' for name in FILES[:2]) + tuple(
        f'{PATH}/mega/{name}' for name in FILES[2:])
    front, back, normal, shiny = saved.assets(paths, hashes + PALETTE_SOURCES, decoded + PALETTES)
    # The Mega front shifts upward by three pixels within the native anchor.
    return saved.move_picture(front, -3), back, normal, shiny


def assets():
    return tuple(_profile(index) for index in range(len(PICTURE_FOLDERS)))


def _dependencies(rom):
    installed = mega._owner(rom)
    tag = poses.routes(rom).get('tag')
    if not installed.get('tatsugiri_text') or not tag:
        raise RomError('Mega Tatsugiri battle art requires its installed Mega profile and saved poses')
    return installed['party'], tag


def _program(fallback, rows, party, tag, *, canonical=False):
    legacy = selector_code(poses.SPECIES, fallback, rows, party, tag=tag)
    if canonical:
        code = selector_code(poses.SPECIES, fallback, rows, party)
        # Keep the old allocation size and both existing incoming pointers.
        return code.ljust(len(legacy), b'\xFF') + DIRECTORY.pack(CANONICAL_MAGIC, fallback, rows, party, tag)
    return legacy + DIRECTORY.pack(MAGIC, fallback, rows, party, tag)


def owner(rom, selector):
    allocation_ends = dict(rom.allocations)
    start = selector - GBA_BASE
    end = allocation_ends.get(start)
    if start & 3 or end is None or end - start <= DIRECTORY.size:
        return None
    marker, fallback, rows, party, tag = DIRECTORY.unpack(rom.read(end - DIRECTORY.size, DIRECTORY.size))
    if marker not in (MAGIC, CANONICAL_MAGIC):
        return None
    canonical = marker == CANONICAL_MAGIC
    if (_dependencies(rom) != (party, tag)
            or rom.read(start, end - start) != _program(fallback, rows, party, tag, canonical=canonical)):
        raise RomError('Mega Tatsugiri graphics require the exact native party and saved-variant owners')
    fronts = FRONT_AT_MEGA_OFFSET[:1] if canonical else FRONT_AT_MEGA_OFFSET
    for index, front in enumerate(fronts):
        actual = art._paired_art(rom, allocation_ends, rows + index * 2 * art.ROW.size)
        expected = (front, PICTURES[index][1], *PALETTES)
        if tuple(sha256(raw).hexdigest() for raw in actual) != expected:
            raise RomError(f'Installed Mega Tatsugiri graphics differ for {poses.POSES[index]}')
    return fallback, rows


def _pose_spans(rom, rows, allocations):
    row = rows - GBA_BASE
    front, back, normal, _ = art.ROW.unpack(rom.read(row, art.ROW.size))
    shiny = art.ROW.unpack(rom.read(row + art.ROW.size, art.ROW.size))[2]
    starts = {row, normal - GBA_BASE, shiny - GBA_BASE}
    for pointer in (front, back):
        at = pointer - GBA_BASE
        starts.add(at)
        chunks = art.STREAM.unpack(rom.read(at, art.STREAM.size))
        if any(pointer & 1 for pointer in chunks):
            raise RomError('Mega Tatsugiri reclamation requires its original unfragmented artwork')
        starts.update(pointer - GBA_BASE for pointer in chunks)
    return {(at, allocations[at]) for at in starts}


def _release_plan(rom, rows, allocations):
    pair_size = 2 * art.ROW.size
    curly = _pose_spans(rom, rows, allocations)
    alternate = _pose_spans(rom, rows + pair_size, allocations) | _pose_spans(rom, rows + 2 * pair_size, allocations)
    spans = alternate - curly
    references = []
    for site, value in _references(rom.data, [{'start': a, 'end': b} for a, b in spans]):
        offset = (value - GBA_BASE) & 0x1FFFFFF
        target = next((a, b) for a, b in spans if a <= offset < b)
        references.append((site, target))
    releasable = spans.copy()
    # If a live or unclassified word points inside an allocation, retain it
    # and anything it references. Incoming words within retired data may go.
    while True:
        blocked = {target for site, target in references if target in releasable
                   and not any(a <= site and site + 4 <= b for a, b in releasable)}
        if not blocked:
            return sorted(releasable), sorted(spans - releasable)
        releasable -= blocked


def use_canonical_art(project):
    rom = project.rom
    owned = art._owner(rom)
    selector = owned.get('mega_tatsugiri_selector')
    if selector is None:
        raise RomError('Mega Tatsugiri battle artwork is missing')
    start = selector - GBA_BASE
    allocations = dict(rom.allocations)
    end = allocations[start]
    marker, fallback, rows, party, tag = DIRECTORY.unpack(rom.read(end - DIRECTORY.size, DIRECTORY.size))
    if marker != MAGIC:
        raise RomError('Mega Tatsugiri already uses canonical battle artwork')
    released, retained = _release_plan(rom, rows, allocations)
    with rom.transaction('Use one artwork profile for all Mega Tatsugiri poses'):
        rom.write(start, _program(fallback, rows, party, tag, canonical=True))
        for a, b in released:
            rom.release(a, b)
        if art._owner(rom) != owned:
            raise RomError('Canonical Mega Tatsugiri artwork changed an existing renderer route')
    return {'selector': selector, 'rows': rows, 'released': released,
            'reclaimed_bytes': sum(b - a for a, b in released), 'retained': retained}


def install(project):
    rom = project.rom
    owned = art._owner(rom)
    if 'mega_tatsugiri_rows' in owned:
        raise RomError('Mega Tatsugiri battle art is already installed')
    summary._owner(rom)
    previous = summary._programs(rom)
    fallback = art.selector(rom, owned)
    party, tag = _dependencies(rom)
    profile = _profile(0)
    with rom.transaction('Show the common Mega Tatsugiri pictures in battle'):
        placed = art.place_paired_art(project, (profile,), len(_program(fallback, GBA_BASE, party, tag, canonical=True)),
                                      reuse_streams=saved._resident(project, owned, poses.SPECIES, profile))
        rows, selector = placed['rows'], placed['selector']
        rom.write(selector - GBA_BASE, _program(fallback, rows, party, tag, canonical=True))
        rom.write(owned[art.SEED] - GBA_BASE, art._seed(selector))
        if art._owner(rom).get('mega_tatsugiri_rows') != rows:
            raise RomError('Mega Tatsugiri graphics did not reach the native renderer')
        summary.upgrade_forms(project, previous=previous)
    return placed
