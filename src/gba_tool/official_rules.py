"""Validate the released rule corrections alongside their prior native owners."""

from contextlib import contextmanager
from hashlib import sha256
from struct import pack

from .rom import RomError
from .validation import reuse_rom_proofs
from .public_descriptions import LABEL as CATALOG_LABEL
from . import champions_md_battle_bond, champions_md_commander, champions_md_toxic_boost


PREFIX = 'Official rules: '
REVIEWED = {
    'Official rules: correct berry consumption and clarify abilities':
        '7ffb3b8bb4e715a0b47f40c281cc3c2e0176c2e9eac7899e86f29c8242793eb4',
    'Official rules: move damage and recovery':
        'e3d1e702b0b57e6fc7a4c91b10a7f6699b0bcdd122a1dac2120a4ba5337a33b5',
    'Official rules: clarify item and move descriptions':
        '57cb4f7899aefeab070eab04d1d03c75d70dc32d3d7236106d6e56cf2a9f533c',
    CATALOG_LABEL:
        '430de414cb43cfee416b5f83b5908c635f53990ef5046b4283e496dfbde14dfc',
    champions_md_toxic_boost.LABEL:
        'aabbdf9411641c96797809eecbf6b737476c5fe211282b8eb1271bfd72440632',
    champions_md_commander.LABEL:
        '9da63bc47694d980ad78cc29b86aae93b623e4347b4c946b289fa4f3c60d38ec',
    champions_md_battle_bond.LABEL:
        'f1c9eabf34fa938cfb7c5db54c74ffe992587d2a8e6c4f0aa84aaed9a349562d',
}


def authorize_replay(rom, label):
    if label not in REVIEWED:
        raise RomError(f'Unrecognized battle-rule correction: {label}')
    if label == 'Official rules: correct berry consumption and clarify abilities':
        from .official_ability_fixes import authorize
        authorize(rom)
    elif label == 'Official rules: move damage and recovery':
        from .official_move_fixes import authorize
        authorize(rom)
    elif label == champions_md_toxic_boost.LABEL:
        champions_md_toxic_boost.authorize(rom)
    elif label == champions_md_commander.LABEL:
        champions_md_commander.authorize(rom)
    elif label == champions_md_battle_bond.LABEL:
        champions_md_battle_bond.authorize(rom)


def transaction_fingerprint(transaction):
    """Fingerprint the writes and additional allocations, independently of unrelated edits."""
    before, after = set(transaction.allocations_before), set(transaction.allocations_after)
    if not before <= after or transaction.recycled_before != transaction.recycled_after:
        raise RomError('Rule corrections may only add allocations')
    digest = sha256()
    for start, end in sorted(after - before):
        digest.update(pack('<II', start, end))
    digest.update(b'\0')
    for change in transaction.changes:
        digest.update(pack('<II', change.offset, len(change.before)))
        digest.update(change.before)
        digest.update(change.after)
    return digest.hexdigest()


@contextmanager
def legacy_view(rom):
    """Present only the reviewed predecessors while the legacy validators run."""
    corrections = [entry for entry in rom.history if entry.label.startswith(PREFIX)]
    if not corrections:
        yield []
        return

    seen = set()
    predecessor = bytearray(rom.data)
    allocations = set(rom.allocations)
    for entry in reversed(corrections):
        label = entry.label
        if label in seen or REVIEWED.get(label) != transaction_fingerprint(entry):
            raise RomError(f'Unrecognized battle-rule correction: {label}')
        seen.add(label)
        added = set(entry.allocations_after) - set(entry.allocations_before)
        if not added <= allocations:
            raise RomError(f'Battle-rule allocation is missing: {label}')
        allocations -= added
        for change in reversed(entry.changes):
            start = change.offset
            end = start + len(change.after)
            if predecessor[start:end] != change.after:
                raise RomError(f'Battle-rule correction was changed at {start:#x}: {label}')
            predecessor[start:end] = change.before

    actual_data, actual_snapshot, actual_allocations = rom._data, rom._snapshot, rom.allocations
    catalog_active = CATALOG_LABEL in seen
    issues = []
    if catalog_active:
        from . import native_trainer_integrity as integrity
        issues = integrity.validate(rom)
    try:
        rom._data, rom._snapshot, rom.allocations = predecessor, None, sorted(allocations)
        if catalog_active:
            # These item description pointers are covered by the native trainer check.
            offset = integrity.EXPECTED
            predecessor[offset:offset + 4] = pack('<I', integrity.checksum(rom))
            rom._snapshot = None
        with reuse_rom_proofs(rom):
            yield issues
    finally:
        rom._data, rom._snapshot, rom.allocations = actual_data, actual_snapshot, actual_allocations
