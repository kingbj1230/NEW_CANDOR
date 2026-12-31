const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const flush = () => new Promise(resolve => setImmediate(resolve));

function history(id, ce, party, result, type = "대통령") {
  return {election_id:id, candidate_election_id:ce,
    election_title:"제" + id + "대 " + type + " 선거",
    election_date:"1960-08-12", election_type:type, party, result};
}

const winner = history(4,81,"민주당","당선");
const loss = history(6,73,"신민당","낙선");
const yoon = {id:"yoon",name:"윤보선",party:"신민당",result:"낙선",
  election_title:loss.election_title,representative_election:winner,
  search_election_history:[loss, history(5,78,"민정당","낙선"), winner]};
const noPledges = [1,4,8,9,10,11];
const politicians = [yoon, ...Array.from({length:21},(_,i)=>{
  const h=history(i+1,100+i,"사례정당","당선");
  return {id:"p"+i,name:"사례"+i,representative_election:h,search_election_history:[h]};
})];
const promises = Array.from({length:21},(_,i)=>i+1).filter(x=>!noPledges.includes(x)).map(x=>({
  pledge_id:"pledge"+x, candidate_id:"p"+(x-1),promise_title:"공약 "+x,
  election_title:history(x,1).election_title, evaluated_count:0
}));

function searchFixture({scope="public", isAdmin=false, storage=new Map(), pols=politicians, cards=promises}={}) {
  const listeners={}, calls=[], form={addEventListener(k,fn){listeners["form:"+k]=fn},contains(){return true}};
  const input={value:"",addEventListener(k,fn){listeners["input:"+k]=fn},blur(){}};
  const box={hidden:true,innerHTML:"",querySelector(){
    const m=this.innerHTML.match(/class="site-search-item" href="([^"]+)"/);
    return m?{getAttribute(){return m[1].replace(/&amp;/g,"&")}}:null;
  }};
  const window={location:{href:"/"},APP_CONTEXT:{overviewVisibility:scope,isAdmin}};
  const ctx=vm.createContext({window,document:{
    getElementById(id){return {siteSearchForm:form,siteSearchInput:input,siteSearchResults:box}[id]},
    addEventListener(k,fn){listeners["document:"+k]=fn}
  }, sessionStorage:{getItem(k){return storage.get(k)||null},setItem(k,v){storage.set(k,v)}},
  fetch:async url=>{calls.push(url);return {ok:true,json:async()=>url.includes("politicians")?
    {politicians:pols}:{promises:cards}}},setTimeout(){return 1},clearTimeout(){}});
  vm.runInContext(fs.readFileSync("static/js/site-search.js","utf8"),ctx);
  return {box,window,calls,storage,async find(q,enter=false){
    input.value=q; listeners["input:focus"]();
    if(enter) listeners["form:submit"]({preventDefault(){}});
    await flush();
  }};
}

function electionFixture(rows, search, cached=false) {
  const buttons=[]; let scrolled=0; let calls=[];
  const intro={textContent:""};
  const msg={textContent:""};
  const list={innerHTML:"",querySelectorAll(){
    buttons.length=0;
    for(const m of this.innerHTML.matchAll(/<li class="elections-item" id="election-([^"]+)"><button[^>]+aria-expanded="(true|false)"/g)){
      const attrs=new Map([["aria-expanded",m[2]]]);
      buttons.push({id:m[1],nextElementSibling:{hidden:m[2]==="false"},
        addEventListener(_,fn){this.click=fn},setAttribute(k,v){attrs.set(k,v)},
        getAttribute(k){return attrs.get(k)}});
    }
    return buttons;
  },querySelector(){return this.innerHTML?{}:null}};
  const window={location:{search},CandoraOverview:{
    read(scope){calls.push(["read",scope]);return cached?{rows,isFresh:true}:null;},
    async fetchAll(scope){calls.push(["fetch",scope]);return {rows};}
  }};
  const document={getElementById(id){
    if(id==="electionsList")return list;
    if(id==="electionsMessage")return msg;
    if(id==="electionsIntro")return intro;
    return buttons.some(b=>"election-"+b.id===id)?{scrollIntoView(){scrolled++;}}:null;
  }};
  vm.runInNewContext(fs.readFileSync("static/js/elections.js","utf8"),{window,document,URLSearchParams});
  return {list,msg,buttons,calls,get scrolled(){return scrolled;}};
}

