"""Repack five adjacent original images while preserving full LZ10 output."""
import hashlib
import struct
from pathlib import Path

from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .resources import _decode_lz77
from .static_icons import MIRROR_BASE, SOURCE_COUNT, icon_offset
from .word_scan import rom_range_words

START, TAIL, END = 0x15E7808, 0x15E8D3C, 0x15E8FF0
ROWS = (
 ('front_sprite', 256, 0x15E7808, 0x15E8164, 0x15E7808, 2160, '4b53df42b787854c98ef92c9a4328c7e699a18f1ebdcf5f33f54db76158fe123', '35fe0781e2c0a4db3d5a290b7cafc70f44a15b89788fe522716150e841f973ff'),
 ('back_sprite', 256, 0x15E8168, 0x15E8683, 0x15E8078, 1202, '494afbe257e393a6fc39c303c63ed4ef739b40a205aaaf2eba3a6b9fc4243ae2', 'cbf0f7e052bf3a1bd7015d1d135882aa229f4e47e3011596b84929fec30c540b'),
 ('normal_palette', 256, 0x15E8684, 0x15E86AC, 0x15E852C, 40, '6704a21634fcf7cca4aee357a4f07fb9bf0a9fac68c8588c73bf7ad2cb433af7', '6704a21634fcf7cca4aee357a4f07fb9bf0a9fac68c8588c73bf7ad2cb433af7'),
 ('shiny_palette', 256, 0x15E86AC, 0x15E86D4, 0x15E8554, 40, '9cc38ae2d6e163c43956ef16de11e57c1249b5f6cb58ec9c83a4274c972dfd39', '9cc38ae2d6e163c43956ef16de11e57c1249b5f6cb58ec9c83a4274c972dfd39'),
 ('front_sprite', 257, 0x15E86D4, 0x15E8FEE, 0x15E857C, 1981, '3a95809c62a01c29e3550b1a1f23f72cb9ac486be25b6c9f36b6db58fb047e57', '18698488d603a6f05b0ed6d15995af0ea00a40abd70e3734e9ab9e44d0fed0f7'),
)
# Non-table matches are instruction boundaries, a pointer-table boundary, PCM, or the exact LZ streams below.
FALSE_SITES = (0x6A9B, 0x318D9, 0x7DDFF, 0x87411, 0x8D16B, 0xA92E1, 0xC53D1, 0xC603B, 0xC60B1, 0xD5E95, 0xD99B7, 0x12BC57, 0x2E0BB5, 0x50E4D3, 0x831447, 0x15B7EB, 0x15FFD5, 0x7EAA9E, 0x102B9F, 0x10EBB1, 0x175DB9, 0x19F4A7, 0x1B6DFF, 0x1B7311, 0x1B7E8B, 0xFADBB1, 0xFB5EC9, 0x1288C73)
ORIGINS = (
 (0xFA5ED0,0xFADFB2,'8a0beb94628a33066cf55b0eaf35b6d8947f9fd622df917d79162640d7942854',38400),
 (0xFAE1A0,0xFB62CB,'858310e3d86fcca8b8088fb1df4145eb10d21d2a86a9d08b376a6dd39e6bd63e',38400),
 (0x1288C64,0x1288C8C,'7fdc3a63bb4fcdbc8a8f09780ebda58dbfb13ca2fa8d0b1424e6ebf296571157',32),
 (0x831008,0x832811,'927253c67ab6a9bae25b03c695a92358c2dfd8e889da6faf6fd4f3da1df4a6c9',None),
 (0x7E996C,0x7EB7D5,'e64e21488c1fabe1b47332203468dbe8e299d2c03057e3d70f8d6c29f97934a9',None),
)

def _sha(data):
 return hashlib.sha256(data).hexdigest()

def _full(data):
 """Match the native decoder's final complete token, including any overrun."""
 if data[:1] != b'\x10':
  raise RomError('Invalid LZ10 image')
 limit = int.from_bytes(data[1:4], 'little')
 if limit > 0x10000:
  raise RomError('Unexpected LZ10 output size')
 out = bytearray(); at = 4
 while len(out) < limit:
  flags = data[at]; at += 1
  for bit in range(7, -1, -1):
   if len(out) >= limit: break
   if flags & (1 << bit):
    value = int.from_bytes(data[at:at+2], 'big'); at += 2
    distance = (value & 4095) + 1
    if distance > len(out): raise RomError('Invalid LZ10 back-reference')
    for _ in range((value >> 12) + 3): out.append(out[-distance])
   else:
    out.append(data[at]); at += 1
 return limit, bytes(out), at

def _packed(row):
 return (Path(__file__).parent / 'data' / f'repack15e78_{row[0]}{row[1]}.lz').read_bytes()

def _refs(data):
    yield from rom_range_words(data, START, END)

