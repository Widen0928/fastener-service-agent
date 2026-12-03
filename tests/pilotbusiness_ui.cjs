// Both real chat scripts execute with an in-memory DOM and API. No model/network.
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const root=path.resolve(__dirname,'..');

function response(){return {answer:'以下仅为模拟业务数据。',elapsed_ms:1,citations:[],suggestions:[],
 dialogue:{intent:'business',device_hint:'LFU-80'},business:{demo:true,selection_mode:'guided_demo',status:'draft',
 context:{context_token:'context-a',model:'LFU-80'},results:[{tool:'prepare_service_ticket',result:{status:'awaiting_confirmation'}}],
 draft:{id:'draft-a',context_token:'context-a',model:'LFU-80',symptom:'开机没有声音',
 observations:[{text:'屏幕亮着',kind:'reported'}],status:'awaiting_confirmation'}}};}

async function app(surface,query=''){
 const pilot=surface==='pilot';
 const html=fs.readFileSync(path.join(root,pilot?'static/pilot.html':'static/index.html'),'utf8');
 const source=pilot?fs.readFileSync(path.join(root,'static/pilot.js'),'utf8'):html.match(/<script>([\s\S]*)<\/script>/)[1];
 const nodes=new Map(),requests=[],state={history:[],reply:response(),confirmError:null,confirmCount:0};let document,counter=0;
 class Element{
  constructor(tag='div',id=''){this.tagName=tag.toUpperCase();this.id=id;this.children=[];this.listeners={};this.attributes={};this.textContent='';this.value='';this.hidden=false;this.disabled=false;this.open=false;this.className='';this.style={setProperty(){}};this.classList={add(){},remove(){},toggle(){}}}
  set innerHTML(value){throw Error('Business data must never become HTML')}
  append(...items){for(const item of items){item.parent=this;this.children.push(item)}}
  replaceChildren(...items){this.children=[];this.append(...items)}
  remove(){if(this.parent)this.parent.children=this.parent.children.filter(item=>item!==this)}
  setAttribute(key,value){this.attributes[key]=value}
  addEventListener(key,callback){(this.listeners[key]??=[]).push(callback)}
  focus(){document.activeElement=this}
  scrollIntoView(){}
  showModal(){this.open=true}
  close(){this.open=false;for(const callback of this.listeners.close||[])callback()}
  requestSubmit(){return this.onsubmit({preventDefault(){}})}
 }
 for(const match of html.matchAll(/\bid="([^"]+)"/g))nodes.set(match[1],new Element('div',match[1]));
 const main=new Element('main');
 document={getElementById:id=>{assert.ok(nodes.has(id),'Missing HTML node '+id);return nodes.get(id)},createElement:tag=>new Element(tag),
  querySelectorAll:selector=>selector==='#suggestions button'?nodes.get('suggestions').children:[],querySelector:selector=>{assert.equal(selector,'main');return main},
  body:new Element('body'),documentElement:new Element('html')};
 const storage=new Map();
 const context={document,navigator:{clipboard:{writeText:async()=>{}}},URLSearchParams,URL,FormData,Date,Error,
  crypto:{randomUUID:()=> 'test-identity-'+(++counter)},
  window:{location:{hash:'',pathname:'/',search:query},history:{replaceState(){}},innerHeight:900,addEventListener(){},matchMedia:()=>({matches:false})},
  localStorage:{getItem:key=>storage.get(key),setItem:(key,value)=>storage.set(key,value)},clearInterval(){},setInterval(){return 1},
  fetch:async(url,options={})=>{
   requests.push({url,options});let result,code=200;
   if(url==='/api/me')result={authenticated:true,trial_remaining:null};
   else if(url==='/api/status')result={llm_configured:false};
   else if(url==='/api/documents')result=[];
   else if(url.startsWith('/api/history?')||url.startsWith('/api/consult/history?'))result=state.history;
   else if(url==='/api/threads'||url.startsWith('/api/consult/threads?'))result=[];
   else if(url==='/api/ask'||url==='/api/consult')result=state.reply;
   else if(url==='/api/business/confirm'||url==='/api/consult/business/confirm'){
    state.confirmCount++;
    if(state.confirmError){code=409;result={detail:state.confirmError}}
    else result={status:'created',ticket_id:'DEMO-WO-test',ticket:{id:'DEMO-WO-test'},reused:state.confirmCount>1};
   }else throw Error('Unexpected request: '+url);
   return {ok:code===200,status:code,json:async()=>result};
  }};
 vm.runInNewContext(source+'\nglobalThis.ui={render:'+(pilot?'renderReply':'render')+',restore:'+(pilot?'loadHistory':'restore')+',submit:'+ (pilot?'submit':"()=>document.getElementById('chat').onsubmit({preventDefault(){}})")+'};',context);
 await new Promise(setImmediate);
 function all(node){return [node,...node.children.flatMap(all)]}
 function buttons(){return all(nodes.get(pilot?'messages':'log')).filter(node=>node.tagName==='BUTTON'&&node.textContent==='确认创建模拟工单')}
 function text(){return all(nodes.get(pilot?'messages':'log')).map(n=>n.textContent).join('\n')}
 return {state,requests,nodes,ui:context.ui,buttons,text,surface};
}

