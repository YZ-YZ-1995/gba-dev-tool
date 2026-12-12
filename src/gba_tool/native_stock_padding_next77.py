"""Verified next76 map-layout padding."""

from .native_stock_padding_next64 import _Next64MapEventPadding

NEXT77_STOCK_PADDING = tuple(
    type(f"NativeMapEventPadding{start:06X}Recovery", (_Next64MapEventPadding,),
         {"start": start, "end": end, "manifest_sha256": signature})
    for start, end, signature in (
        (0x9FFD08, 0x9FFDD4, "cf0a9b2a6878b32fb647ece37d9aba367a5c024ac01071a0c32d3b33bb1c8b6c"),
        (0xA6F910, 0xA6F9AC, "9636df327226b20c4bb073b81931094e640fd34731cccac5d3f12ad13d6d50dd"),
        (0xA766B8, 0xA7675C, "f49e50de9d3a3c3143b48c187281ac416b52edb8d8198dd755817126b458adb4"),
        (0xA77650, 0xA776F8, "9c1472747309a234c5c0a88563fbac8a0795281563880611f925b2d97f993d16"),
    )
)

# Keep generated recovery classes importable by qualified name in startup snapshots.
globals().update((owner.__name__, owner) for owner in NEXT77_STOCK_PADDING)
