"""Add SV signature moves to the existing pre-evolution level lists."""
import json

from . import gen9_learnsets
from .rom import RomError
from .rom_profiles import VERIFIED_SHA256


ROWS = ((57, '火暴猴', 'PRIMEAPE', 976, '愤怒之拳', 'MOVE_RAGE_FIST', 35),
        (206, '土龙弟弟', 'DUNSPARCE', 974, '强力钻', 'MOVE_HYPER_DRILL', 32))


def _evidence():
    source = json.loads(gen9_learnsets._checked(gen9_learnsets.LEARNSETS_PATH,
                                                gen9_learnsets.LEARNSETS_SHA256))
    path = 'tools/learnset_helpers/porymoves_files/sv.json'
    sv = json.loads(gen9_learnsets._checked(gen9_learnsets.ROOT / 'references/ue56-upstream' / path,
                                            source['source_sha256'][path]))
    for _, _, species, _, _, move, level in ROWS:
        matching = [row for row in sv[species]['LevelMoves'] if row['Move'] == move]
        if matching != [{'Level': level, 'Move': move}]:
            raise RomError('Pinned SV level move differs: ' + species)


def install(project):
    _evidence()
    rom, adapter = project.rom, project.adapter
    if rom.sha256 != VERIFIED_SHA256:
        raise RomError('Legacy level moves require the verified source ROM')
    updates = []
    for ident, name, _, move, move_name, _, level in ROWS:
        if (adapter.get_record('species', ident)['name'].strip() != name
                or adapter.get_record('moves', move)['name'].strip() != move_name):
            raise RomError('Legacy species or move identity differs: ' + name)
        current = adapter.get_record('level_up', ident)['moves']
        if current != adapter._baseline_record('level_up', ident)['moves']:
            raise RomError('Legacy level list already changed: ' + name)
        if any(row['move'] == move for row in current):
            raise RomError('Legacy level list already contains the move: ' + name)
        updated = current.copy()
        at = next((i for i, row in enumerate(updated) if row['level'] > level), len(updated))
        updated.insert(at, {'move': move, 'level': level})
        updates.append((ident, updated))
    with rom.transaction('Add SV signature moves to legacy species'):
        for ident, updated in updates:
            adapter.update_record('level_up', ident, {'moves': updated})
            if adapter.get_record('level_up', ident)['moves'] != updated:
                raise RomError('Legacy level list readback differs')
        errors = [issue for issue in project.validate() if issue['severity'] == 'error']
        if errors:
            raise RomError('Project validation failed: ' + errors[0]['message'])
    return [{'species': ident, 'move': move, 'level': level}
            for ident, _, _, move, _, _, level in ROWS]
