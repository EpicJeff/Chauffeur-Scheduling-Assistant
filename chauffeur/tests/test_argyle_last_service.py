import copy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from harness import check
from services import argyle_look as looks
from argyle_look_helpers import LookFixture, images

class LastTests(LookFixture, unittest.TestCase):
    def test_damaged_set(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(looks, 'root', lambda: Path(tmp)):
            k=looks.key({})
            looks.save_pictures(k, images())
            victim=looks.picture_path(k,'idle_light'); victim.write_bytes(b'')
            self.assertFalse(looks.pictures(k))
            looks.save_pictures(k, images()); self.assertGreater(victim.stat().st_size,0)
    def test_unknown_fields(self):
        for field in ('eye_color','body_color','unknown'):
            with self.subTest(field=field), self.assertRaises(ValueError):
                looks.merge(looks.DEFAULT,{field:'#abcdef'})
    def test_colour_words(self):
        for field in ('tint','iris','hat_color','glasses_color','scarf_color'):
            before=looks.merge(looks.DEFAULT,{'hat':'crown','glasses':'round','scarf':'bandana'})
            after=looks.merge(before,{field:'#123456'})
            self.assertNotIn('#',looks.change_description(before,after))
            self.assertNotIn('#',looks.description(after))

    def test_catalogue_grammar(self):
        for field in looks.PARTS:
            for ident in looks.choices(field):
                with self.subTest(field=field, ident=ident):
                    after=looks.merge(looks.DEFAULT,{field:ident})
                    phrase=looks.part_phrase(field,after[field])
                    plural=field=='glasses' or ident=='headphones'
                    self.assertEqual(phrase.startswith(('a ','an ')),not plural)
                    self.assertIn('now wears '+phrase+'.',looks.change_description(looks.DEFAULT,after))
                    self.assertIn(phrase,looks.description(after))
        for finish in looks.choices('finish'):
            before=looks.merge(looks.DEFAULT,{'finish':'milky' if finish=='clear' else 'clear'})
            after=looks.merge(before,{'finish':finish})
            self.assertIn('now has '+looks.finish_phrase(finish)+'.',looks.change_description(before,after))
        for eyes in looks.choices('eyes'):
            before=looks.merge(looks.DEFAULT,{'eyes':'almond' if eyes=='round' else 'round'})
            after=looks.merge(before,{'eyes':eyes})
            self.assertIn('now has '+eyes+' eyes.',looks.change_description(before,after))

    def test_body_colour_article(self):
        for row in looks.CATALOGUE['tints']:
            tint=row['label'].lower()
            article='an ' if tint[0] in 'aeiou' else 'a '
            self.assertIn('with '+article+tint+' ',looks.description(looks.merge(looks.DEFAULT,{'tint':row['id']})))

if __name__=='__main__': unittest.main()
