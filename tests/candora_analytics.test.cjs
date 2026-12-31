const { test } = require("node:test");
const assert = require("node:assert/strict");
const {cleanPageview, safeReferrer, boot} = require("../static/js/candora-analytics.js");
const origin = "https://www.candora.kr";
test("only anonymous public aggregate pageview shape, strip query/hash", () => {
  const event={type:"pageview",url:origin+"/compare?secret=1#x",userId:"private",data:{name:"private"}};
  assert.deepEqual(cleanPageview(event, origin), {type:"pageview",url:origin+"/compare"});
  for (const url of [origin+"/politicians/123",origin+"/admin",origin+"/mypage",origin+"/api/promises",origin+"/login","https://other.test/","not a URL","https://person@www.candora.kr/"]) {
    assert.equal(cleanPageview({type:"pageview",url},origin),null);
  }
  assert.equal(cleanPageview({type:"event",url:origin+"/"},origin),null);
});
test("conservative referrer: empty or clean external root, or public path", () => {
  for (const r of ["",origin+"/",origin+"/compare","https://example.test/"]) assert.equal(safeReferrer(r,origin),true);
  for (const r of [origin+"/mypage",origin+"/politicians/123",origin+"/?token=1","https://example.test/personal","https://example.test/?q=1","bogus"]) assert.equal(safeReferrer(r,origin),false);
});
function fake(opts={}) {
  let loaded=[];
  let complete = {location:{origin,pathname:"/",search:"",hash:""},APP_CONTEXT:{},navigator:{},localStorage:{getItem:()=>null},...opts};
  let doc={referrer:"",head:{appendChild:item=>loaded.push(item)},createElement:()=>({})};
  return {win:complete,doc,loaded};
}
test("boot refuses bad path, private context, query, hash, opt-out and duplicate", () => {
  for (const opts of [{APP_CONTEXT:{userId:"private"}},{navigator:{globalPrivacyControl:true}},{navigator:{doNotTrack:"1"}},{localStorage:{getItem:()=>1}},{localStorage:{getItem:()=>{throw Error("blocked")}}},{location:{origin,pathname:"/admin",search:"",hash:""}},{location:{origin,pathname:"/",search:"?q=secret",hash:""}},{location:{origin,pathname:"/",search:"",hash:"#secret"}},{va:()=>{}}]) {
    const {win,doc,loaded}=fake(opts);assert.equal(boot(win,doc,"/fixture-path/script.js"),false);assert.equal(loaded.length,0);
  }
  const {win,doc,loaded}=fake();assert.equal(boot(win,doc,"//evil.test/script.js"),false);assert.equal(loaded.length,0);
});
test("boot configures sanitization before loading one same-origin script", () => {
  const {win,doc,loaded}=fake();
  assert.equal(boot(win,doc,"/fixture-path/script.js"),true);
  const [[kind, callback]]=win.vaq;
  assert.equal(kind,"beforeSend");
  assert.equal(loaded.length,1);
  assert.equal(loaded[0].src,"/fixture-path/script.js");
  assert.equal(loaded[0].referrerPolicy,"no-referrer");
  assert.deepEqual(callback({type:"pageview",url:origin+"/compare?user=1"}),{type:"pageview",url:origin+"/compare"});
  win.location.pathname="/mypage";
  assert.equal(callback({type:"pageview",url:origin+"/compare"}),null);
});
