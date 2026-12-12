"""Four exact disconnected maps using the existing UE55 native row decoder."""
import hashlib
import json
from pathlib import Path
import struct

from gba_tool import compressed_map_rows as standard
from gba_tool.icon_space_compaction import _references
from gba_tool.resources import _decode_lz77
from gba_tool.rom import GBA_BASE, RomError

MANIFEST_SHA = '8b44d12148e08df68edb05996916a31fec74a930fdbe58c8396ae99bd80dc8c6'
MANIFEST = Path(__file__).with_name('data') / 'compressed_map_rows_extra.json'


def _hash(data):
    return hashlib.sha256(data).hexdigest()


class CompressedMapRowsExtraRecovery:
    manifest_path = MANIFEST
    manifest_sha = MANIFEST_SHA
    manifest_format = 'next44-map-row-extension-1'
    prior_manifests = ()

    def __init__(self, rom, adapter, resources, authorize_owned):
        if rom.sha256 != standard.VERIFIED_SHA256 or resources.rom is not rom:
            raise RomError('Supplemental compressed maps need the exact source ROM')
        self.rom, self.adapter, self.resources = rom, adapter, resources
        self._authorize = authorize_owned
        raw = self.manifest_path.read_bytes()
        if _hash(raw) != self.manifest_sha:
            raise RomError('Supplemental map manifest fingerprint differs')
        self.manifest = json.loads(raw)
        self.rows = self.manifest['rows']
        self._cache = None

    def prepare(self):
        if self._cache is not None:
            return self._cache
        r = self.rom
        source = r.source
        parent, _ = standard._data()
        if (self.manifest['format'] != self.manifest_format
            or self.manifest['source_sha256'] != r.sha256
            or self.manifest['parent_manifest_sha256'] != standard.MANIFEST_SHA):
            raise RomError('Supplemental map source or installed codec lineage differs')
        protected = [(b['start'], b['end']) for b in parent['blocks']] + self.resources._source_intervals()
        for path, digest in self.prior_manifests:
            raw = path.read_bytes()
            if _hash(raw) != digest:
                raise RomError('Prior supplemental map manifest fingerprint differs')
            protected += [(row['start'], row['end']) for row in json.loads(raw)['rows']]
        spans = []
        owners = {}
        refs = {}
        for row in self.rows:
            a,b,t = row['start'],row['end'],row['free_start']
            w,h = row['width'],row['height']
            payload = bytes.fromhex(row['payload'])
            if (not (a % 4 == t % 4 == 0 and a+12+4*h <= t < b)
                or any(x<b and a<y for x,y in protected+spans)
                or b-a != w*h*2 or not 1 <= w <= 80 or not 1 <= h
                or _hash(source[a:b]) != row['sha256'] or _hash(payload) != row['new_payload_sha256']
                or a+len(payload) != t or b-t != row['free_bytes']
                or struct.unpack_from('<IIHH',payload) != (standard.MAGIC,b-a,w,h)):
                raise RomError('Supplemental map row payload geometry differs')
            for i in range(h):
                cell=struct.unpack_from('<I',payload,12+4*i)[0]-GBA_BASE
                if cell % 4 or not a+12+4*h <= cell < t:
                    raise RomError('Supplemental map row offset differs')
                raw, _ = _decode_lz77(payload[cell-a:],160)
                if raw != source[a+2*w*i:a+2*w*(i+1)]:
                    raise RomError('Supplemental map row did not retain every metatile')
            for group,num,header,layout,width,height,start in row['owners']:
                layout_id = struct.unpack_from('<H', source, header+18)[0]
                group_at = struct.unpack_from('<I',source,0xA54698+4*group)[0] - GBA_BASE
                # The native loader uses a separate indexed layout table.
                if (not 1 <= layout_id <= 1023
                    or (width,height,start)!=(w,h,a) or not 0 < group_at < len(source)
                    or struct.unpack_from('<I',source,group_at+4*num)[0] != GBA_BASE+header
                    or struct.unpack_from('<I',source,0xCFD124+4*(layout_id-1))[0] != GBA_BASE+layout
                    or struct.unpack_from('<II',source,layout) != (w,h)
                    or struct.unpack_from('<I',source,layout+12)[0] != GBA_BASE+a):
                    raise RomError('Supplemental map lacks its exact native layout roots')
                connection = struct.unpack_from('<I',source,header+12)[0] - GBA_BASE
                if connection >= 0 and struct.unpack_from('<I',source,connection)[0] != 0:
                    raise RomError('Supplemental native map has a raw neighboring map read')
                owners[layout+12] = GBA_BASE+a
            for record in row['owner_data']:
                x,y=record['start'],record['end']
                if _hash(source[x:y]) != record['sha256']:
                    raise RomError('Supplemental map original owner changed')
            for entry in row['references']:
                site,word=entry['site'],entry['word']
                if entry['source_present']:
                    if struct.unpack_from('<I',source,site)[0]!=word:
                        raise RomError('Supplemental map original reference word differs')
                    refs[site]=word
                if entry['classification']=='native_layout_data_pointer':
                    if owners.get(site)!=word:
                        raise RomError('Supplemental map native reference cannot resolve')
                else:
                    if not any(x['start'] <= site <= x['end']-4 for x in entry['origins']):
                        raise RomError('Supplemental map data word crosses its complete owner')
                    for x in entry['origins']:
                        if x['source'] and _hash(source[x['start']:x['end']])!=x['sha256']:
                            raise RomError('Supplemental map typed source fingerprint differs')
            spans.append((a,b))
        if dict(_references(source,spans)) != refs:
            raise RomError('Supplemental map has another original incoming word')
        self._cache={'owners':spans,'bytes':sum(b['free_bytes'] for b in self.rows)}
        return self._cache

    @property
    def active(self):
        return any(a < row['end'] and row['free_start'] < b
                   for a,b in self.rom.recycled_ranges for row in self.rows)

    def _runtime(self):
        parent, blob=standard._data()
        r=self.rom
        for hook in parent['hooks']:
            if r.read(hook['offset'],8)!=bytes.fromhex(hook['new_hex']):
                raise RomError('Supplemental maps need the original installed row-decoder hooks')
        start=parent['code_start']
        for row in parent['blocks']:
            if row['start']<=start<row['free_start']:
                at=row['blob_offset']+start-row['start']
                count=parent['generic_code_bytes']
                if r.read(start,count)!=blob[at:at+count]:
                    raise RomError('Supplemental maps require the unchanged existing decoder')
                return
        raise RomError('Supplemental maps cannot verify the existing decoder')

    def apply(self):
        p=self.prepare()
        r=self.rom
        if self.active or _hash(r.data)!=self.manifest['verified_working_sha256']:
            raise RomError('Supplemental map first install requires the exact reviewed working ROM')
        self._runtime()
        approved = {(x['site'],x['word']): x for row in self.rows for x in row['references'] if x['live_present']}
        if set(_references(r.data,p['owners']))!=set(approved):
            raise RomError('Supplemental map writable candidate has another live incoming word')
        for (site,word),entry in approved.items():
            for row in entry['origins']:
                a,b=row['start'],row['end']
                if _hash(r.read(a,b-a))!=row['sha256']:
                    raise RomError('Supplemental map exact live data proof differs')
            if entry['classification']=='live_iron_bundle_stats_scalar':
                if self.adapter.species_offset('species')+1293*28!=site:
                    raise RomError('Supplemental map observed scalar no longer belongs to the stats table')
            if entry['classification']=='rooted_lz_front_species_3':
                art=self.resources._asset(3,'front_sprite')
                if art['offset']!=entry['origins'][0]['start'] or art['offset']+art['size']!=entry['origins'][0]['end']:
                    raise RomError('Supplemental map original graphics origin changed')
        for row in self.rows:
            a,b=row['start'],row['end']
            if (_hash(r.read(a,b-a))!=row['sha256'] or any(x<b and a<y for x,y in r.allocations+r.recycled_ranges)):
                raise RomError('Supplemental map source is edited or already allocated')
            for owner in row['owner_data']:
                x,y=owner['start'],owner['end']
                if _hash(r.read(x,y-x))!=owner['sha256']:
                    raise RomError('Supplemental map live layout/connection identity changed')
        with r.transaction(f'Losslessly compress {len(self.rows)} disconnected maps with the existing row decoder'):
            for a,b in p['owners']:
                self._authorize(a,b)
            for row in self.rows:
                a,t,b=row['start'],row['free_start'],row['end']
                r.write(a,bytes.fromhex(row['payload']))
                r.recycle(t,b)
            errors=self.validate()
            if errors:raise RomError(errors[0]['message'])
        return {'bytes':p['bytes'],'maps':[row['quick_view'] for row in self.rows]}

    def validate(self):
        if not self.active:return []
        try:
            self.prepare()
            self._runtime()
            r=self.rom
            for row in self.rows:
                a,t,b=row['start'],row['free_start'],row['end']
                if (_hash(r.read(a,t-a))!=row['new_payload_sha256']
                    or not any(x<=t<b<=y for x,y in r.recycled_ranges)
                    or any(x<t and a<y for x,y in r.allocations)):
                    raise RomError('Supplemental map repacked owner or retired tail differs')
                for owner in row['owner_data']:
                    x,y=owner['start'],owner['end']
                    if _hash(r.read(x,y-x))!=owner['sha256']:
                        raise RomError('Supplemental map retained native layout differs')
        except (RomError,ValueError,IndexError,struct.error) as error:
            return [{'severity':'error','message':'Supplemental compressed maps: '+str(error)}]
        return []


