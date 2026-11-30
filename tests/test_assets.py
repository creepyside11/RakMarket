import re
import unittest
from pathlib import Path
from xml.etree import ElementTree
from rakmarket.release import RELEASE, mini_app_url

WEB=Path(__file__).resolve().parent.parent/"web"

class AssetTest(unittest.TestCase):
    def test_release_matches_web_and_bot(self):
        html=(WEB/"index.html").read_text()
        self.assertIn(f'name="rakmarket-release" content="{RELEASE}"',html)
        self.assertIn("style.css?v="+RELEASE,html)
        self.assertIn("app.js?v="+RELEASE,html)
        self.assertIn("v="+RELEASE,mini_app_url("https://rakmarket.bothost.tech","wallet"))
        self.assertIn("page=wallet",mini_app_url("https://rakmarket.bothost.tech","wallet"))

    def test_eighteen_original_backgrounds(self):
        for page in ("market","sell","orders","wallet","profile","admin","seller","reviews","listing","topup","secure","support","servers","search","levels","history","avatar","feedback"):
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
        self.assertTrue({"box","account","check","crypto","plus","refresh","star","edit"}<=ids)
        self.assertIn('class="brand-avatar"',html)
        self.assertIn('class="brand-market"',html)
        self.assertNotIn("BLACK RUSSIA MARKET",html)
        self.assertIn('id="profile-reviews"',html)
        self.assertIn('id="server-select"',html)
        self.assertIn('id="catalog-server"',html)
