import re
import unittest
from pathlib import Path
from xml.etree import ElementTree

WEB=Path(__file__).resolve().parent.parent/"web"

class AssetTest(unittest.TestCase):
    def test_six_original_section_backgrounds(self):
        for page in ("market","sell","orders","wallet","profile","admin"):
            file=WEB/"backgrounds"/(page+".webp")
            self.assertTrue(file.is_file(),file)
            self.assertEqual(file.read_bytes()[8:12],b"WEBP")
            self.assertGreater(file.stat().st_size,5000)
            self.assertIn("backgrounds/"+page+".webp",(WEB/"style.css").read_text())

    def test_icons_resolve(self):
        tree=ElementTree.parse(WEB/"icons.svg")
        ids={item.attrib["id"] for item in tree.iter() if "id" in item.attrib}
        html=(WEB/"index.html").read_text()
        refs=set(re.findall(r'icons\.svg#([a-z]+)',html))
        self.assertGreaterEqual(len(refs),12)
        self.assertTrue(refs<=ids,refs-ids)
        self.assertTrue({"box","account","check","crypto","plus","refresh"}<=ids)
        self.assertIn('class="brand-avatar"',html)
        self.assertIn('class="brand-market"',html)