class CompressedMapRowsPaldeaRecovery(CompressedMapRowsExtraRecovery):
    manifest_path = MANIFEST.with_name('compressed_map_rows_paldea.json')
    manifest_sha = 'c7f273680a9603406a0da6df22a825f0d8147b076d093b66237dd87235fa5481'
    manifest_format = 'next45-map-row-extension-1'
    prior_manifests = ((MANIFEST, MANIFEST_SHA),)


class CompressedMapRowsKitakamiRecovery(CompressedMapRowsExtraRecovery):
    manifest_path = MANIFEST.with_name('compressed_map_rows_kitakami.json')
    manifest_sha = '6769f0821d855298d071e9d33b9019d1985973840985db1734b9be3ccc0ab347'
    manifest_format = 'next46-map-row-extension-1'
    prior_manifests = CompressedMapRowsPaldeaRecovery.prior_manifests + (
        (CompressedMapRowsPaldeaRecovery.manifest_path, CompressedMapRowsPaldeaRecovery.manifest_sha),
    )


class CompressedMapRowsIndigoRecovery(CompressedMapRowsExtraRecovery):
    manifest_path = MANIFEST.with_name('compressed_map_rows_indigo.json')
    manifest_sha = 'd0a2316da34282b544966c3055d23cbf9a3c66250db972ca64ecd3d363dc0763'
    manifest_format = 'next47-map-row-extension-1'
    prior_manifests = CompressedMapRowsKitakamiRecovery.prior_manifests + (
        (CompressedMapRowsKitakamiRecovery.manifest_path, CompressedMapRowsKitakamiRecovery.manifest_sha),
    )


