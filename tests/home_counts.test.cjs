const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');

const source = fs.readFileSync('static/js/home.js', 'utf8');
const template = fs.readFileSync('templates/index.html', 'utf8');
assert.match(template, /평가된 대통령 당선인 · <span data-metric-sub="terms">/);
assert.match(template, /국회의원 <span>정원 300석<\/span>/);
assert.match(template, /지도와 목록의 인원 수는 공개된 당선인만 집계합니다/);

// 12 scored people/15 scored terms, 14 winning people/21 winning terms.
// One partial evaluation and one actual 0 score must still be ranked.
// Unscored terms and a loser with scores must not change the metrics.
function term(person, number, score, result = '당선') {
  return {
    candidate_id: 'person-' + person,
    candidate_name: '인물 ' + person,
    candidate_election_id: 'ce-' + person + '-' + number,
    election_id: 'election-' + number,
    election_type: '대통령',
    election_title: '제' + number + '대 대통령 선거',
    election_date: (1900 + number) + '-01-01',
    result,
    evaluated_count: score === null ? 0 : 2,
    target_count: score === null ? 0 : 5,
    avg_progress: score,
  };
}
const winners = Array.from({length: 12}, (_, i) => term(i + 1, i + 1, i === 11 ? 0 : 4 - i * 0.1));
winners.push(term(1, 13, 3), term(2, 14, 3), term(3, 15, 3));
winners.push(term(1, 16, null), term(2, 17, null), term(3, 18, null), term(4, 19, null), term(13, 20, null), term(14, 21, null));
const losers = Array.from({length: 66}, (_, i) => term('loser-' + i, i % 21 + 1, i === 0 ? 5 : null, '낙선'));
const allRows = [...winners, ...losers];
const assembly = [
  {candidate_id: 'a', candidate_name: '의원 A', candidate_election_id: 'a1', election_id: 'asm-1', election_type: '국회의원', result: '당선', district: '서울 종로', party: '정당 A'},
  {candidate_id: 'b', candidate_name: '의원 B', candidate_election_id: 'b1', election_id: 'asm-1', election_type: '국회의원', result: '당선', district: '경기 수원', party: '정당 B'},
  {candidate_id: 'c', candidate_name: '후보 C', candidate_election_id: 'c1', election_id: 'asm-1', election_type: '국회의원', result: '낙선'},
];

