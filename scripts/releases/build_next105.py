"""Build and deliver the three ROMs with independent battle mechanics per teammate."""

from argparse import ArgumentParser

from build_next104 import PROOF as PREVIOUS_PROOF
from edition_release import deliver_release, release_fingerprints, stage_release


PROOF = 'crystal-coexistence-verification.json'


def _archive_fingerprints():
    return release_fingerprints(104, PREVIOUS_PROOF)


def stage():
    from gba_tool.native_terastal_selection import allow_crystal_after_stock
    from test_crystal_followup_mgba import verify_independent

    stage_release(105, PROOF, _archive_fingerprints(), allow_crystal_after_stock, verify_independent,
                  'crystal_after_stock')


def deliver():
    deliver_release(105, PROOF, _archive_fingerprints())


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    actions = {'stage': stage, 'deliver': deliver}
    parser.add_argument('action', choices=tuple(actions))
    actions[parser.parse_args().action]()
