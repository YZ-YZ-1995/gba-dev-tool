"""Exercise all native EXP stat calls with physical Terapagos party records."""

from gba_tool import native_tera_shift as shift

from test_native_revival_blessing import call, get, put

EXP_VALUE, PARTY_COPY = 0x0203C000, 0x0203C040
SET_DATA, GET_DATA = 0x0806ACAD, shift.forms.GET_DATA


def exp(cpu, record, level):
    put(cpu, EXP_VALUE, level ** 3 * 5 // 4)
    call(cpu, SET_DATA, record, 0x19, EXP_VALUE)


def get_stats(cpu, record):
    return [get(cpu, record + 84, '<B'), *[get(cpu, record + at, '<H') for at in range(86, 100, 2)]]
