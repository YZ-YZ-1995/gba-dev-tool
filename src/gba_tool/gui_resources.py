"""Chinese display of asset metadata from the project resource managers."""

RESOURCE_NAMES = {
    "front_sprite": "正面精灵图",
    "back_sprite": "背面精灵图",
    "normal_palette": "普通调色板",
    "shiny_palette": "异色调色板",
    "icon": "小图标",
    "icon_palette": "小图标调色板",
}

RESOURCE_WARNINGS = {
    "Unown alternate letters use other species slots": "未知图腾的其他字母形态使用独立的宝可梦槽位。",
    "Spinda PID spots are rendered by game code and are not part of these pixels":
        "晃晃斑的斑点由游戏按性格值（PID）绘制，精灵图仅包含底图。",
}

RESOURCE_FIELDS = (
    ("index", "调色板编号", "{}"),
    ("palette_count", "调色板组数", "{}（每组 16 色）"),
    ("frame_count", "总帧数", "{}"),
    ("size", "存储大小", "{:,} 字节"),
    ("decoded_size", "解码后大小", "{:,} 字节"),
    ("shared_refs", "匹配的资源指针数", "{:,}"),
    ("offset", "资源文件偏移", "0x{:X}"),
    ("pointer_offset", "资源指针文件偏移", "0x{:X}"),
    ("palette_id_offset", "图标调色板编号的文件偏移", "0x{:X}"),
)

CRY_FIELDS = (
    ("cry_id", "叫声槽位编号", "{}"),
    ("encoding", "编码", "{}"),
    ("sample_rate", "采样率", "{:,} Hz"),
    ("sample_count", "采样点数", "{:,}"),
    ("compressed_size", "压缩采样大小", "{:,} 字节"),
    ("loop_start", "循环起点", "{}"),
    ("tone_type", "音色类型字节", "0x{:02X}"),
    ("key", "音高键值", "{}"),
    ("tone_offset", "音色表项文件偏移", "0x{:X}"),
    ("wave_offset", "采样文件偏移", "0x{:X}"),
)

IMPORT_FIELDS = (
    ("source_sample_rate", "源采样率", "{:,} Hz"),
    ("source_sample_count", "源采样点数", "{:,}"),
    ("source_sample_width", "源采样宽度", "{} 字节"),
    ("source_wav_sha256", "源 WAV 的 SHA-256", "{}"),
    ("allocation_end", "分配区结束偏移（不含）", "0x{:X}"),
)


def _fields(data, fields):
    return [f"{label}　{fmt.format(data[key])}" for key, label, fmt in fields if data.get(key) is not None]


def resource_details(item):
    kind = item["kind"]
    lines = [RESOURCE_NAMES.get(kind, f"未知资源类型（{kind}）")]
    if item.get("width") is not None and item.get("height") is not None:
        lines.append(f"图像尺寸　{item['width']} × {item['height']} 像素")
    if item.get("frame_width") is not None and item.get("frame_height") is not None:
        lines.append(f"每帧尺寸　{item['frame_width']} × {item['frame_height']} 像素")
    if "compressed" in item:
        lines.append("存储格式　" + ("LZ10 压缩" if item["compressed"] else "未压缩"))
    if item.get("static_icon"):
        lines.append("图标类型　静态图标")
    if item.get("editable") is False:
        lines.append("可编辑　否")
    lines.extend(_fields(item, RESOURCE_FIELDS))
    if warning := item.get("warning"):
        lines.extend(("", f"提示　{RESOURCE_WARNINGS.get(warning, warning)}"))
    for palette in item.get("palette_references", ()):
        lines.extend(("", "关联" + resource_details(palette)))
    return "\n".join(lines)


def cry_details(info, species_label):
    lines = []
    if "species" in info:
        lines.append(f"宝可梦　{species_label(info['species'])}")
    if "reverse" in info:
        lines.append("读取的音色表　" + ("反向（离线）" if info["reverse"] else "普通"))
    lines.extend(_fields(info, CRY_FIELDS))
    if "adsr" in info:
        lines.append("音量包络（起音／衰减／维持／释音）　" + "／".join(map(str, info["adsr"])))
    if "mapping_offset" in info:
        mapping = info["mapping_offset"]
        lines.append("叫声映射　" + ("直接取宝可梦内部编号减一" if mapping is None else f"文件偏移 0x{mapping:X}"))
    if "reverse_dispatch_valid" in info:
        lines.append("游戏内反向播放入口校验　" + ("通过" if info["reverse_dispatch_valid"] else "未通过"))
    if "editable" in info:
        lines.append("可替换　" + ("是" if info["editable"] else "否"))
    if "shared_species" in info:
        shared = info["shared_species"]
        lines.extend(("", f"共用此槽位的其他宝可梦（{len(shared)} 只）",
                      "、".join(map(species_label, shared)) or "无"))
    if info.get("imported"):
        lines.extend(("", "WAV 导入记录", *_fields(info, IMPORT_FIELDS)))
        if "source_species" in info:
            lines.append(f"导入时绑定的宝可梦　{species_label(info['source_species'])}")
    return "\n".join(lines)
