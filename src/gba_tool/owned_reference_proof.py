"""Typed, read-only evidence for selected incoming address-shaped words.

This is an optional relocation-audit helper, not permission to move an owner.
Every returned site is checked against the live complete owning mechanism. Real
pointer fields and literal pools are deliberately kept out of scalar/code masks.
"""
import hashlib
import struct

from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256


def _checked(issues):
    if issues:
        raise RomError('Owned reference proof: ' + issues[0]['message'])


def _code_prefix(payload):
    # These three reviewed builders put their first literal load at offset 2
    # and append its literal first. No disassembly/prologue inference is used.
    instruction = struct.unpack_from('<H', payload, 2)[0]
    if instruction & 0xF800 != 0x4800:
        raise RomError('Owned reference proof first literal load differs')
    end = 4 + (instruction & 255) * 4
    if end < 4 or end + 4 > len(payload):
        raise RomError('Owned reference proof literal boundary differs')
    return end


def prove(project, sites):
    """Return exact typed sites and reviewed true pointers; leave others absent.

    ``sites`` comes from the caller's complete mirror scan. Values and hashes
    always come from the current ROM, so callers must rescan after any mutation.
    An enabled but damaged owner raises instead of silently losing its proof.
    """
    rom = project.rom
    if rom.sha256 != VERIFIED_SHA256:
        raise RomError('Owned reference proof requires the verified UE55 source')
    sites = sorted(set(sites))
    if any(type(at) is not int or at < 0 or at + 4 > len(rom.data) for at in sites):
        raise RomError('Owned reference proof site lies outside ROM')
    result = {'typed': {}, 'native': {}}

    def record(site, kind, owner, start, end, **extra):
        return {'site': site, 'value': struct.unpack('<I', rom.read(site, 4))[0],
                'kind': kind, 'owner': owner, 'start': start, 'end': end,
                'sha256': hashlib.sha256(rom.read(start, end - start)).hexdigest(), **extra}

    def scalar(start, end, kind, owner):
        for at in sites:
            if start <= at and at + 4 <= end:
                result['typed'][at] = record(at, kind, owner, start, end)

    from . import native_dex_packed as packed, native_dex_entries as dex
    if any(packed.ROW_START <= at < packed.ROW_END for at in sites):
        if packed.recognize(rom):
            _checked(packed.validate(project))
            count = 906
            if dex.recognize(rom):
                _checked(dex.validate(project))
                count = dex.LAST + 1
            for ident in range(count):
                start = packed.ROW_START + ident * 28
                # 16:20 is the genuine description pointer, never scalar.
                scalar(start, start + 16, 'packed_dex_category_dimensions', f'dex.{ident}')
                scalar(start + 20, start + 28, 'packed_dex_display_scalars', f'dex.{ident}')
        elif packed.VENEER in rom.allocations:
            raise RomError('Owned reference proof packed dex is partially installed')

    from . import native_electro_shot as shot, orichalcum_pulse as pulse, hadron_engine as hadron
    if rom.read(shot.DISPATCH, 4) != shot.BEFORE:
        _checked(shot.validate(project))
        start = rom.pointer(shot.DISPATCH) - 1
        scalar(start, start + _code_prefix(shot.entry()), 'owned_thumb_instructions', 'electro_shot')
    if tuple(rom.read(at, 4) for at in pulse.HOOKS) != pulse.BEFORE:
        _checked(pulse.validate(project))
        for index, hook in enumerate(pulse.HOOKS):
            old = pulse._bl_target(GBA_BASE + hook, rom.read(hook, 4)) - GBA_BASE
            expected = pulse._program(GBA_BASE + old, bool(index))
            # Hadron replaces only the first BL; that cell is still code.
            scalar(old, old + _code_prefix(expected), 'owned_thumb_instructions', 'orichalcum_pulse')
            if rom.read(old, 4) != expected[:4]:
                hadron.validate_extension(project, old, bool(index))
                start = pulse._bl_target(GBA_BASE + old, rom.read(old, 4)) - GBA_BASE
                payload = hadron.code(GBA_BASE + start, GBA_BASE + old, bool(index))
                scalar(start, start + _code_prefix(payload), 'owned_thumb_instructions', 'hadron_engine')

    ability = project.ability_addition
    if ability is not None and ability.active:
        _checked(ability.validate())
        layout = ability.layout
        scalar(layout['names'], layout['names'] + layout['count'] * 13,
               'owned_terminated_ability_names', 'abilities.names')

    item = project.item_addition
    if item is not None and item.active:
        from .item_addition import item_layout, ITEM_STRIDE
        _checked(item.validate())
        start, added = item_layout(rom)
        for ident in range(800 + added):
            at = start + ident * ITEM_STRIDE
            scalar(at, at + 20, 'item_name_id_price_hold_scalars', f'items.{ident}')
            scalar(at + 24, at + 28, 'item_bag_scalars', f'items.{ident}')
            scalar(at + 32, at + 36, 'item_battle_usage_scalar', f'items.{ident}')
            # Secondary id/padding followed by the next fixed-width name.
            end = at + (58 if ident + 1 < 800 + added else 44)
            scalar(at + 40, end, 'item_secondary_id_padding_and_name', f'items.{ident}')

    species = project.species_addition
    if species is not None and species.active:
        start = species.layout['level_up']
        end = start + project.adapter.species_count * 4
        candidates = [at for at in sites if start <= at and at + 4 <= end and (at - start) % 4]
        if candidates:
            _checked(species.validate())
            for at in candidates:
                # The native format indexes 4-byte cells. This window crosses
                # cells; neither actual pointer cell is masked or reclassified.
                result['typed'][at] = record(at, 'level_pointer_cross_cell_bytes', 'species.level_up', start, end)

    from . import teaching_extra, teaching_legacy as legacy
    if (legacy.ADDRESS, legacy.ADDRESS + legacy.SIZE) in rom.allocations:
        _checked(teaching_extra.validate(project))
        bundle = rom.pointer(0x6E0B8) - 257
        offset = teaching_extra.READER.index(struct.pack('<I', 0x09F10400))
        bits = rom.pointer(bundle + 104 + offset)
        _checked(legacy.validate(project, bundle, bits))
        # These two literal cells are real stats+27 pointers. Keep them as
        # relocation fixups, never let the code/scalar path consume them.
        target = project.adapter.species_offset('species') + 27
        for at in (legacy.ADDRESS + 0x74, legacy.ADDRESS + 0xD8):
            if at in sites:
                if rom.pointer(at) != target:
                    raise RomError('Owned reference proof teaching stats literal differs')
                result['native'][at] = record(at, 'teaching_species_index_pointer', 'teaching_legacy',
                                             legacy.ADDRESS, legacy.ADDRESS + legacy.SIZE,
                                             target=target, table='species', delta=27)
                result['typed'].pop(at, None)
    return result