class CompressedMapRowsPostgameAuxRecovery(CompressedMapRowsExtraRecovery):
    manifest_path = MANIFEST.with_name('compressed_map_rows_postgame_aux.json')
    manifest_sha = '2a30e838cdfff84eeda34ec2c5aa50eaca4efb07f85f9c94735064bcc0944f2d'
    manifest_format = 'next50-map-row-extension-1'
    prior_manifests = CompressedMapRowsIndigoRecovery.prior_manifests + (
        (CompressedMapRowsIndigoRecovery.manifest_path, CompressedMapRowsIndigoRecovery.manifest_sha),
    )


class CompressedMapRowsSupportRecovery(CompressedMapRowsExtraRecovery):
    manifest_path = MANIFEST.with_name('compressed_map_rows_support.json')
    manifest_sha = '4ec6e5d068b7c59a430583c4d16cd2039760d0e492edf8eed97ce95024282079'
    manifest_format = 'next50-support-map-row-1'
    prior_manifests = CompressedMapRowsPostgameAuxRecovery.prior_manifests + (
        (CompressedMapRowsPostgameAuxRecovery.manifest_path, CompressedMapRowsPostgameAuxRecovery.manifest_sha),
    )


class CompressedMapRowsRouteBatchRecovery(CompressedMapRowsExtraRecovery):
    manifest_path = MANIFEST.with_name('compressed_map_rows_route_batch.json')
    manifest_sha = 'e5674566f433884352820a77ae6b606a78804fd375b9789df4077a34612b6e27'
    manifest_format = 'next51-map-rows-1'
    prior_manifests = CompressedMapRowsSupportRecovery.prior_manifests + (
        (CompressedMapRowsSupportRecovery.manifest_path, CompressedMapRowsSupportRecovery.manifest_sha),
    )


