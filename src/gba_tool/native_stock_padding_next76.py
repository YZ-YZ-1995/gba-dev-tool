"""Verified map padding on the exact next75 ROM."""

from .native_stock_padding_next64 import _Next64MapEventPadding

NEXT76_STOCK_PADDING = tuple(
    type(f"NativeMapEventPadding{start:06X}Recovery", (_Next64MapEventPadding,),
         {"start": start, "end": end, "manifest_sha256": signature})
    for start, end, signature in (
        (0x9FCBD0, 0x9FCCBC, "2eb689a78629cbd4d81c26287511f7c05a30c314e5e66e945a4e5db7c969347c"),
        (0x9FCCD0, 0x9FCDC0, "5747e211d12dab4b388bd4a42f2df74d3bc850cc963f4ccc31e20919d7580464"),
        (0x9FCDD4, 0x9FCEC8, "df85a06cdfa3477486ac7aaa0e5090205ea940e802604ca1125dc2a4cf514926"),
        (0xA4200C, 0xA42100, "5ec82853f09e390cc13bf3b56cee3b6f554200ff5c80df24fedf74ffec121895"),
        (0xA425C8, 0xA4273C, "ee0571664ef134051eed35a2515aad792a54f010c2855aa812f3ecd570b3e06b"),
        (0xA448C8, 0xA449F4, "9e82c3bc9705907563715d17e99a71b18ccb523d86a463a6ba5c1d0a2d1cd9ec"),
        (0xA45144, 0xA452E8, "4893daa634636d39c0ef4126dc8be5471a8ea38f568f19b00fffcb20c3df30d8"),
        (0xA46550, 0xA46638, "f004b759e0247a31a196259a43fc69625b6cc4cb7f80addb73c18944ec325043"),
        (0xA46670, 0xA46740, "7fe37fc7f411b6c8a8e542bc83398ec6e4eb43d53e1b91b01f8fd1a65546432b"),
        (0xA46E44, 0xA46FF8, "59ed10951a2631945c7204dc4a6a5b7077d50de8b6ca982c08f1e54760937fcd"),
        (0xA47B64, 0xA47D20, "03d66e4968873d0434c2cf595103e2477eba460711718a3538210718bd1d6815"),
        (0xA4A1AC, 0xA4A298, "f065bb34d16faa74cc05f5c71e6bbb815bd9774baeec8855c9d9bb47f45b3f10"),
        (0xA535A8, 0xA536EC, "cf1caf3608cc943f4f936e3a7414dd105372a34ccd4174fc2bcc5a7df3c8f1e7"),
        (0xA6C588, 0xA6C704, "306aaaf7a1f64b207503bbca8b1d00a503894f733a08deb394bcd6dc2962a04e"),
        (0xA71114, 0xA71198, "05fda1d5e689ac25894f967c8b2e691be244b55e8126a40beb0cdcb81e20702f"),
        (0xA711C0, 0xA712F4, "7c9024d1934de09648e1bf539fdf861a226475fcf0df7aa9af735e4193e39649"),
        (0xA7135C, 0xA71498, "564ce110061738ff50a7ade06acaf984df5fb8bbff553831bf31b3758199c6ee"),
        (0xA714B0, 0xA71560, "2c9c08407f2500ceab152a38f512727b22dbc21a97c9f2181fc106eae73eec0a"),
        (0xA71914, 0xA719A4, "981c4a7e1d15ea1e6ae7d0e4918db8e2f19628e5c205840b7ee79352ed1f8b9e"),
        (0xA719B8, 0xA71AF0, "01e2f4bcd4a6c1102e0e8f22cc9f3249b252720911022ab7bf04353dc995a648"),
        (0xA71B04, 0xA71B90, "b18587cafb541db139b84880e7a42c8437c9b99102e4507e00f6af7c2445fe48"),
        (0xA71C0C, 0xA71CFC, "2783a7b12e522bba2c4206e6330fac3dc3ba69bebc6d9a6be1e9f5ef2baee3d3"),
        (0xA71D40, 0xA71E10, "6a5e1c20895be802385605ebfa0a2fb90ff7ac2e9a19ef8d9483fd8159b6b274"),
        (0xA72054, 0xA720F8, "10c8f5b3f78517996ca3ebd100232128af0a004554054bc41e89b7c8645db6fb"),
        (0xA7245C, 0xA72540, "1dcc264a3f577e27ba21791164372028781c4695c46e3b82f2724980e87d3a93"),
        (0xA73DA0, 0xA73EFC, "4230165663befdc25be49a7b0873a907d9756e1d1c27ba004fdc83c8fceb43e6"),
        (0xA7415C, 0xA74274, "6b5a9f68867cba2e3bb73b4e381cd3c8d10ae28e8547ef8d5dc9f1b7c745f874"),
        (0xA7550C, 0xA755EC, "0178cd9a43f2abc44a977054db281161de032e8a8a7ef4eed380592436815b86"),
        (0xA756CC, 0xA75830, "3b155075b0efb6da81018ac4937d3d71d1f17688d0c9463bc2cfdbb9f46ee387"),
        (0xA77014, 0xA77104, "812979f20e5125a81c1005a69fe0c9f70e64ecf121742738a7c8b38a9c1e39e3"),
        (0xA778AC, 0xA77994, "fec910d4389a7deb275e2b2efcc40852ea277f685e1d03d4afeab8f2a27691f7"),
    )
)

# Keep generated recovery classes importable by qualified name in startup snapshots.
globals().update((owner.__name__, owner) for owner in NEXT76_STOCK_PADDING)