(async()=>{
  const s=searchFixture();
  assert.equal(s.calls.length,0); // lazy, no page-load prefetch
  await s.find("윤보선",true);
  assert.equal(s.window.location.href,"/politicians/yoon?ce=81");
  assert.match(s.box.innerHTML,/제4대 대통령 선거 · 민주당 · 당선/);
  await s.find("윤보선 제6대",true);
  assert.equal(s.window.location.href,"/politicians/yoon?ce=73");
  assert.match(s.box.innerHTML,/제6대 대통령 선거 · 신민당 · 낙선/);
  await s.find("윤보선 민정당",true);
  assert.equal(s.window.location.href,"/politicians/yoon?ce=78");
  for(let id=1;id<=21;id++){
    await s.find("제"+id+"대 대통령 선거",true);
    assert.equal(s.window.location.href,"/elections?election="+id);
    assert.match(s.box.innerHTML,new RegExp('href="/elections\\?election='+id+'"'));
  }
  assert.equal(s.calls.length,2);
  const adminElection=history(22,222,"사례","당선","국회의원");
  const admin=searchFixture({scope:"admin",isAdmin:true,pols:[{id:"hidden",name:"비공개표본",
    representative_election:adminElection,search_election_history:[adminElection]}],cards:[]});
  await admin.find("비공개표본");
  assert.match(admin.box.innerHTML,/비공개표본/);
  const publicSearch=searchFixture({storage:admin.storage});
  await publicSearch.find("비공개표본");
  assert.match(publicSearch.box.innerHTML,/검색 결과가 없습니다/);
  assert.equal(publicSearch.calls.length,2);
  // Prior unscoped legacy cache must not leak old data.
  admin.storage.set("politician_list_cache_v20261222",JSON.stringify({savedAt:Date.now(),politicians:[{id:"leak",name:"옛캐시"}]}));
  const oldCache=searchFixture({storage:admin.storage,scope:"public:대통령",pols:[]});
  await oldCache.find("옛캐시");
  assert.match(oldCache.box.innerHTML,/검색 결과가 없습니다/);
  const rows=[{...winner,candidate_id:"yoon",candidate_name:"윤보선",candidate_number:1},{...loss,candidate_id:"yoon",candidate_name:"윤보선"}];
  const target=electionFixture(rows,"?election=4");
  await flush();
  assert.equal(target.scrolled,1);
  assert.deepEqual(target.calls,[["read","대통령"],["fetch","대통령"]]);
  const active=target.buttons.find(b=>b.id==="4");
  assert.equal(active.getAttribute("aria-expanded"),"true");
  assert.equal(active.nextElementSibling.hidden,false);
  assert.match(target.list.innerHTML,/\/politicians\/yoon\?ce=81/);
  active.click();assert.equal(active.getAttribute("aria-expanded"),"false");assert.equal(active.nextElementSibling.hidden,true);
  const defaultPage=electionFixture(rows,"",true);
  assert.equal(defaultPage.scrolled,0);
  assert.ok(defaultPage.buttons.every(b=>b.getAttribute("aria-expanded")==="false"));
  const hidden=electionFixture([], "?election=22&type=%EA%B5%AD%ED%9A%8C%EC%9D%98%EC%9B%90");
  await flush();assert.equal(hidden.scrolled,0);assert.match(hidden.msg.textContent,/찾을 수 없습니다/);
  assert.deepEqual(hidden.calls,[["read","국회의원"],["fetch","국회의원"]]);
  console.log("21-election search, representative/historical links, role-scoped caches, and election deep-link expansion passed");
})().catch(e=>{console.error(e);process.exitCode=1});
