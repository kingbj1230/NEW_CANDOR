const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

function button() {
  const attrs = new Map();
  return {
    disabled: false, textContent: "신고",
    setAttribute(key, val) { attrs.set(key, String(val)); },
    getAttribute(key) { return attrs.has(key) ? attrs.get(key) : null; },
    removeAttribute(key) { attrs.delete(key); },
  };
}
function fixture(path) {
  const message = { className: "", textContent: "" };
  let calls = [], prompts = 0, reason = null, response = () => Promise.resolve({ok:true,json:async () => ({ok:true,status:"접수"})});
  const ctx = vm.createContext({
    window: { APP_CONTEXT:{userId:"test"}, location:{href:"https://example.test/politicians/test", pathname:"/politicians/test", hostname:"example.test", search:""} },
    document: {getElementById(id) { return id==="browseMessage" ? message : null; }, addEventListener(){}},
    URL, URLSearchParams, console, performance,
    setTimeout() { return 1; }, clearTimeout(){},
    prompt() { prompts++; return reason; },
    fetch(url, opts) { calls.push({url, method:opts?.method, body:JSON.parse(opts?.body || "{}")}); return response(); },
  });
  vm.runInContext(fs.readFileSync(path,"utf8"),ctx);
  return {ctx,message,run:code=>vm.runInContext(code,ctx),calls,get prompts(){return prompts;},set reason(v){reason=v;},set response(v){response=v;}};
}

async function reportTests() {
  const list = fixture("static/js/browse.js"), btn = button();
  list.ctx.btn=btn;
  const submit=()=>list.run('reportTarget({pledgeId:"p"},btn)');
  assert.equal(await submit(),false); // Cancel: zero posts.
  assert.equal(list.calls.length,0); assert.equal(btn.disabled,false);
  list.reason="   "; await assert.rejects(submit(),/신고 사유/);
  assert.equal(list.calls.length,0);
  list.reason=" 근거 부족 "; let settle;
  list.response=()=>new Promise(resolve=>{settle=resolve;});
  const pending=submit();
  assert.equal(btn.disabled,true); assert.equal(btn.getAttribute("aria-busy"),"true");
  assert.equal(await submit(),false); assert.equal(list.calls.length,1);
  assert.deepEqual(list.calls[0].body.pledge_id,"p"); assert.equal(list.calls[0].body.reason,"근거 부족");
  settle({ok:true,json:async()=>({ok:true,status:"접수"})});
  assert.equal(await pending,true); assert.equal(btn.disabled,false); assert.equal(btn.getAttribute("aria-busy"),null);
  list.response=async()=>({ok:false,json:async()=>({error:"실패"})});
  await assert.rejects(submit(),/실패/);assert.equal(btn.disabled,false);
  list.response=async()=>({ok:true,json:async()=>({})});
  await assert.rejects(submit(),/접수 여부/);assert.equal(btn.disabled,false);
  list.ctx.window.APP_CONTEXT={}; await assert.rejects(submit(),/로그인/);
  assert.equal(list.calls.length,3); // No POST when logged out.

  const detail=fixture("static/js/politicianDetail.js"), dBtn=button(); detail.ctx.btn=dBtn;
  detail.run('isLoggedIn=true;candidateData={id:"c"};');
  const report=()=>detail.run('runDetailReport(btn,"pledge:p",()=>reportPledge("p"),"신고가 접수되었습니다.")');
  assert.equal(await report(),false); assert.equal(detail.message.textContent,""); assert.equal(detail.calls.length,0);
  detail.reason=" 실제 신고 "; let finish;
  detail.response=()=>new Promise(resolve=>{finish=resolve;});
  const submission=report(); assert.equal(dBtn.disabled,true); assert.equal(await report(),false); assert.equal(detail.calls.length,1);
  finish({ok:true,json:async()=>({ok:true,status:"접수"})});
  assert.equal(await submission,true);assert.equal(detail.message.textContent,"신고가 접수되었습니다.");
  assert.equal(dBtn.textContent,"신고");assert.equal(dBtn.disabled,false);
  detail.reason=null;assert.equal(await report(),false);assert.equal(detail.message.textContent,"");assert.equal(detail.calls.length,1);
  detail.reason="재시도";detail.response=async()=>({ok:false,json:async()=>({error:"거절됨"})});
  await assert.rejects(report(),/거절됨/);assert.equal(detail.message.textContent,"");assert.equal(dBtn.disabled,false);
}

function searchFixture() {
  const listeners={}; const form={addEventListener(k,fn){listeners["form:"+k]=fn},contains(){return true}};
  const input={value:"",addEventListener(k,fn){listeners["input:"+k]=fn},blur(){}};
  const box={hidden:true,innerHTML:"",querySelector(){const m=this.innerHTML.match(/class="site-search-item" href="([^"]+)"/);return m?{getAttribute(){return m[1]}}:null}};
  const window={location:{href:"/politicians"}};
  const pending=[]; let requestCount=0;
  const context=vm.createContext({window,document:{getElementById(id){return {siteSearchForm:form,siteSearchInput:input,siteSearchResults:box}[id]},addEventListener(k,fn){listeners["document:"+k]=fn}},
    sessionStorage:{getItem(){return null},setItem(){}},
    fetch(url){requestCount++;return new Promise(resolve=>pending.push(()=>resolve({ok:true,json:async()=>url.includes("politicians")?{politicians:[{id:"alpha",name:"가나다"},{id:"beta",name:"라마바"}]}:{promises:[]}})))},
    clearTimeout(){},setTimeout(){return 1}
  });
  vm.runInContext(fs.readFileSync("static/js/site-search.js","utf8"),context);
  return {input,box,window,listeners,pending,get requestCount(){return requestCount}};
}
const flush=()=>new Promise(resolve=>setImmediate(resolve));
async function searchTests() {
  const s=searchFixture();
  s.input.value="가나다";s.listeners["input:focus"]();
  assert.equal(s.requestCount,2);s.pending.forEach(f=>f());await flush();
  assert.match(s.box.innerHTML,/\/politicians\/alpha/);
  // Enter before the debounce timer can run must not use the old link.
  s.input.value="라마바";s.listeners["input:input"]();
  assert.equal(s.box.querySelector(),null);
  s.listeners["form:submit"]({preventDefault(){}});await flush();
  assert.equal(s.window.location.href,"/politicians/beta");
  const r=searchFixture();r.input.value="가나다";r.listeners["form:submit"]({preventDefault(){}});
  r.input.value="라마바";r.listeners["input:input"]();
  r.listeners["form:submit"]({preventDefault(){}});
  r.listeners["input:keydown"]({key:"Escape"});r.pending.forEach(f=>f());await flush();
  assert.equal(r.box.hidden,true);assert.equal(r.window.location.href,"/politicians");
}
(async()=>{await reportTests();await searchTests();console.log("report cancel, success, failure, duplicate, auth and stale-search regression passed");})().catch(e=>{console.error(e);process.exitCode=1});
