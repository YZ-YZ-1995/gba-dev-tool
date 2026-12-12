"""Show the saved Roaming Gimmighoul form in battle and summary."""

from . import native_saved_form_art as shared


SPECIES = 1293
PATH = 'graphics/pokemon/gimmighoul/roaming'
FILES = ('front.png', 'back.png', 'normal.pal', 'shiny.pal')
SOURCE = (
    '95bfc3d8aa337dd21db739848267eaf4dc7005fceb4ed42be4005938ed4925da',
    '9370a1c064430aeb9b9f1bf2c3faa5fc8392f3f41d8d563b7dd3d1ccf150c63e',
    'f4069e0f95e9e50238cd6b91dffb3c21347130b529872824c1ff52c0bd941c7e',
    '485468ccf00566f4f6cad0d314f686bb28d297c707639c5fdd6b984dce7f6659',
)
RAW = (
    'ec289ba10185484761fc694aade14d80d4913f2f62ad1535ccf52fba3c40f9a2',
    '5fd34f6a1bba0dc3601dc559de098431ff69c61aaec501e29436987937ae52b8',
    'c6d06f3fd1e0be424aa0bcb2d6c166fc56a06313ee83357de3781d0aadcc0142',
    'fd91a8afd73ed9da0c4eaa6ccda6d293dd4a385a37ab06b4c67d5aecefde4184',
)
RENDERED = (
    '780230a3395e314298fa30a567365b22c37fa030762260da104919ce8d07f1cf',
    '78b8a4240bc5cc3ee72a4dda5bc99a5c0bc3dc281eddd4eff1b88d184c196485',
    *RAW[2:],
)


def assets():
    front, back, normal, shiny = shared.assets(tuple(f'{PATH}/{name}' for name in FILES), SOURCE, RAW)
    # The native species keeps Chest's Y offsets (4, 15). Preserve Roaming's
    # origin (17, 12) by translating within the existing transparent canvas.
    return shared.move_picture(front, 13), shared.move_picture(back, -3), normal, shiny


def _tag(rom):
    from . import native_gimmighoul_roaming as roaming

    return roaming.routes(rom).get('tag')


def owner(rom, selector):
    return shared.owner(rom, selector, species=SPECIES, tag_reader=_tag, expected=RENDERED)


def install(project):
    return shared.install(project, species=SPECIES, key='roaming_gimmighoul_rows', tag=_tag(project.rom),
                          profile=assets(), description='Show Roaming Gimmighoul in battle and summary')