class RepackedSprites15e78Recovery:
 def __init__(self, rom, adapter, resources, authorize):
  if rom.sha256 != VERIFIED_SHA256 or resources.rom is not rom:
   raise RomError('Sprite repack requires the verified source')
  self.rom,self.adapter,self.resources,self._authorize = rom,adapter,resources,authorize
  self._plan = None

 def prepare(self):
  if self._plan is not None: return self._plan
  source=self.rom.source; spans=self.resources._source_intervals()
  expected={}
  for row in ROWS:
   kind,species,start,end,target,size,oldsha,newsha=row
   asset=self.resources._asset(species,kind,source=True); packed=_packed(row)
   if (asset['offset'] != start or asset['size'] != end-start or _sha(asset['data']) != oldsha
       or len(packed) != size or _sha(packed) != newsha or _full(asset['data'])[:2] != _full(packed)[:2]
       or (start,end) not in spans or any(a<end and start<b and (a,b)!=(start,end) for a,b in spans)):
    raise RomError('Sprite repack ownership or full native output differs')
   expected[asset['pointer_offset']] = GBA_BASE+start
  for start,end,digest,size in ORIGINS:
   blob=source[start:end]
   if _sha(blob)!=digest: raise RomError('Sprite repack reference origin differs')
   if size is not None:
    decoded,consumed=_decode_lz77(blob,0x10000,allow_overrun=True)
    if len(decoded)!=size or consumed != end-start: raise RomError('Sprite repack reference LZ differs')
  if source[0x15E8164:0x15E8168] != b'\0'*4 or source[0x15E8683:0x15E8684] != b'\0' or source[0x15E8FEE:END] != b'\0\0':
   raise RomError('Sprite repack alignment bytes differ')
  expected.update({site:struct.unpack_from('<I',source,site)[0] for site in FALSE_SITES})
  if dict(_refs(source)) != expected: raise RomError('Sprite repack has an unreviewed source reference')
  self._plan={'owners':[(START,END)],'bytes':END-TAIL}
  return self._plan

 @property
 def active(self):
  return any(a<=START and END<=b for a,b in self.rom.recycled_ranges)

 def apply(self):
  plan=self.prepare();rom=self.rom
  if self.active:
   issues=self.validate()
   if issues: raise RomError(issues[0]['message'])
   return plan
  if rom.read(START,END-START)!=rom.source[START:END] or any(a<END and START<b for a,b in rom.allocations):
   raise RomError('Sprite bank was edited or allocated')
  cells={self.resources._pointer_at(row[1],row[0]):GBA_BASE+row[2] for row in ROWS}
  if any(rom.read(cell,4)!=struct.pack('<I',value) for cell,value in cells.items()):
   raise RomError('Sprite bank pointer was edited')
  approved={site:struct.unpack_from('<I',rom.source,site)[0] for site in FALSE_SITES}
  approved.update(cells)
  if any(rom.read(site-2,8)!=rom.source[site-2:site+6] for site in FALSE_SITES):
   raise RomError('Sprite reference instruction or data context was edited')
  for start,end,_,_ in ORIGINS:
   if rom.read(start,end-start)!=rom.source[start:end]: raise RomError('Sprite reference origin was edited')
  for site,value in _refs(rom.data):
   if approved.get(site)==value: continue
   dead=any(a<=site and site+4<=b for a,b in rom.recycled_ranges) and not any(a<site+4 and site<b for a,b in rom.allocations)
   if not dead: raise RomError(f'Sprite bank has an unreviewed live mirror reference at {site:X}')
  with rom.transaction('Repack adjacent original sprites'):
   self._authorize(START,END)
   rom.recycle(START,END)
   for row in ROWS:
    kind,species,_,_,target,size,_,_=row
    rom.allocate(size,at=target);rom.write(target,_packed(row))
    rom.write_pointer(self.resources._pointer_at(species,kind),target)
   issues=self.validate()
   if issues: raise RomError(issues[0]['message'])
  return plan

 def validate(self):
  if not self.active: return []
  try:
   self.prepare()
   for row in ROWS:
    kind,species,_,_,target,size,_,_=row
    if ((target,target+size) not in self.rom.allocations or self.rom.pointer(self.resources._pointer_at(species,kind))!=target
        or self.rom.read(target,size)!=_packed(row) or _full(self.rom.read(target,size))[:2]!=_full(self.resources._asset(species,kind,source=True)['data'])[:2]):
     raise RomError('Repacked sprite or full native output differs')
   for start,end,digest,_ in ORIGINS:
    if _sha(self.rom.read(start,end-start))!=digest: raise RomError('Sprite reference origin changed')
   if any(self.rom.read(site-2,8)!=self.rom.source[site-2:site+6] for site in FALSE_SITES):
    raise RomError('Sprite reference instruction or data context changed')
   expected={(row[0],row[1]) for row in ROWS}
   for kind in ('front_sprite','back_sprite','normal_palette','shiny_palette','icon'):
    for species in range(self.adapter.species_count):
     cell=self.resources._pointer_at(species,kind);pointer=struct.unpack('<I',self.rom.read(cell,4))[0]
     target=icon_offset(self.rom,species,pointer) if kind=='icon' and species>=SOURCE_COUNT and MIRROR_BASE<=pointer<MIRROR_BASE+0x2000000 else self.rom.pointer(cell)
     if START<=target<END and (kind,species) not in expected:
      asset=self.resources._asset(species,kind)
      if species>=SOURCE_COUNT and any(a==target and target+asset['size']<=b for a,b in self.rom.allocations): continue
      raise RomError('Unexpected resource references repacked sprite bank')
  except (RomError, ValueError, IndexError) as error:
   return [{'severity':'error','message':str(error)}]
  return []
