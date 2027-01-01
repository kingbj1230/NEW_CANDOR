import os
import unittest
from unittest.mock import patch

os.environ.setdefault('FLASK_ENV', 'development')
os.environ.setdefault('FLASK_SECRET_KEY', 'test-secret')
os.environ.setdefault('SUPABASE_SERVICE_ROLE_KEY', 'test-service-role-key')

import app as app_module

BASE = 'https://www.candora.kr'
ENV = {'GA4_ENABLED': '1', 'GA4_MEASUREMENT_ID': 'G-TEST123456'}


class Ga4ConsentTests(unittest.TestCase):
    def test_default_off_and_preview(self):
        client = app_module.app.test_client()
        with patch.dict(os.environ, {**ENV, 'GA4_ENABLED': '0'}):
            response = client.get('/', base_url=BASE)
            self.assertNotIn('data-ga-id', response.get_data(as_text=True))
            self.assertNotIn('googletagmanager.com', response.headers['Content-Security-Policy'])
        with patch.dict(os.environ, ENV):
            response = client.get('/', base_url='https://candora-preview.vercel.app')
            self.assertNotIn('data-ga-id', response.get_data(as_text=True))

    def test_only_allowlisted_clean_anonymous_html(self):
        client = app_module.app.test_client()
        with patch.dict(os.environ, ENV):
            for path in ['/', '/methodology']:
                response = client.get(path, base_url=BASE)
                self.assertEqual(response.status_code, 200)
                html = response.get_data(as_text=True)
                self.assertIn('data-ga-id="G-TEST123456"', html)
                self.assertIn('analytics-consent.js', html)
                self.assertNotIn('googletagmanager.com/gtag/js', html)
                self.assertIn('https://www.googletagmanager.com', response.headers['Content-Security-Policy'])
            for path in ['/?q=example', '/methodology?utm_source=x', '/login', '/compare?a=1&b=2', '/scorecard', '/promises', '/politicians', '/elections', '/static/pages/privacy.html']:
                response = client.get(path, base_url=BASE)
                self.assertNotIn('data-ga-id', response.get_data(as_text=True), path)
                self.assertNotIn('googletagmanager.com', response.headers['Content-Security-Policy'], path)
            self.assertIn('data-analytics-settings', client.get('/static/pages/privacy.html', base_url=BASE).get_data(as_text=True))

    def test_compact_footer_retains_withdrawal_route(self):
        client = app_module.app.test_client()
        with patch.dict(os.environ, ENV):
            html = client.get('/', base_url=BASE).get_data(as_text=True)
            footer = html.split('<footer class="site-footer v3-footer compact-footer">', 1)[1].split('</footer>', 1)[0]
            self.assertIn('href="/privacy#analytics-preferences"', footer)
            self.assertIn('data-feedback-open', footer)
            self.assertIn('href="/methodology"', footer)
            response = client.get('/privacy', base_url=BASE, follow_redirects=True)
            policy = response.get_data(as_text=True)
            self.assertIn('id="analytics-preferences"', policy)
            self.assertIn('data-analytics-choice="denied"', policy)
            self.assertNotIn('data-ga-id', policy)

    def test_authenticated_and_invalid_id_fail_closed(self):
        with patch.dict(os.environ, ENV):
            with app_module.app.test_request_context('/', base_url=BASE):
                app_module.session['user_id'] = 'fixture-user'
                self.assertEqual(app_module._ga4_measurement_id_for_request(), '')
        with patch.dict(os.environ, {**ENV, 'GA4_MEASUREMENT_ID': 'G-<script>'}):
            with app_module.app.test_request_context('/', base_url=BASE):
                self.assertEqual(app_module._ga4_measurement_id_for_request(), '')
