import os,re
from pathlib import Path
from unittest.mock import patch
os.environ.setdefault('FLASK_ENV','development')
os.environ.setdefault('FLASK_SECRET_KEY','test-secret')
os.environ.setdefault('SUPABASE_SERVICE_ROLE_KEY','test-service-role-key')
import app as app_module
ROOT=Path(__file__).resolve().parents[1]

def test_four_core_navigation_entries_and_account_controls():
    html=app_module.app.test_client().get('/').get_data(as_text=True)
    nav=re.search(r'<nav class="topnav"[^>]*>(.*?)</nav>',html,re.S).group(1)
    assert re.findall(r'href="([^"]+)"',nav)==['/','/scorecard','/compare','/methodology']
    for x in ('btnOpenLogin','authModalBackdrop','btnAdminRegister','overlayEval','secFeatured','secChart','secRegion','secFeed','criteriaBand'):
        assert x in html
    for x in ('homeTopics','secTrust','homeCurrentPresident','home-hero-links'):
        assert x not in html

def test_legacy_public_indexes_redirect_without_query_forwarding():
    client=app_module.app.test_client()
    for path,to in [('/promises','/scorecard'),('/progress','/scorecard'),('/politicians','/'),('/elections','/'),('/hall-of-fame','/')]:
        result=client.get(path+'?next=https://elsewhere.invalid')
        assert result.status_code==302, (path,result.status_code)
        assert result.headers['Location']==to

def test_new_public_evidence_template_is_read_only_and_escapes_values():
    candidate='aa39482d-8231-4523-841c-952e83fdc559'
    app_module._api_cache.clear()
    sections=[{'candidate_election_id':'7','election_title':'제21대','pledge_count':1,'pledges':[{'id':'p1','title':'<script>alert(1)</script>'}]}]
    with patch('routes.candidate._build_politician_ssr_data',return_value={'sections':sections,'hidden':False}), patch.object(app_module,'_supabase_request',return_value=[{'id':candidate,'name':'테스트'}]):
        resp=app_module.app.test_client().get('/politicians/'+candidate+'?ce=7')
    assert resp.status_code==200
    text=resp.get_data(as_text=True)
    assert 'v32-evidence-wrap' in text and 'politicianDetail.js' not in text
    assert '&lt;script&gt;alert(1)&lt;/script&gt;' in text and '<script>alert(1)</script>' not in text
    assert '/promises/p1' in text

def test_scorecard_native_accordion_uses_public_read_api():
    js=(ROOT/'static/js/v3-scorecard.js').read_text()
    assert 'details class="pledge" data-v32-pledge' in js
    assert 'apiGet("/api/promises/" + encodeURIComponent(pledgeId) + "?history=latest")' in js
    assert 'bindEvidence(listEl)' in js and 'evidenceLeaves(goals, [], [])' in js
    # v3 원복: 평가된 잎 노드만 leaf 카드(점수 배지·이유 3줄 접기·평가일·출처)로 보여준다
    assert 'leaf-score' in js and 'leaf-why' in js and 'leaf-source' not in js
    assert 'node && node.progress_sources' in js
    assert 'history=latest' in js
