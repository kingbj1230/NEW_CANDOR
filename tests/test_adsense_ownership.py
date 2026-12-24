import pathlib, unittest
ROOT = pathlib.Path(__file__).resolve().parents[1]
SNIPPET = "adsbygoogle.js?client=ca-pub-3089186928715025"
class AdSenseOwnershipTest(unittest.TestCase):
    def test_snippet_in_layout_and_static_pages(self):
        for rel in ["templates/layout.html","static/pages/about.html","static/pages/contact.html","static/pages/privacy.html","static/pages/terms.html"]:
            text=(ROOT/rel).read_text(encoding="utf-8")
            self.assertIn(SNIPPET,text,rel)
            self.assertLess(text.index(SNIPPET),text.index("</head>"),rel)
    def test_ads_txt_record(self):
        text=(ROOT/"routes/pages.py").read_text(encoding="utf-8")
        self.assertIn("google.com, pub-3089186928715025, DIRECT, f08c47fec0942fa0",text)
if __name__=="__main__":
    unittest.main()
