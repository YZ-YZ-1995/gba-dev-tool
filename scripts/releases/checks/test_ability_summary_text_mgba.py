"""Verify complete ability description lines in the native mGBA party summary."""

from hashlib import sha256

from pathlib import Path
import struct

from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[3]

from gba_tool.ability_addition import DESCRIPTION_REFERENCES, NAME_REFERENCES
from gba_tool.adapters import decode_text, encode_text
from gba_tool.rom import GBA_BASE
from research_ue56_warp import Session, rgb_frame
from test_native_revival_blessing import call
from test_next36_mega_mgba import PARTY, STATE, gift, party_cpu
from test_ogerpon_mask_summary_mgba import open_summary

FIXTURE_SHA = '2ade168cc1a49d76feec6617c20d270b0e345ab1132f1550c2799a02d4100401'
GET_PARTY_ABILITY = 0x0806B6D8
SAMPLES = {9: 25, 18: 37, 342: 1262, 345: 1292, 346: 1244, 356: 1278, 366: 1275, 377: 1318, 380: 1319}

X_RANGE = range(87, 236)
ROW_RANGES = range(90, 103), range(106, 119)


def pointer(data, at):
    offset = struct.unpack_from('<I', data, at)[0] - GBA_BASE
    assert 0 <= offset < len(data), (hex(at), hex(offset))
    return offset


def description_entry(data, ability):
    table = pointer(data, DESCRIPTION_REFERENCES[0])
    assert pointer(data, DESCRIPTION_REFERENCES[1]) == table
    return table + ability * 4


def description(data, ability):
    at = pointer(data, description_entry(data, ability))
    end = data.index(0xFF, at, at + 128)
    return at, data[at:end].split(b'\xfe')


def ability_name(data, ability):
    at = pointer(data, NAME_REFERENCES[0]) + ability * 13
    return decode_text(data[at:at + 13])


def last_token(line):
    glyph = decode_text(line)[-1]
    raw = encode_text(glyph)[:-1]
    assert line.endswith(raw), (decode_text(line), raw.hex())
    return glyph, raw


def capture(rom, samples, *, verify_ability=False, species_by_ability=SAMPLES):
    result = {}
    fixture = (ROOT / STATE).read_bytes()
    assert sha256(fixture).hexdigest() == FIXTURE_SHA
    with TemporaryDirectory(prefix='ue56-ability-summary-') as scratch:
        directory = Path(scratch)
        isolated = directory / 'isolated.gba'
        isolated.write_bytes(rom)
        game = Session(isolated, directory)
        try:
            for ability in samples:
                species = species_by_ability[ability]
                game.restore(fixture)
                game.run(3)
                gift(game, species, 15)
                if verify_ability:
                    api = party_cpu(rom, game.read(PARTY, 100), species, 0)
                    actual = call(api, GET_PARTY_ABILITY, PARTY)
                    assert ability == actual, (species, ability, actual)
                open_summary(game)
                assert game.last[1:3] == (240, 160)
                result[ability] = rgb_frame(*game.last)
        finally:
            game.close()
    return result


def with_sample_strings(data, samples, transform):
    copy = bytearray(data)
    for ability in samples:
        at, lines = description(data, ability)
        replacement = b'\xfe'.join(transform(lines)) + b'\xff'
        assert len(replacement) <= len(b'\xfe'.join(lines)) + 1
        copy[at:at + len(replacement)] = replacement
    return bytes(copy)


def pixel(screen, x, y):
    at = (240 * y + x) * 3
    return screen[at:at + 3]


def difference(before, after, row):
    return {(x, y) for y in ROW_RANGES[row] for x in X_RANGE
            if pixel(before, x, y) != pixel(after, x, y)}


def shape(points):
    left = min(x for x, _ in points)
    return {(x - left, y) for x, y in points}


def extent(points):
    xs, ys = zip(*points)
    return [min(xs), min(ys), max(xs), max(ys)]


def verify_terminal_glyphs(image, samples):
    tested = capture(image, samples, verify_ability=True, species_by_ability=samples)

    def rendered(transform):
        data = with_sample_strings(image, samples, transform)
        return capture(data, samples, species_by_ability=samples)

    blank = rendered(lambda lines: [b''] * len(lines))
    tails = rendered(lambda lines: [last_token(line)[1] for line in lines])
    proofs = {ability: [] for ability in samples}
    for row in range(2):
        def shorten(lines):
            return [line[:-len(last_token(line)[1])] if index == row else line
                    for index, line in enumerate(lines)]

        truncated = rendered(shorten)
        for ability in samples:
            line = description(image, ability)[1][row]
            actual = difference(tested[ability], truncated[ability], row)
            isolated = difference(tails[ability], blank[ability], row)
            assert actual and isolated and shape(actual) == shape(isolated), (ability, row)
            proofs[ability].append({'text': decode_text(line), 'terminal_glyph_bounds': extent(actual),
                                    'matched_pixels': len(actual)})
    return proofs
