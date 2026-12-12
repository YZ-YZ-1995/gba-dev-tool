"""Shared selector for artwork tied to an active, same-species Mega slot."""

from .wind_abilities import _assemble, _call


def selector_code(species, fallback, rows, party, *, tag=None, alias=None, profile_stone=None):
    if profile_stone is not None:
        # The active-party lookup returns the matched Mega profile in r2.
        # Its second halfword is the held stone that selected the profile.
        row = [('h', 0x8851), ('ldr', 2, profile_stone), ('h', 0x4291),
               ('ldr', 0, rows), ('b', 1, 'palette'), ('h', 0x3020), ('label', 'palette')]
    elif tag is not None:
        # The saved tag reader returns the zero-based form ordinal. Every
        # normal/shiny picture pair occupies 32 bytes in the visual table.
        row = [*_call(tag), ('h', 0x0140), ('ldr', 1, rows), ('h', 0x1840)]
    else:
        row = [('ldr', 0, rows)]
    check = [('ldr', 3, species), ('h', 0x4299)]
    enter = [('h', 0xB530, 0x0004, 0x2500)]
    restore = [('h', 0x0020, 0xBC30, 0xBC08, 0x469E), ('ldr', 1, species)]
    selected = 0xBD30
    if alias is not None:
        check.extend([('b', 0, 'match'), ('ldr', 3, alias), ('h', 0x4299)])
        # Preserve the requested species so failed Mega lookups restore the
        # matching ordinary art for either family member.
        enter = [('label', 'match'), ('h', 0xB570, 0x0004, 0x000E, 0x2500)]
        restore = [('h', 0x0020, 0x0031, 0xBC70, 0xBC08, 0x469E)]
        selected = 0xBD70
    # Match the exact active party record. Holding a stone outside battle or
    # rendering a summary copy cannot select the temporary Mega graphics.
    return _assemble([
        *check, ('b', 1, 'fallback'), *enter,
        ('label', 'next'), ('h', 0x0028), *_call(party), ('h', 0x42A0), ('b', 0, 'active'),
        ('h', 0x3501, 0x2D04), ('b', 3, 'next'),
        *restore,
        ('label', 'fallback'), ('ldr', 3, fallback | 1), ('h', 0x4718),
        ('label', 'active'), *row,
        ('h', 0x6821, 0x6862, 0x4051, 0x0C0A, 0x4051, 0x0409, 0x0C09, 0x2907),
        ('b', 8, 'selected'), ('h', 0x3010), ('label', 'selected'), ('h', selected),
        ('label', 'call'), ('h', 0x4718),
    ])
