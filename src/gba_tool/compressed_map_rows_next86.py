"""Reclaim the losslessly compressed map 37:104 grid tail."""

from .compressed_map_rows_extra import CompressedMapRowsExtraRecovery
from .compressed_map_rows_next81 import CompressedMapRowsNext81Recovery


class CompressedMapRowsNext86Recovery(CompressedMapRowsExtraRecovery):
    manifest_path = CompressedMapRowsNext81Recovery.manifest_path.with_name('compressed_map_rows_next86.json')
    manifest_sha = '2325244a5e009a4072f040300b28dc71437ae1f9b38b684d55394a1ce40bca07'
    manifest_format = 'next86-map-row-1'
    prior_manifests = CompressedMapRowsNext81Recovery.prior_manifests + (
        (CompressedMapRowsNext81Recovery.manifest_path, CompressedMapRowsNext81Recovery.manifest_sha),
    )


class CompressedMapRowsNext86ExtraRecovery(CompressedMapRowsExtraRecovery):
    manifest_path = CompressedMapRowsNext86Recovery.manifest_path.with_name('compressed_map_rows_next86_extra.json')
    manifest_sha = '3a54911de009314a23137704f8cf6e08196690fdbef06112d3b7d82509721f10'
    manifest_format = 'next86-map-row-extra-1'
    prior_manifests = CompressedMapRowsNext86Recovery.prior_manifests + (
        (CompressedMapRowsNext86Recovery.manifest_path, CompressedMapRowsNext86Recovery.manifest_sha),
    )


class CompressedMapRowsNext86RouteRecovery(CompressedMapRowsExtraRecovery):
    manifest_path = CompressedMapRowsNext86Recovery.manifest_path.with_name('compressed_map_rows_next86_route.json')
    manifest_sha = 'd75f56acb0967ad0f6a3a830364590e28e865febc226e2d6ea5dcd6a65ba047c'
    manifest_format = 'next86-map-row-route-1'
    prior_manifests = CompressedMapRowsNext86ExtraRecovery.prior_manifests + (
        (CompressedMapRowsNext86ExtraRecovery.manifest_path, CompressedMapRowsNext86ExtraRecovery.manifest_sha),
    )
