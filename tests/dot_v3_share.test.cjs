const assert = require('node:assert/strict');
const fs = require('fs');
const vm = require('vm');
let source = fs.readFileSync('static/js/v3-scorecard.js', 'utf8');
source = source.replace('if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);', 'globalThis.testAPI = {buildModel, model, compareState, renderShare, saveSharePng, loadSelectedEvaluationDates, updateCompareShare, compareSummaryText}; if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);');
let recorded = [], downloaded = [], canvas, stage = {};
const ctx = {
  createLinearGradient(){ return {addColorStop(){}}; },
  fillRect(){}, beginPath(){}, moveTo(){}, lineTo(){}, stroke(){},
  fillText(text, x, y){recorded.push({text, x, y, size: Number((this.font.match(/(\d+)px/)||[])[1]) || 0});}
};
const document = {
  readyState:'loading', addEventListener(){}, getElementById(id){return id==='shareStage'?stage:null;},
  querySelectorAll(){return [];}, body:{appendChild(){},removeChild(){}},
  createElement(kind){
    if(kind==='canvas') return canvas={getContext(){return ctx;},toDataURL(){return 'data:image/png;base64,test';}};
    return {click(){downloaded.push(this.download);}};
  }
};
let requests = [];
const fetch = (url) => new Promise((resolve,reject) => requests.push({url,resolve,reject}));
const context = {document, fetch, setTimeout, clearTimeout, AbortController,window:{location:{origin:'https://example.test'},CandoraV3:{todayKstDate(){return '2026-12-31';}}}};
vm.createContext(context);vm.runInContext(fs.readFileSync('static/js/v3-term-status.js','utf8'),context);vm.runInContext(source,context);
const api=context.testAPI;
api.buildModel({rows:[
  {candidate_election_id:'a',candidate_id:'1',candidate_name:'가나다',election_title:'제21대 대통령 선거',election_date:'2025-06-03',avg_progress:3.5,evaluated_count:8,target_count:10,result:'당선',latest_evaluation_date:'2026-12-20',term_end:'2030-06-03'},
  {candidate_election_id:'b',candidate_id:'2',candidate_name:'라마바',election_title:'제20대 대통령 선거',election_date:'2022-03-09',avg_progress:0,evaluated_count:10,target_count:10,result:'당선',term_end:'2025-04-04'}
]}, {promises:[]});
api.compareState.a='a';api.compareState.b='b';
for(const shape of ['square','story']){
  recorded=[];api.compareState.shape=shape;
  api.renderShare(api.model.byCe.a,api.model.byCe.b);
  assert.match(stage.innerHTML,/임기 중 · 평가 8\/10개/);
  assert.match(stage.innerHTML,/종료 임기 · 평가 10\/10개/);
  assert.match(stage.innerHTML,/2026-12-31/);
  assert.match(stage.innerHTML,/최근 평가일 2026-12-20/);
  assert.match(stage.innerHTML,/최근 평가일 확인 불가/);
  api.saveSharePng();
  assert.equal(canvas.width,1080);assert.equal(canvas.height,shape==='square'?1080:1350);
  assert(recorded.some(x=>x.text==='임기 상태'));
  assert(recorded.some(x=>x.text==='최근 평가일 2026-12-20'));
  assert(recorded.some(x=>x.text==='최근 평가일 확인 불가'));
  assert(recorded.some(x=>x.text==='평가 8/10개 항목'));
  for(const row of recorded.filter(x=>x.y<canvas.height-110)){
    assert(row.y+row.size<=canvas.height-110,`row overlaps footer: ${JSON.stringify(row)}`);
  }
}
assert.equal(downloaded.length,2);

api.buildModel({rows:[{candidate_election_id:"new",candidate_id:"3",election_title:"제22대 대통령 선거",election_date:"2030-01-01",result:"당선",evaluated_count:0,target_count:10,avg_progress:null}, {candidate_election_id:"old",candidate_id:"2",election_title:"제21대 대통령 선거",election_date:"2025-01-01",result:"당선",evaluated_count:10,target_count:10,avg_progress:0,term_end:"2026-12-30"}]},{promises:[]});
assert.equal(api.model.byCe.new,undefined);assert.equal(api.model.byCe.old.statusLabel,"종료 임기");

