import re
import unittest
from pathlib import Path
from html.parser import HTMLParser
ROOT=Path(__file__).resolve().parents[1]
PAGES=('about','privacy','terms','contact')
class V32PolicyTests(unittest.TestCase):
    def test_same_navigation_and_canonical_links(self):
        for name in PAGES:
            page=(ROOT/'static/pages'/f'{name}.html').read_text()
            nav=re.search(r'<nav class="topnav"[^>]*>(.*?)</nav>',page,re.S).group(1)
            self.assertEqual(re.findall(r'href="([^"]+)"',nav),['/','/scorecard','/compare','/methodology'])
            self.assertIn('class="tabbar"',page)
            self.assertIn('class="v3-page policy-page"',page)
            self.assertEqual(page.count('aria-current="page"'),2)
            self.assertIn(f'<link rel="canonical" href="https://www.candora.kr/static/pages/{name}.html">',page)
            self.assertNotIn('ap-south-1',page)
            self.assertNotIn('G-L1MMND0FHG',page)
            self.assertIn('pagead/js/adsbygoogle.js?client=',page)
            self.assertNotIn('class="adsbygoogle"',page)
    def test_privacy_retains_material_disclosures(self):
        page=(ROOT/'static/pages/privacy.html').read_text()
        for item in ['수집','이용 목적','보관 기간','파기','국외 이전','Supabase','인도','Vercel','미국','Google LLC','개인정보 보호책임자','열람·정정·삭제·처리정지','adssettings.google.com','aboutads.info','partner-sites','candor.support@gmail.com','쿠키를 사용하지 않는 익명 방문 통계']:
            self.assertIn(item,page)
    def test_terms_and_about_keep_rights_and_criteria_links(self):
        about=(ROOT/'static/pages/about.html').read_text()
        terms=(ROOT/'static/pages/terms.html').read_text()
        self.assertIn('id="evaluation-criteria"',about)
        self.assertIn('href="/methodology"',about)
        self.assertIn('미평가',about)
        self.assertIn('본인 확인 절차',terms)
        self.assertIn('배제할 수 없는 법적 책임',terms)
        self.assertIn('공약 원문과 외부 자료의 권리는 각 권리자',terms)
