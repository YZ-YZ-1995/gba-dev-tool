"""Preserve native Pokédex data in 28-byte rows with expanded sort readers."""
import base64,gzip,hashlib,json
from pathlib import Path
from functools import lru_cache
from .rom import RomError
from .rom_profiles import VERIFIED_SHA256
DATA=Path(__file__).with_name('native_dex_packed.json.gz')
DATA_SHA256='3efb460f3fbccd4d7f9fd32b89954c123d13dd23f715ea2671a601f14f6ed614'
ROW_START,ROW_END=0x1250000,0x1257038
VENEER=(0x42713c,0x427148)

@lru_cache(maxsize=1)
def parts():
 encoded=DATA.read_bytes()
 if hashlib.sha256(encoded).hexdigest()!=DATA_SHA256:raise RomError('Packed dex manifest changed')
 m=json.loads(gzip.decompress(encoded))
 return tuple((p['offset'],base64.b64decode(p['before']),base64.b64decode(p['after'])) for p in m['changes'])

def authorize(rom):
 if rom.sha256!=VERIFIED_SHA256:raise RomError('Packed dex requires the verified native source')
 for at,before,after in parts():
  if len(before)!=len(after):raise RomError('Packed dex journal lengths differ')
  if at==VENEER[0]:continue
  cursor,end=at,at+len(before)
  for a,b,_ in sorted(rom.regions):
   if b<=cursor or a>=end:continue
   if cursor<a:rom.authorize(cursor,min(a,end),'Verified packed Pokédex rows and readers')
   cursor=max(cursor,b)
   if cursor>=end:break
  if cursor<end:rom.authorize(cursor,end,'Verified packed Pokédex rows and readers')

def recognize(rom):
 signature=next((after for at,before,after in parts() if at==VENEER[0]),None)
 return VENEER in rom.allocations and rom.read(VENEER[0],12)==signature

def unpack(row):
 if len(row)!=28:raise ValueError('Wrong packed row length')
 return row[:20]+b'\0\0'+row[20:28]+b'\0\0'

def validate(project):
 rom=project.rom
 from . import native_dex_legacy_flags
 legacy=native_dex_legacy_flags.active(rom)
 if legacy:
  issues=native_dex_legacy_flags.validate(project)
  if issues:return issues
 if VENEER not in rom.allocations:return []
 if not recognize(rom):return [{'severity':'error','message':'Packed dex trampoline differs'}]
 for at,before,after in parts():
  if legacy:
   expected=bytearray(after)
   for other,payload in ((native_dex_legacy_flags.ENTRY,rom.read(native_dex_legacy_flags.ENTRY,12)),):
    start,end=max(at,other),min(at+len(after),other+len(payload))
    if start<end:expected[start-at:end-at]=payload[start-other:end-other]
   after=bytes(expected)
  # Existing structured rows remain editable; all instruction and sort bytes remain fixed.
  check=max(at,ROW_END) if at<ROW_END and at+len(after)>ROW_START else at
  if check>=at+len(after):continue
  if rom.read(check,at+len(after)-check)!=after[check-at:]:
   return [{'severity':'error','message':f'Packed dex code or sort bytes differ at {check:X}'}]
 return []

def install(project, expected_working_sha256=None):
 rom=project.rom;m=json.loads(gzip.decompress(DATA.read_bytes()))
 expected=m['base'] if expected_working_sha256 is None else expected_working_sha256
 if hashlib.sha256(rom.data).hexdigest()!=expected:raise RomError('Packed dex reviewed working state differs')
 for at,before,after in parts():
  if rom.read(at,len(before))!=before:raise RomError(f'Packed dex baseline differs at {at:X}')
 authorize(rom)
 with rom.transaction('Pack native Pokédex rows and extend sort readers'):
  rom.allocate(12,at=VENEER[0])
  for at,before,after in parts():
   if rom.read(at,len(before))!=before:raise RomError(f'Packed dex baseline differs at {at:X}')
   rom.write(at,after)
  if expected==m['base'] and hashlib.sha256(rom.data).hexdigest()!=m['output']:raise RomError('Packed dex output digest differs')
  issues=validate(project)
  if issues:raise RomError(issues[0]['message'])
 project.adapter._sync_layout()