const label=context.window.CandoraTermStatus.endedScoreLabel;const end='2026-12-30',today='2026-12-31';
for(const [score,expected] of [[5,'완료'],[4.5,'상당 이행'],[3.5,'상당 이행'],[3.49,'부분 이행'],[3,'부분 이행'],[1.5,'부분 이행'],[1.49,'미미·미이행'],[1,'미미·미이행'],[0,'미미·미이행']])assert.equal(label(score,true,end,today),expected);
assert.equal(label(null,false,end,today),'미평가');assert.equal(label(0,false,end,today),'미평가');assert.equal(label(0,true,'2026-12-31',today),'');assert.equal(label(0,true,'2027-01-01',today),'');assert.equal(label(0,true,null,today),'');assert.equal(label(5,true,'2026-02-30',today),'');


async function testLazyDates(){
  const row=(ce,score,date)=>({candidate_election_id:ce,candidate_id:ce,candidate_name:ce,
    election_title:"제21대 대통령 선거",election_date:"2025-06-03",
    avg_progress:score,evaluated_count:3,target_count:4,result:"당선",latest_evaluation_date:date});
  api.buildModel({rows:[row('1',2),row('2',4),row('3',5,'2026-12-01')]},{promises:[]});
  const t=api.model.byCe;
  api.compareState.a='1'; api.compareState.b='2';
  const pending=api.loadSelectedEvaluationDates([t['1'],t['2']],api.updateCompareShare);
  await api.loadSelectedEvaluationDates([t['1'],t['2']]);
  assert.equal(requests.length,1);
  assert.equal(requests[0].url,'/api/progress-evaluation-dates?ce=1&ce=2');
  api.updateCompareShare();
  assert.match(stage.innerHTML,/최근 평가일 확인 중/);
  const before=downloaded.length;
  api.saveSharePng();
  assert.equal(downloaded.length,before);
  // Swap selection while the original request is in flight. The result must
  // not put the old left term date into the new left term.
  api.compareState.a='3';
  api.updateCompareShare();
  requests[0].resolve({ok:true,json:()=>Promise.resolve({rows:[
    {candidate_election_id:'1',target_count:4,evaluated_count:3,avg_progress:2,latest_evaluation_date:'2026-01-05'},
    {candidate_election_id:'2',target_count:4,evaluated_count:3,avg_progress:4,latest_evaluation_date:'2026-02-05'}
  ]})});
  await pending;
  assert.match(stage.innerHTML,/최근 평가일 2026-12-01/);
  assert.match(stage.innerHTML,/최근 평가일 2026-02-05/);
  assert.doesNotMatch(stage.innerHTML,/2026-01-05/);
  assert.match(api.compareSummaryText(t['3'],t['2']),/조회일 2026-12-31/);
  api.saveSharePng();
  assert(recorded.some(x=>x.text==='최근 평가일 2026-02-05'));
  assert.equal(downloaded.length,before+1);
  await api.loadSelectedEvaluationDates([t['1'],t['2'],t['3']]);
  assert.equal(requests.length,1);

  api.buildModel({rows:[row('4',2),row('5',4)]},{promises:[]});
  const current=api.model.byCe;
  const mismatch=api.loadSelectedEvaluationDates([current['4'],current['5']]);
  requests[1].resolve({ok:true,json:()=>Promise.resolve({rows:[
    {candidate_election_id:'4',target_count:4,evaluated_count:3,avg_progress:3,latest_evaluation_date:'2026-12-29'},
    {candidate_election_id:'5',target_count:10,evaluated_count:3,avg_progress:4,latest_evaluation_date:'2026-12-30'}
  ]})});
  await mismatch;
  api.compareState.a='4';api.compareState.b='5';api.updateCompareShare();
  assert.match(stage.innerHTML,/최근 평가일 확인 불가/);
  assert.doesNotMatch(stage.innerHTML,/2026-12-29|2026-12-30/);

  api.buildModel({rows:[row('6',2)]},{promises:[]});
  const failure=api.loadSelectedEvaluationDates([api.model.byCe['6']]);
  requests[2].reject(new Error('network'));
  await failure;
  assert.equal(api.model.byCe['6'].dateState,'done');
  assert.equal(api.model.byCe['6'].latestEvaluationDate,'');
}
testLazyDates().catch(e=>{console.error(e);process.exitCode=1;});
