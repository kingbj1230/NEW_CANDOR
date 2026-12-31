const fs=require('node:fs'), vm=require('node:vm'), assert=require('node:assert/strict');
const rows=[
 ...Array.from({length:300},(_,i)=>({candidate_election_id:'a'+i,election_type:'국회의원'})),
 ...Array.from({length:21},(_,i)=>({candidate_election_id:'p'+i,election_type:'대통령'}))
];
const requests=[], cache=new Map();
let failAt=-1, inconsistent=false;
const context={URL,Date,Map,Set,Number,encodeURIComponent,window:{APP_CONTEXT:{isAdmin:false,overviewVisibility:'public:국회의원,대통령'}},
 sessionStorage:{getItem:k=>cache.get(k)||null,setItem:(k,v)=>cache.set(k,v)},
 fetch:async path=>{
  const url=new URL(path,'https://example.invalid'),scope=url.searchParams.get('election_type')||'',offset=Number(url.searchParams.get('offset')),limit=Number(url.searchParams.get('limit'));
  requests.push([scope,offset,limit]);
  let visible=context.window.APP_CONTEXT.overviewVisibility==='public'?rows.filter(r=>r.election_type==='대통령'):rows;
  visible=visible.filter(r=>!scope||r.election_type===scope);
  return {ok:offset!==failAt,json:async()=>({rows:visible.slice(offset,offset+limit),total:visible.length+(inconsistent&&offset>0?1:0),offset,limit})};
 }};
vm.createContext(context);vm.runInContext(fs.readFileSync('static/js/progress-overview-data.js','utf8'),context);
const api=context.window.CandoraOverview;
(async()=>{
 const pres=await api.fetchAll('대통령 선거');assert.equal(pres.total,21);
 const assembly=await api.fetchAll('국회의원');assert.equal(assembly.total,300);assert.equal(assembly.rows.length,300);
 const all=await api.fetchAll('');assert.equal(all.total,321);assert.equal(all.rows.length,321);
 assert.deepEqual(requests,[['대통령',0,200],['국회의원',0,200],['국회의원',200,200],['',0,500]]);
 assert.equal(api.read('대통령').rows.length,21);assert.equal(api.read('국회의원').rows.length,300);assert.equal(api.read('').rows.length,321);
 context.window.APP_CONTEXT={isAdmin:false,overviewVisibility:'public'};
 assert.equal(api.read('국회의원'),null);assert.equal(api.read(''),null);assert.equal((await api.fetchAll('국회의원')).total,0);
 context.window.APP_CONTEXT={isAdmin:true,overviewVisibility:'admin'};
 assert.equal(api.read('국회의원'),null);
 failAt=200;await assert.rejects(api.fetchAll('국회의원'));assert.equal(api.read('국회의원'),null);
 failAt=-1;inconsistent=true;await assert.rejects(api.fetchAll('국회의원'));assert.equal(api.read('국회의원'),null);
 inconsistent=false;await Promise.all([api.fetchAll('국회의원'),api.fetchAll('국회의원')]);assert.equal(api.read('국회의원').rows.length,300);
 assert.equal(api.read('all'),null);
 rows.push(...Array.from({length:1178},(_,i)=>({candidate_election_id:'local'+i,election_type:'지방선거'})));
 const before=requests.length;
 assert.equal((await api.fetchAll('')).total,1499);
 assert.deepEqual(requests.slice(before),[['',0,500],['',500,500],['',1000,500]]);
 console.log('complete pages, filter/role/switch separation, no partial cache, in-flight dedupe passed');
})().catch(err=>{console.error(err);process.exitCode=1;});
