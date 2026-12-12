"""Build and deliver the battle-rule corrections for all three editions."""

from argparse import ArgumentParser
from hashlib import sha256
import json

from build_next105 import PROOF as PREVIOUS_PROOF
from edition_release import ROM_NAME, deliver_release, release_directory, release_fingerprints, stage_release
from release_tools import load_fixture, write_json
from gba_tool.native_trainer_integrity import refresh
from gba_tool.official_rules import PREFIX, transaction_fingerprint


PROOF = 'official-rules-verification.json'
LAYOUT = 'official-text-layout-verification.json'
VERSION = 106


def fingerprints():
    return release_fingerprints(VERSION - 1, PREVIOUS_PROOF)


def install(project):
    from gba_tool import official_ability_fixes, official_move_fixes, official_text_fixes

    result = {name: module.install(project) for name, module in (
        ('abilities', official_ability_fixes), ('moves', official_move_fixes), ('descriptions', official_text_fixes),
    )}
    result['trainer_integrity'] = refresh(project)
    return result


def review():
    project = load_fixture(release_directory(VERSION - 1) / ROM_NAME, fingerprints()['standard'])
    install(project)
    print(json.dumps({entry.label: transaction_fingerprint(entry) for entry in project.rom.history
                      if entry.label.startswith(PREFIX)}, indent=2))
    print('Standard SHA-256', sha256(project.rom.data).hexdigest())


def verify(path, digest):
    from test_crystal_followup_mgba import verify_independent
    from test_official_rules import verify as verify_rules

    corrected = verify_rules(path.read_bytes())
    report = verify_independent(path, digest)
    report['official_rule_checks'] = corrected
    return report


def stage():
    stage_release(VERSION, PROOF, fingerprints(), install, verify, 'official_rule_corrections')
    root = release_directory(VERSION)
    if not (root / LAYOUT).exists():
        from test_official_text_mgba import verify as verify_layout

        receipt = json.loads((root / PROOF).read_bytes())
        report = verify_layout(root / ROM_NAME, receipt['editions']['standard']['rom_sha256'])
        write_json(root / LAYOUT, report)
    checked_layout()


def checked_layout():
    root = release_directory(VERSION)
    layout = json.loads((root / LAYOUT).read_bytes())
    proof = json.loads((root / PROOF).read_bytes())
    if layout['status'] != 'pass' or layout['rom_sha256'] != proof['editions']['standard']['rom_sha256']:
        raise ValueError('Game text layout did not pass verification for the staged standard ROM')


def deliver():
    checked_layout()
    deliver_release(VERSION, PROOF, fingerprints())


if __name__ == '__main__':
    actions = {'review': review, 'stage': stage, 'deliver': deliver}
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=tuple(actions))
    actions[parser.parse_args().action]()
