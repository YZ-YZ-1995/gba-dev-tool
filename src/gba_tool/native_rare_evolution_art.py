"""Show Maushold Four and Dudunsparce Three through their saved evolution tags."""

from . import native_saved_form_art as shared


MAUSHOLD, DUDUNSPARCE = 1219, 1276
SOURCES = {
    MAUSHOLD: ('maushold', 'four', (
        '07f87ea75762054c30e02dd079c53ba2824c357479838b00e48bb0c6cc187cbc',
        '3cbd065293eb64d15963085d4b9cc68bde087e6625197fd8f6666a8de707fb76',
        '001dae0e20f44c9ddf40cef2fcff4338edffb9917df35e4a804d8b0d831b7c9d',
        '55cc0d2dbaf7721a7173dccd0822a077605d8ea913b454be9cf76c6b21985896',
    ), (
        'c5c60dec3cddedf7be14186db21b7aefc130f2e9583debc90fe2203f077ab3c8',
        '36a12f68b5499da4d1d712a2f6c84eb1718a9e3d3101b0685809e9e1085d4777',
        '4aee12e9f07d588fd4608b211365e670dbfa69125d614ebaaf5963fb2076e9ee',
        '8374738c1e5a92c560d013f776b743f579031d4363b2d74d030c9bebe24194f8',
    )),
    DUDUNSPARCE: ('dudunsparce', 'three_segment', (
        '8e3268d0330834a79aff4a11ca23e7c8cb42022aefe3722b01aba14567e5ab93',
        '7d8243bb463afbedbfaf19471c38bdcccc705e86820117cd40c14d1693289745',
        '298e8c65084334ec8e10ca45ff5ee47217f7598f15d2677234c3c713db78e500',
        '1c0739654cf3c352a08d3b326e9a6889c2d0ccdd39169c9789a3933afe94fa90',
    ), (
        '9f20c8ad40dff20e7563eb9ccfe54b9b9f9f1624cf546ceaa54f5107801f6803',
        '228470308458e8077cdfcc3fc726f4d62742efb060e073ada4a270497f240e10',
        '2d72f42ecb8f1ba0d2459fbbb1e8aaf1acc08e1ed6dd41494b30074426bcafa2',
        'dd7b867ca4a4524cac2d7f0660f632e94c0c4c76bd79baae22b968cb1c14ce25',
    )),
}
FILES = ('front.png', 'back.png', 'normal.pal', 'shiny.pal')


def assets(species):
    name, variant, fingerprints, expected = SOURCES[species]
    base = f'graphics/pokemon/{name}'
    paths = (f'{base}/{variant}/{FILES[0]}', f'{base}/{variant}/{FILES[1]}',
             f'{base}/{FILES[2]}', f'{base}/{FILES[3]}')
    return shared.assets(paths, fingerprints, expected)


def _tag(rom):
    from . import native_rare_evolution_forms as forms

    return forms.routes(rom).get('tag')


def owner(rom, selector, *, species):
    return shared.owner(rom, selector, species=species, tag_reader=_tag, expected=SOURCES[species][-1])


def install(project, species):
    key = 'maushold_rows' if species == MAUSHOLD else 'dudunsparce_rows'
    return shared.install(project, species=species, key=key, tag=_tag(project.rom), profile=assets(species),
                          description=f'Show saved alternate evolution {species} in battle and summary')