class CompressedMapRowsRouteExtraRecovery(CompressedMapRowsExtraRecovery):
    manifest_path = MANIFEST.with_name('compressed_map_rows_route_extra.json')
    manifest_sha = '781d2fc477491a6d7fe50e9d7ef2d9f2e3506e4210903032ac1c6a126ae5081d'
    manifest_format = 'next51-map-rows-extra-1'
    prior_manifests = CompressedMapRowsRouteBatchRecovery.prior_manifests + (
        (CompressedMapRowsRouteBatchRecovery.manifest_path, CompressedMapRowsRouteBatchRecovery.manifest_sha),
    )


class CompressedMapRowsSupportBatchRecovery(CompressedMapRowsExtraRecovery):
    manifest_path = MANIFEST.with_name('compressed_map_rows_support_batch.json')
    manifest_sha = 'ae17da1ffd956bafd71dd10c2068f82a4fd494abc4bff2201664ad14d59deebe'
    manifest_format = 'next52-support-map-rows-1'
    prior_manifests = CompressedMapRowsRouteExtraRecovery.prior_manifests + (
        (CompressedMapRowsRouteExtraRecovery.manifest_path, CompressedMapRowsRouteExtraRecovery.manifest_sha),
    )


class CompressedMapRowsSupportExtraRecovery(CompressedMapRowsExtraRecovery):
    manifest_path = MANIFEST.with_name('compressed_map_rows_support_extra.json')
    manifest_sha = 'd3b20603685324775246e158928acf63a9f52c5dcd413489f53a833f370bfa10'
    manifest_format = 'next52-support-map-rows-extra-1'
    prior_manifests = CompressedMapRowsSupportBatchRecovery.prior_manifests + (
        (CompressedMapRowsSupportBatchRecovery.manifest_path, CompressedMapRowsSupportBatchRecovery.manifest_sha),
    )


class CompressedMapRowsLargeRowRecovery(CompressedMapRowsExtraRecovery):
    manifest_path = MANIFEST.with_name('compressed_map_rows_large_row.json')
    manifest_sha = '453024dc27c8781f72a07763ea6c3c3a4f49b7928c5aac4ed137c6a6e43a58d9'
    manifest_format = 'next53-large-native-row-1'
    prior_manifests = CompressedMapRowsSupportExtraRecovery.prior_manifests + (
        (CompressedMapRowsSupportExtraRecovery.manifest_path, CompressedMapRowsSupportExtraRecovery.manifest_sha),
    )


class CompressedMapRowsRetiredGraphicsRecovery(CompressedMapRowsExtraRecovery):
    manifest_path = MANIFEST.with_name('compressed_map_rows_retired_graphics.json')
    manifest_sha = 'b42e7af1751f54e990ce4bd34c8cd5ba72646649a015d041a9da46b3799bd25c'
    manifest_format = 'next53-retired-graphics-map-row-1'
    prior_manifests = CompressedMapRowsLargeRowRecovery.prior_manifests + (
        (CompressedMapRowsLargeRowRecovery.manifest_path, CompressedMapRowsLargeRowRecovery.manifest_sha),
    )

    def _runtime(self):
        super()._runtime()
        from .native_shorter_lz_tail import START, END
        if not any(a<=START<END<=b for a,b in self.rom.recycled_ranges):
            raise RomError('Supplemental maps require the verified retired stock graphics')


class CompressedMapRowsNext55Recovery(CompressedMapRowsExtraRecovery):
    manifest_path = MANIFEST.with_name('compressed_map_rows_next55.json')
    manifest_sha = 'a44ae9facd0b48d4d23265dceeb961ddd4c5c5f2696c8466cec004722dc5142d'
    manifest_format = 'next55-map-row-1'
    prior_manifests = CompressedMapRowsRetiredGraphicsRecovery.prior_manifests + (
        (CompressedMapRowsRetiredGraphicsRecovery.manifest_path, CompressedMapRowsRetiredGraphicsRecovery.manifest_sha),
    )

    def _runtime(self):
        super()._runtime()
        from .native_shorter_lz_tail import NativeTilesetExtendedGapRecovery
        start,end = NativeTilesetExtendedGapRecovery.start,NativeTilesetExtendedGapRecovery.end
        if not any(a<=start<end<=b for a,b in self.rom.recycled_ranges):
            raise RomError('Supplemental map requires the verified extended tileset gap')
