"""Build a fixed sprite/geometry ownership catalog from the pinned source files."""
import hashlib
import json
import re
from pathlib import Path

from gba_tool import gen9, gen9_assets


def build():
    root, records, hashes = gen9_assets._sources(gen9_assets.SOURCE_ROOT, gen9_assets.MANIFEST_PATH)
    names = {r['source_symbol']: r['name'] for r in gen9.load_pack()['species']}
    files, rows = {}, {}
    for symbol, row in records.items():
        path = row['species_source']
        if path not in files:
            data = gen9_assets._read_source(root, path, hashes[path], hashes)
            files[path] = re.sub(r'/\*.*?\*/|//[^\n]*', '', data.decode('utf8'), flags=re.S)
        match = re.search(r'\[' + symbol + r'\]\s*=\s*\{(.*?)^    \},', files[path], re.S | re.M)
        if match is None and symbol == 'SPECIES_OGERPON_TEAL':
            macro = re.search(r'#define OGERPON_SPECIES_INFO\(([^)]+)\)(.*?)(?=\n\s*\[SPECIES_)', files[path], re.S)
            call = re.search(r'\[' + symbol + r'\]\s*=\s*OGERPON_SPECIES_INFO\(([^)]+)\)', files[path])
            body = macro.group(2).replace('\\\n', '\n')
            for parameter, value in zip(macro.group(1).split(','), call.group(1).split(',')):
                body = re.sub(r'\b' + parameter.strip() + r'\b', value.strip(), body)
        elif match is not None:
            body = match.group(1)
        else:
            raise RuntimeError('No pinned definition: ' + symbol)
        values = {}
        for field, key in (('frontPicSize', 'front_coords'), ('backPicSize', 'back_coords'),
                           ('frontPicYOffset', 'front_y_offset'), ('backPicYOffset', 'back_y_offset')):
            actual = re.findall(r'\.' + field + r'\s*=\s*(MON_COORDS_SIZE\(\d+,\s*\d+\)|[^,\n]+)', body)
            if actual != [row[key]]:
                raise RuntimeError('Pinned definition or audit metadata differs: ' + symbol + '/' + field)
            values[key] = actual[0]
        if values['front_coords'] != 'MON_COORDS_SIZE(64, 64)' or values['back_coords'] != 'MON_COORDS_SIZE(64, 64)':
            raise RuntimeError('Unsupported native canvas')
        elevation = re.findall(r'\.enemyMonElevation\s*=\s*(\d+)', body)
        loaded = gen9_assets._load(symbol, root, records, hashes)
        ident = 1200 + row['national_dex'] - 906
        rows[str(ident)] = {
            'name': names[symbol], 'source_symbol': symbol, 'species_source': path,
            'values': {'front_coords': bytes((0x88, int(values['front_y_offset']), 0, 0)).hex(),
                       'back_coords': bytes((0x88, int(values['back_y_offset']), 0, 0)).hex(),
                       'elevation': bytes((int(elevation[0]) if elevation else 0,)).hex()},
            'assets': {kind: hashlib.sha256(loaded['assets'][kind]).hexdigest()
                       for kind in ('front_sprite', 'back_sprite', 'normal_palette', 'shiny_palette')},
            'front_animation': re.findall(r'\.frontAnimId\s*=\s*(\w+)', body),
        }
    return {'format': 'ue56-battle-geometry-1', 'commit': gen9_assets.COMMIT,
            'source_files': {path: hashes[path] for path in files}, 'species': rows}


if __name__ == '__main__':
    data = (json.dumps(build(), ensure_ascii=False, indent=2) + '\n').encode('utf8')
    Path('src/gba_tool/data/battle_geometry.json').write_bytes(data)
    print(len(data), hashlib.sha256(data).hexdigest())