function element() {
  return {innerHTML: '', textContent: '', hidden: false, attrs: {}, listeners: {},
    addEventListener(type, listener) { this.listeners[type] = listener; },
    getAttribute(key) { return this.attrs[key] ?? null; },
    setAttribute(key, value) { this.attrs[key] = value; },
    classList: {toggle() {}},
  };
}
async function loadHome(rows, total = rows.length, assemblyRows = []) {
  const ids = Object.fromEntries(['homeMetrics','chartCard','chartSort','tabPres','tabAsm','mapLegend','asmSummary','asmMemberGrid','asmChartCard','asmEmptyNote','resCount'].map(id => [id, element()]));
  const metrics = Object.fromEntries(['elections','persons','promises','evaluated','politicians'].map(key => [key, element()]));
  const subs = Object.fromEntries(['terms','target','evaluatedRatio'].map(key => [key, element()]));
  const tabs = ['pres','asm'].map(key => {const node=element();node.attrs['data-v3-tab']=key;return node;});
  const events = {};
  const document = {
    readyState:'complete',
    getElementById(id) { return ids[id] ?? null; },
    querySelector(selector) {
      const metric = selector.match(/^\[data-metric="(.+)"\]$/);
      if (metric) return metrics[metric[1]];
      const sub = selector.match(/^\[data-metric-sub="(.+)"\]$/);
      if (sub) return subs[sub[1]];
      return null;
    },
    querySelectorAll(selector) { return selector === '[data-v3-tab]' ? tabs : []; },
    addEventListener(type, listener) { events[type] = listener; },
  };
  const overview = {
    read: () => null,
    fetchAll: async scope => scope === '대통령' ? {rows,total} : {rows:assemblyRows,total:assemblyRows.length},
  };
  const context = {document,window:{CandoraOverview:overview},Date,URL,encodeURIComponent,
    sessionStorage:{getItem:()=>null,setItem:()=>{}},
    fetch:async path=>({ok:true,json:async()=>path.startsWith('/api/politicians') ? {politicians:[]} :
      path.startsWith('/api/promises') ? {promises:[],total:0} : {items:[]}}),
  };
  vm.createContext(context);
  vm.runInContext(source,context);
  await new Promise(resolve=>setImmediate(resolve));
  return {ids,metrics,subs,
    toggleChart() { events.click({target:{closest:selector=>selector==='[data-chart-more]'?{}:null}}); },
    async openAssembly() { tabs[1].listeners.click(); await new Promise(resolve=>setImmediate(resolve)); },
  };
}
const count = (html, klass) => (html.match(new RegExp('class="' + klass + '"','g')) || []).length;
(async() => {
  const page = await loadHome(allRows);
  assert.match(page.metrics.persons.innerHTML, /12<\/b><small>명/);
  assert.equal(page.subs.terms.textContent, '15');
  assert.equal(page.subs.evaluatedRatio.textContent, '30 / 75');
  assert.match(page.metrics.evaluated.innerHTML, /40<\/b><small>%/);
  let rank = page.ids.chartCard.innerHTML;
  assert.equal(count(rank,'rank-no num'),8);
  assert.equal(count(rank,'rank-val'),10);
  assert.match(rank,/공개된 대통령 당선인 14명 중 평가 점수가 있는 12명 · 미평가 2명\(순위 제외\)/);
  assert.match(rank,/평가 순위 12명 보기/);
  assert.match(rank,/\/politicians\/person-13\?ce=ce-13-20/);
  assert.doesNotMatch(rank,/모든 당선인의 세부 이행항목 평가가 완료/);
  page.toggleChart();
  rank = page.ids.chartCard.innerHTML;
  assert.equal(count(rank,'rank-no num'),12);
  assert.equal(count(rank,'rank-val'),14);
  assert.match(rank,/0%<\/b><small>0점/);
  assert.match(rank,/data-chart-more>접기/);
  page.toggleChart();
  assert.equal(count(page.ids.chartCard.innerHTML,'rank-no num'),8);

  // Visibility off: no assembly rows, no fabricated members.
  await page.openAssembly();
  assert.match(page.ids.asmSummary.innerHTML, /0명/);
  assert.match(page.ids.asmSummary.innerHTML, /공개된 당선인 기준/);
  assert.match(page.ids.mapLegend.innerHTML,/공개 국회의원 수/);
  assert.equal(page.ids.asmEmptyNote.hidden,false);
  assert.equal(count(page.ids.asmMemberGrid.innerHTML,'mcard'),0);

  // Visibility on: count only the published winners, not all candidacies.
  const open = await loadHome(allRows,allRows.length,assembly);
  await open.openAssembly();
  assert.match(open.ids.asmSummary.innerHTML,/2명/);
  assert.equal(count(open.ids.asmMemberGrid.innerHTML,'mcard'),2);
  assert.equal(open.ids.asmEmptyNote.hidden,true);

  // Small cohorts need no toggle and partial coverage must not claim a total.
  const small = await loadHome(winners.slice(0,2));
  assert.doesNotMatch(small.ids.chartCard.innerHTML,/data-chart-more/);
  const partial = await loadHome(winners.slice(0,2),87);
  assert.doesNotMatch(partial.ids.chartCard.innerHTML,/공개된 대통령 당선인/);
  assert.match(partial.ids.chartCard.innerHTML,/평가 점수가 있는 대통령 당선인 2명/);
  const noWinners = await loadHome(losers);
  assert.match(noWinners.metrics.persons.innerHTML,/0<\/b><small>명/);
  assert.equal(noWinners.subs.evaluatedRatio.textContent,'0 / 0');
  console.log('home metrics, rank toggle, partial/zero evaluation and public assembly counts passed');
})().catch(err=>{console.error(err);process.exitCode=1;});
