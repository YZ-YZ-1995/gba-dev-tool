"""Find unaligned little-endian address words without rescanning a ROM."""

from array import array
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
from heapq import merge
import re

from .rom import GBA_BASE, MAX_ROM_SIZE


_BANK_BYTES = re.compile(rb"[\x08-\x0d]")
_WORD_INDEX = ContextVar("rom_word_index", default=None)


def _index(data):
    suffixes = [array("I") for _ in range(0x600)]
    for match in _BANK_BYTES.finditer(data, 3):
        end = match.start()
        suffixes[(data[end] - 8) * 256 + data[end - 1]].append(end - 3)
    return suffixes


@contextmanager
def reuse_word_scans():
    """Share scans of immutable source and working snapshots for one operation."""
    token = _WORD_INDEX.set(lru_cache(maxsize=2)(_index))
    try:
        yield
    finally:
        _WORD_INDEX.reset(token)


def uses_word_index(data):
    return _WORD_INDEX.get() is not None and type(data) is bytes and len(data) >= 0x400000


def suffix_sites(data, suffix):
    """Yield word starts whose upper halfword matches, including overlaps."""
    if 0x800 <= suffix < 0xE00 and uses_word_index(data):
        yield from _WORD_INDEX.get()(data)[suffix - 0x800]
        return
    needle = suffix.to_bytes(2, "little")
    end = 1
    while (end := data.find(needle, end + 1)) >= 0:
        yield end - 2


def word_sites(data, value):
    """Yield every byte position of the exact four-byte word."""
    suffix = value >> 16
    needle = value.to_bytes(4, "little")
    if 0x800 <= suffix < 0xE00 and uses_word_index(data):
        for site in suffix_sites(data, suffix):
            if data.startswith(needle, site):
                yield site
        return
    site = -1
    while (site := data.find(needle, site + 1)) >= 0:
        yield site


def rom_range_words(data, start, end):
    """Yield (site, word) for any pointer to the range in any ROM mirror."""
    if not 0 <= start < end <= MAX_ROM_SIZE:
        raise ValueError("ROM pointer target range is out of bounds")
    for bank in (GBA_BASE, GBA_BASE + MAX_ROM_SIZE, GBA_BASE + 2 * MAX_ROM_SIZE):
        first, stop = bank + start, bank + end
        prefixes = range(first >> 16, ((stop - 1) >> 16) + 1)
        for site in merge(*(suffix_sites(data, prefix) for prefix in prefixes)):
            value = int.from_bytes(data[site:site + 4], "little")
            if first <= value < stop:
                yield site, value
