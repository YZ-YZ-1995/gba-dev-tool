"""Complete streams for93 explicitly executed fixed native UI table rows."""
from pathlib import Path
import hashlib,json,struct
from gba_tool.resources import _decode_lz77
from gba_tool.rom_profiles import VERIFIED_SHA256

REPORT=Path(__file__).with_name('legacy-icon-ui-lz-proof6.json')
REPORT_SHA='904b287a18ded49a01694da4e058dac8edf8c402bdcbbb2c93e011f354c544b1'


def source_intervals(source,current=None):
    if hashlib.sha256(source).hexdigest()!=VERIFIED_SHA256:
        raise ValueError('UI table proof requires exact source')
    raw=REPORT.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=REPORT_SHA:
        raise ValueError('UI native execution evidence differs')
    proof=json.loads(raw)
    if (proof['source_sha256']!=VERIFIED_SHA256 or proof['entry']!=0xB5F0C
            or proof['literal']!=0xB5F3C or proof['table']!=0x101BE90
            or proof['selected_ids']!=list(range(93)) or len(proof['rows'])!=93):
        raise ValueError('UI native table root differs')
    for window in proof['native_windows']:
        a,b=window['start'],window['end']
        if hashlib.sha256(source[a:b]).hexdigest()!=window['sha256']:
            raise ValueError('UI native reader code differs')
    if struct.unpack_from('<I',source,proof['literal'])[0]!=0x0901BE90:
        raise ValueError('UI literal differs')
    spans=[]
    for index,row in enumerate(proof['rows']):
        a,b=row['start'],row['end'];cell=0x101BE90+index*8
        decoded,consumed=_decode_lz77(source[a:b],0x10000,allow_overrun=True)
        if (row['index']!=index or row['pointer_cell']!=cell
                or struct.unpack_from('<I',source,cell)[0]!=0x08000000+a
                or consumed!=b-a or len(decoded)!=row['decoded_bytes']
                or hashlib.sha256(source[a:b]).hexdigest()!=row['sha256']
                or hashlib.sha256(decoded).hexdigest()!=row['decoded_sha256']):
            raise ValueError('UI complete compressed resource differs')
        if current is None or current[a:b]==source[a:b]:spans.append((a,b))
    return spans
