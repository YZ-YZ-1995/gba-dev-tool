"""Check the in-game modifier's bag, PC and selection screens on a verified ROM."""

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path

from build_next101_modifier import OUTPUT


def verify(image, screenshots=None, *, archive=None, archive_sha=None):
    from test_next101_modifier_bag_mgba import verify_bag
    from test_next101_modifier_item_preview_mgba import verify as verify_preview
    from test_next101_modifier_pc_mgba import verify_pc_access
    from test_next101_modifier_portrait_mgba import verify as verify_portrait

    if (archive is None) != (archive_sha is None):
        raise ValueError('Supply the archived save and its SHA-256 together')
    archive_args = {} if archive is None else {'archive': archive, 'archive_sha': archive_sha}
    digest = sha256(image.read_bytes()).hexdigest()
    cases = {
        'bag': verify_bag(image, digest, screenshots),
        'pc': verify_pc_access(image, digest, **archive_args),
        'item_preview': verify_preview(image, digest, screenshots=screenshots),
        'portrait': verify_portrait(image, digest, screenshots=screenshots),
    }
    assert all(case['status'] == 'pass' and case['rom_sha256'] == digest for case in cases.values())
    return {'status': 'pass', 'rom_sha256': digest, 'checks': cases}


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('rom', nargs='?', type=Path, default=OUTPUT)
    parser.add_argument('--screenshots', type=Path)
    parser.add_argument('--archive', type=Path)
    parser.add_argument('--archive-sha')
    args = parser.parse_args()
    if (args.archive is None) != (args.archive_sha is None):
        parser.error('--archive and --archive-sha must be supplied together')
    print(json.dumps(verify(args.rom, args.screenshots, archive=args.archive,
                            archive_sha=args.archive_sha), ensure_ascii=True))
