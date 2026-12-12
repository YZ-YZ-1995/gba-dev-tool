"""Verify legacy and tagged rare evolution pictures through native menus and battle."""

import struct

from gba_tool import native_rare_evolution_forms as forms

from test_next37_ability_update_mgba import write


def identify(game, pointer, species, tag, shiny):
    mon = bytearray(game.read(pointer, 100))
    assert struct.unpack_from('<H', mon, 32)[0] == species
    pid = 0x863B5121
    struct.pack_into('<II', mon, 0, pid, pid if shiny else pid ^ 0x100)
    struct.pack_into('<H', mon, forms.STORAGE, tag)
    struct.pack_into('<H', mon, 28, sum(struct.unpack_from('<24H', mon, 32)) & 0xFFFF)
    write(game, pointer, bytes(mon))
