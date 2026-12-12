"""Reclaim the verified Map 35:7 tail for the PC icons."""

from .compressed_map_rows_extra import CompressedMapRowsExtraRecovery
from .compressed_map_rows_next86 import CompressedMapRowsNext86RouteRecovery


class CompressedMapRowsNext87Recovery(CompressedMapRowsExtraRecovery):
    manifest_path = CompressedMapRowsNext86RouteRecovery.manifest_path.with_name('compressed_map_rows_next87.json')
    manifest_sha = '8ca43e0e4a91310a5fb92b16a8a4e33f8df996576e4b118bcf1dd28191106e7a'
    manifest_format = 'next87-map-row-1'
    prior_manifests = CompressedMapRowsNext86RouteRecovery.prior_manifests + (
        (CompressedMapRowsNext86RouteRecovery.manifest_path, CompressedMapRowsNext86RouteRecovery.manifest_sha),
    )
