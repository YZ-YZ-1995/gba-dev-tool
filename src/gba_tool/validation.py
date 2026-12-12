"""Share native ownership proofs during one read-only validation pass."""

from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
from functools import wraps


_PROOFS = ContextVar("rom_validation_proofs", default=None)
_MISSING = object()


def _permissions(rom):
    return (tuple(rom.allocations), tuple(rom.recycled_ranges),
            tuple(rom.regions), tuple(rom.free_ranges))


@contextmanager
def reuse_rom_proofs(rom):
    # The pass owns these exact snapshots. A write, an undo, or a change to
    # permissions must never reuse a proof obtained against the old state.
    token = _PROOFS.set((rom, rom.source, rom.data, _permissions(rom), {}))
    try:
        yield
    finally:
        _PROOFS.reset(token)


def rom_proof(function):
    """Cache successful reads only, preserving caller ownership of the result."""
    @wraps(function)
    def checked(rom, *args, **kwargs):
        current = _PROOFS.get()
        if current is None:
            return function(rom, *args, **kwargs)
        owner, source, snapshot, permissions, results = current
        if (rom is not owner or rom.source is not source or rom._snapshot is not snapshot
                or _permissions(rom) != permissions):
            return function(rom, *args, **kwargs)
        key = function, args, tuple(kwargs.items())
        try:
            result = results.get(key, _MISSING)
        except TypeError:  # Some installation paths pass mutable arguments.
            return function(rom, *args, **kwargs)
        if result is not _MISSING:
            return deepcopy(result)
        result = function(rom, *args, **kwargs)
        results[key] = deepcopy(result)
        return result

    return checked
