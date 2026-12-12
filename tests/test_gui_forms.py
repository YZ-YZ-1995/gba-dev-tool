from types import SimpleNamespace
from unittest import TestCase

from gba_tool.adapters import encode_text
from gba_tool.gui_forms import EVO_ROW, FormIndex, known_form_kind


class FormIndexTests(TestCase):
    def test_current_evolution_edges_distinguish_both_mega_branches_and_gigantamax(self):
        count = 1400
        data = bytearray(count * 40 + 4 * 44)

        def edge(source, slot, method, param, target):
            EVO_ROW.pack_into(data, source * 40 + slot * 8, method, 0, param, target, 0)

        edge(6, 0, 0xFB, 1, 903)
        edge(6, 1, 0xFB, 2, 904)
        edge(6, 2, 0xFB, 3, 252)
        edge(252, 0, 0xFF, 0, 6)
        edge(26, 0, 0xFB, 1, 1320)
        edge(26, 1, 0xFB, 2, 1321)
        edge(26, 2, 0xFB, 2, 26)
        edge(1, 0, 4, 16, 2)  # A usual evolution belongs to a different family.
        edge(1, 1, 0xFB, 2, 2)  # Ignore obsolete targets repurposed for another Pokémon.
        for ident, name in enumerate(("？", "喷火龙石X", "喷火龙石Y", "许愿星块")):
            at = count * 40 + ident * 44
            data[at:at + 14] = encode_text(name, 14)
        adapter = SimpleNamespace(
            tables={"evolutions": {"offset": 0, "stride": 40, "count": count},
                    "items": {"offset": count * 40, "stride": 44, "count": 4}},
            rom=SimpleNamespace(read=lambda offset, size: bytes(data[offset:offset + size])),
        )
        records = {
            ident: {"name": name, "national_dex": dex}
            for ident, name, dex in (
                (1, "妙蛙种子", 1), (2, "妙蛙草", 2),
                (6, "喷火龙", 6), (252, "喷火龙", 6), (903, "喷火龙", 6), (904, "喷火龙", 6),
                (26, "雷丘", 26), (858, "雷丘", 26), (1320, "雷丘", 0), (1321, "雷丘", 0),
            )
        }
        forms = FormIndex(adapter, records)
        self.assertEqual({form.species: form.kind for form in forms.family(252)},
                         {6: "常规形态", 252: "超极巨化", 903: "超级进化 X", 904: "超级进化 Y"})
        self.assertEqual({form.species: form.kind for form in forms.family(1321)},
                         {26: "常规形态", 858: "阿罗拉的样子", 1320: "超级进化 X", 1321: "超级进化 Y"})
        self.assertIn("阿罗拉的样子 · 雷丘 [物种编号 858]", {form.label for form in forms.family(26)})
        self.assertEqual([form.species for form in forms.family(1)], [1])
        self.assertEqual(forms.family(0), ())

    def test_named_forms_require_their_verified_national_dex_row(self):
        self.assertEqual(known_form_kind(891, {"national_dex": 902}), "雄性")
        self.assertEqual(known_form_kind(892, {"national_dex": 902}), "雌性")
        self.assertEqual(known_form_kind(890, {"national_dex": 493}), "妖精属性形态")
        self.assertEqual(known_form_kind(890, {"national_dex": 902}), "")

    def test_verified_dex_aliases_do_not_turn_unrelated_species_into_forms(self):
        records = {identifier: {"name": name, "national_dex": dex} for identifier, name, dex in (
            (25, "皮卡丘", 25), (990, "化石雷鸟", 25), (994, "换装皮卡丘", 25),
            (639, "萌芽鹿", 586), (1062, "狃拉", 586),
            (1098, "蕾冠王", 898), (1099, "白马王", 898),
        )}
        forms = FormIndex(SimpleNamespace(tables={}), records)
        self.assertEqual([form.species for form in forms.family(25)], [25, 994])
        self.assertEqual([form.species for form in forms.family(990)], [990])
        self.assertEqual([form.species for form in forms.family(639)], [639])
        self.assertEqual([form.species for form in forms.family(1098)], [1098, 1099])
        self.assertEqual(records[990]["national_dex"], 25)