for(const surface of ['pilot','local']){
 test(surface+': rendering or restoring a draft never sends confirmation',async()=>{
  const a=await app(surface);
  a.ui.render(a.state.reply);
  assert.equal(a.buttons().length,1);
  assert.equal(a.state.confirmCount,0);
  a.state.history=[surface==='pilot'?{question:'旧问题',reply:a.state.reply}:{question:'旧问题',result:a.state.reply}];
  await a.ui.restore();
  assert.equal(a.buttons().length,1);
  assert.equal(a.state.confirmCount,0);
  assert.match(a.text(),/模拟售后业务/);
  assert.match(a.text(),/规则流程演示/);
 });

 test(surface+': only a user click confirms once with the correct scope',async()=>{
  const a=await app(surface);a.ui.render(a.state.reply);
  const button=a.buttons()[0];await button.onclick();await button.onclick();
  assert.equal(a.state.confirmCount,1);
  assert.equal(button.disabled,true);
  assert.match(a.text(),/DEMO-WO-test/);
  assert.match(a.text(),/未安排真实维修/);
  const request=a.requests.find(r=>r.url.endsWith('/business/confirm'));
  const body=JSON.parse(request.options.body);
  assert.equal(body.confirmed,true);assert.equal(body.draft_id,'draft-a');assert.equal(body.context_token,'context-a');
  assert.equal(typeof body[surface==='pilot'?'thread':'session_id'],'string');
  assert(!Object.hasOwn(body,'owner'),'Identity must not come from the card');
 });

 test(surface+': a changed equipment context disables the old draft',async()=>{
  const a=await app(surface);a.ui.render(a.state.reply);const old=a.buttons()[0];
  a.ui.render({answer:'换一台设备',elapsed_ms:0,dialogue:{device_hint:'LFN-160',facts:{business_context:{context_token:'context-new'}}},citations:[]});
  assert.equal(old.disabled,true);await old.onclick();assert.equal(a.state.confirmCount,0);
  assert.match(a.text(),/不能确认旧草稿|旧草稿不能确认/);
 });

 test(surface+': a new conversation cannot confirm an old card',async()=>{
  const a=await app(surface);a.ui.render(a.state.reply);const old=a.buttons()[0];
  a.nodes.get(surface==='pilot'?'new-chat':'new').onclick();await old.onclick();
  assert.equal(a.state.confirmCount,0);assert.equal(old.disabled,true);
 });

 test(surface+': stale-server rejection is displayed and cannot be retried as a new order',async()=>{
  const a=await app(surface);a.ui.render(a.state.reply);a.state.confirmError='设备已变化，请重新准备草稿';
  const button=a.buttons()[0];await button.onclick();await button.onclick();
  assert.equal(a.state.confirmCount,1);assert.equal(button.disabled,true);assert.match(a.text(),/设备已变化/);
 });

 test(surface+': untrusted business fields remain text and mode labels are accurate',async()=>{
  const a=await app(surface);a.state.reply.business.selection_mode='model';
  a.state.reply.business.draft.symptom='<img src=x onerror="unsafe()">';
  a.ui.render(a.state.reply);assert.match(a.text(),/模型选择业务工具/);assert.match(a.text(),/<img src=x/);
  assert.equal(a.state.confirmCount,0);
 });

 test(surface+': guided business mode requires an explicit URL opt-in',async()=>{
  for(const [query,guided] of [['',false],['?business_demo=1',true]]){
   const a=await app(surface,query);a.nodes.get('question').value='查询LFU-80的模拟库存';await a.ui.submit();
   const request=a.requests.find(r=>r.url===(surface==='pilot'?'/api/ask':'/api/consult'));
   const body=JSON.parse(request.options.body);
   if(guided)assert.equal(body.business_mode,'guided_demo');else assert(!Object.hasOwn(body,'business_mode'));
   assert.equal(a.state.confirmCount,0);
  }
 });
}
