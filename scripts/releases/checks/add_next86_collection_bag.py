"""Add current next86 item rows to a loaded native Flash copy."""

from probe_item_compaction_save import PC, POCKETS, SLOT

PC_SLOTS = 50

RANGES = (*POCKETS, (PC, PC_SLOTS))
PC_POCKET = len(POCKETS)


def snapshot(machine):
    """Read all five encrypted Bag pockets and the unencrypted PC item slots."""
    return [machine.read(address, capacity * SLOT.size) for address, capacity in RANGES]
