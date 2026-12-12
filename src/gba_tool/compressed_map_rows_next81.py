"""Reclaim the losslessly compressed map 24:44 grid tail."""

from .compressed_map_rows_extra import CompressedMapRowsExtraRecovery, CompressedMapRowsNext55Recovery


class CompressedMapRowsNext81Recovery(CompressedMapRowsExtraRecovery):
    manifest_path = CompressedMapRowsNext55Recovery.manifest_path.with_name('compressed_map_rows_next81.json')
    manifest_sha = 'c82c6e6a892c3c5e99e4d8908052966f85b3de0dd49979f0c5c196b189449ae8'
    manifest_format = 'next81-map-row-1'
    prior_manifests = CompressedMapRowsNext55Recovery.prior_manifests + (
        (CompressedMapRowsNext55Recovery.manifest_path, CompressedMapRowsNext55Recovery.manifest_sha),
    )
