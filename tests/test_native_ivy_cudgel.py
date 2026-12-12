"""Persistent base-form Ivy Cudgel mapping and its pinned source."""
import unittest
from gba_tool import gen9, native_gen9_moves as native


class IvyCudgelMappingTest(unittest.TestCase):
    def test_pinned_mapping_and_rejection(self):
        row = next(r for r in gen9.load_pack()['moves'] if r['key'] == 'ivy_cudgel')
        spec = native.specification(row)
        self.assertEqual(spec['effect_template'], 163)
        self.assertIn('base_form_grass_type', spec['native_effects'])
        # The mask type is resolved at battle runtime, so the limitation text
        # records where the type comes from rather than an unimplemented change.
        self.assertTrue(any('面具属性' in x for x in spec['effect_limitations']))
        for field, value in (('reference_effect', 'EFFECT_HIT'), ('target', 'TARGET_BOTH'),
                             ('type_name', 'FIRE'), ('category_name', 'SPECIAL')):
            with self.subTest(field=field):
                self.assertIsNone(native.specification(dict(row, **{field: value})))
        fields = dict(row['fields'], power=99)
        self.assertIsNone(native.specification(dict(row, fields=fields)))
        self.assertEqual(native.MAPPINGS['ivy_cudgel'][2]['flags'], 0x72)
        self.assertIsNone(native.MAPPINGS['ivy_cudgel'][4])


if __name__ == '__main__':
    unittest.main()
