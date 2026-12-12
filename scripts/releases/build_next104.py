"""Build and deliver the three ROMs with crystal follow-up mechanics enabled."""

from argparse import ArgumentParser
import json

from edition_release import (
    EDITIONS, ROM_NAME, deliver_release, edition_filename as _filename,
    release_directory as _directory, stage_release, verified_stage as _verified_stage,
)


PROOF = 'crystal-followup-verification.json'


def _archive_fingerprints():
    hashes = json.loads((_directory(103) / 'next103-variants.json').read_bytes())['roms']
    return {edition: hashes[name] for edition, (name, _) in EDITIONS.items()}


def stage():
    from gba_tool.native_terastal_selection import allow_stock_after_crystal
    from test_crystal_followup_mgba import verify

    stage_release(104, PROOF, _archive_fingerprints(), allow_stock_after_crystal, verify, 'crystal_followup')


def deliver():
    deliver_release(104, PROOF, _archive_fingerprints())


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    actions = {'stage': stage, 'deliver': deliver}
    parser.add_argument('action', choices=tuple(actions))
    actions[parser.parse_args().action]()
