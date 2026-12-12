"""Allow four-digit Pokédex totals on the native save and Trainer cards."""

from .rom import RomError
from .rom_profiles import VERIFIED_SHA256


RENDERER, WIDTH, RENDERER_END = 0x31F7C, 0x31FD6, 0x32006
BEFORE, AFTER = bytes.fromhex('0323'), bytes.fromhex('0423')
SAVE_RENDERER = (0x19A3A8, 0x19A3C8, 0x19A3D6)
TRAINER_RENDERER = (0xC378C, 0xC3808, 0xC3876)
CONTINUE_RENDERER = (RENDERER, WIDTH, RENDERER_END)


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256:
        raise RomError('Card Pokédex counts require the verified native renderers')
    for _, site, _ in (CONTINUE_RENDERER, SAVE_RENDERER, TRAINER_RENDERER):
        if rom.source[site:site + 2] != BEFORE:
            raise RomError('Card Pokédex count width differs in the source ROM')
        if not rom._writable(site, site + 2):
            rom.authorize(site, site + 2, 'Native card Pokédex count width')


def _matches(rom, renderer, width):
    start, site, end = renderer
    expected = rom.source[start:site] + width + rom.source[site + 2:end]
    return rom.read(start, len(expected)) == expected


def validate(project):
    rom = project.rom
    if rom.sha256 != VERIFIED_SHA256:
        return []
    cards = (SAVE_RENDERER, TRAINER_RENDERER)
    issues = []
    if rom.read(WIDTH, 2) != BEFORE and not _matches(rom, CONTINUE_RENDERER, AFTER):
        issues.append({'severity': 'error', 'message': 'Continue Pokédex count renderer differs'})
    if (any(rom.read(site, 2) != BEFORE for _, site, _ in cards)
            and not all(_matches(rom, renderer, AFTER) for renderer in cards)):
        issues.append({'severity': 'error', 'message': 'Save or Trainer card Pokédex count renderer differs'})
    return issues


def install(project):
    rom = project.rom
    authorize(rom)
    if not _matches(rom, CONTINUE_RENDERER, BEFORE):
        raise RomError('Continue Pokédex count requires the untouched native renderer')
    with rom.transaction('Display four-digit Pokédex totals on the Continue card'):
        rom.write(WIDTH, AFTER)
    return {'site': WIDTH, 'digits': 4, 'bytes_written': len(AFTER)}


def install_save_summary(project):
    rom = project.rom
    authorize(rom)
    if not all(_matches(rom, renderer, BEFORE) for renderer in (SAVE_RENDERER, TRAINER_RENDERER)):
        raise RomError('Save and Trainer card Pokédex counts require untouched native renderers')
    with rom.transaction('Display four-digit Pokédex totals on the Save and Trainer cards'):
        for _, site, _ in (SAVE_RENDERER, TRAINER_RENDERER):
            rom.write(site, AFTER)
    return {'save_site': SAVE_RENDERER[1], 'trainer_card_site': TRAINER_RENDERER[1],
            'digits': 4, 'bytes_written': 2 * len(AFTER)}
