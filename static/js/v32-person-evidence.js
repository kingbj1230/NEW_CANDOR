/* Native v3.2 evidence fallback for old shared person URLs. Read-only. */
(function () {
  "use strict";
  const shell=document.querySelector('[data-v32-person]'), pending=document.getElementById('v32PersonPending'), container=document.getElementById('v32PersonSections');
  if (!shell || !pending || !container) return;
  const id=shell.dataset.v32Person;
  if (!/^[0-9a-f-]{36}$/i.test(id)) return;
  const esc=v=>String(v??'').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;').replace(/'/g,'&#39;');
  const ce=new URLSearchParams(location.search).get('ce');
  fetch('/api/politicians/'+encodeURIComponent(id)+'?view=initial', {credentials:'same-origin',headers:{Accept:'application/json'}}).then(r=>{if(!r.ok)throw Error('lookup failed');return r.json()}).then(p=>{
    const sections=Array.isArray(p.election_sections)?p.election_sections:[];
    if(!sections.length){pending.textContent='등록된 선거·공약 자료가 없습니다.';return;}
    container.innerHTML=sections.map((e,i)=>{const pledges=Array.isArray(e.pledges)?e.pledges:[]; const a=e.election||{};return '<details class="pledge" '+((ce?String(e.candidate_election_id)===ce:i===0)?'open':'')+'><summary class="pl-sum"><span class="pl-main"><span class="pl-title">'+esc(a.title||'선거 정보')+'</span><span class="pl-meta">'+esc(e.party||'')+' · '+esc(e.result||'')+' · 공약 '+esc(e.pledge_count||pledges.length)+'건</span></span><span class="pl-caret" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="m6 9 6 6 6-6"/></svg></span></summary><div class="v32-pledge-evidence">'+(pledges.length?pledges.map(x=>'<a class="leaf v32-leaf-link" href="/promises/'+encodeURIComponent(String(x.id||''))+'"><span class="leaf-title">'+esc(x.title||'공약')+'</span><span class="leaf-go" aria-hidden="true">→</span></a>').join(''):'<p class="empty-note">등록된 공약 자료가 없습니다.</p>')+'</div></details>';}).join('');
  }).catch(()=>{pending.textContent='자료 조회에 실패했습니다. 잠시 후 다시 확인해 주세요.';});
})();
