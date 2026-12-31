from pathlib import Path
import re
import unittest
ROOT=Path(__file__).resolve().parents[1]
class CompactFooterTests(unittest.TestCase):
    def test_only_necessary_links_and_feedback(self):
        layout=(ROOT/'templates/layout.html').read_text()
        footer=re.search(r'<footer class="site-footer v3-footer compact-footer">(.*?)</footer>',layout,re.S).group(1)
        for name in ('about','privacy','terms','contact'):
            self.assertIn(f'pages/{name}.html',footer)
        self.assertEqual(footer.count('data-feedback-open'),1)
        self.assertIn('href="/methodology"',footer)
        self.assertIn('참고 지표이며 공식 판정이 아닙니다',footer)
        for text in ('둘러보기','데이터 출처</h4>','href="/scorecard"','href="/compare"','통계청 SGIS','class="foot-col"'):
            self.assertNotIn(text,footer)
    def test_map_credits_and_methodology_remain(self):
        for name in ('index','methodology'):
            text=(ROOT/'templates'/f'{name}.html').read_text()
            for credit in ('통계청 SGIS','CC BY 4.0','@82chart/map-kr'):
                self.assertIn(credit,text)
