"""Build the next102 Key Item editor from an explicitly verified standard ROM."""

from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path

from build_next101_modifier import ROOT, candidate
from gba_tool.project import atomic_write


RELEASE = ROOT / 'artifacts/ue56-next102-development'
BASE_ROM = RELEASE / '究极绿宝石V5.5.1.gba'
OUTPUT = RELEASE / '究极绿宝石V5.5.1（next102）-含修改器.gba'


def build(base_sha, output=OUTPUT):
    image = candidate(BASE_ROM, base_sha)
    atomic_write(output, image)
    return sha256(image).hexdigest()


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('base_sha', help='Verified SHA-256 of the next102 standard ROM')
    parser.add_argument('output', nargs='?', type=Path, default=OUTPUT)
    args = parser.parse_args()
    digest = build(args.base_sha, args.output)
    print(f'{args.output.resolve()}  {digest}')
