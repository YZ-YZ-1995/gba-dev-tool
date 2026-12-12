"""Asset metadata has Chinese display labels and keeps native identifiers."""

import unittest

from gba_tool.gui_resources import cry_details, resource_details


class ResourceDetailsTests(unittest.TestCase):
    def test_icon_details_show_dimensions_and_referenced_palette(self):
        details = resource_details({
            "kind": "icon", "width": 32, "height": 64, "frame_width": 32, "frame_height": 32,
            "frame_count": 2, "compressed": False, "size": 1024, "offset": 0xC362AC,
            "palette_references": [
                {"kind": "icon_palette", "index": 0, "offset": 0xDDD008, "palette_count": 1},
            ],
        })
        self.assertIn("图像尺寸　32 × 64 像素", details)
        self.assertIn("存储格式　未压缩", details)
        self.assertIn("资源文件偏移　0xC362AC", details)
        self.assertIn("关联小图标调色板\n调色板编号　0", details)
        self.assertNotIn("palette_references", details)

    def test_known_notice_is_localized_and_unrecognized_diagnostics_are_preserved(self):
        details = resource_details({
            "kind": "front_sprite", "warning": "Unown alternate letters use other species slots",
        })
        self.assertIn("未知图腾", details)
        details = resource_details({"kind": "back_sprite", "editable": False, "warning": "native diagnostic"})
        self.assertIn("可编辑　否", details)
        self.assertIn("native diagnostic", details)

    def test_cry_details_distinguish_species_from_audio_slot_and_resolve_references(self):
        names = {25: "皮卡丘（内部编号 25）", 26: "雷丘（内部编号 26）"}
        details = cry_details({
            "species": 25, "cry_id": 24, "reverse": True, "sample_rate": 10512,
            "encoding": "M4A BDPCM", "shared_species": [26, 999], "editable": False,
            "mapping_offset": None, "reverse_dispatch_valid": False, "imported": True,
            "source_species": 25, "source_sample_width": 2,
        }, lambda identifier: names.get(identifier, f"内部编号 {identifier}"))
        self.assertIn("宝可梦　皮卡丘（内部编号 25）", details)
        self.assertIn("叫声槽位编号　24", details)
        self.assertIn("读取的音色表　反向（离线）", details)
        self.assertIn("采样率　10,512 Hz", details)
        self.assertIn("共用此槽位的其他宝可梦（2 只）\n雷丘（内部编号 26）、内部编号 999", details)
        self.assertIn("叫声映射　直接取宝可梦内部编号减一", details)
        self.assertIn("游戏内反向播放入口校验　未通过", details)
        self.assertIn("导入时绑定的宝可梦　皮卡丘（内部编号 25）", details)
