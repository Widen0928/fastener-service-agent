// Exercise the actual client script with a small DOM and in-memory API fixture.
// No browser packages, network, model calls, email, or production storage.
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');

const root=path.resolve(__dirname,'..');
const html=fs.readFileSync(path.join(root,'static/pilot.html'),'utf8');
const script=fs.readFileSync(path.join(root,'static/pilot.js'),'utf8');
const handoff={required:true,reason:'缺少适用的厂家接线图，需要人工核对。',phone:'',
 contact_message:'请联系购机合同上的商家；演示占位号码不可拨打。',
 summary:'型号：LFU-80\n问题：电机怎么接线\n已观察：屏幕亮着（客户描述，未现场核验）。'};
const reply={answer:'当前缺少适用资料。',dialogue:{intent:'wiring',device_hint:'LFU-80'},
 citations:[],suggestions:[],elapsed_ms:1,run_id:'unit-run',handoff};

async function app(){
 const nodes=new Map(),requests=[],copies=[],state={history:[],reply};
 let document;
 class Node{
  constructor(tag='div',id=''){this.tagName=tag.toUpperCase();this.id=id;this.children=[];this.listeners={};this.textContent='';this.value='';this.hidden=false;this.disabled=false;this.open=false;this.showCount=0;this.className='';this.attributes={};this.style={setProperty(){}};this.classList={add(){},remove(){},toggle(){}}}
  set innerHTML(value){throw Error('Untrusted UI content must use textContent')}
  append(...items){for(const item of items){item.parent=this;this.children.push(item)}}
  replaceChildren(...items){this.children=[];this.append(...items)}
  remove(){if(this.parent)this.parent.children=this.parent.children.filter(item=>item!==this)}
  setAttribute(key,value){this.attributes[key]=value}
  addEventListener(type,listener){(this.listeners[type]??=[]).push(listener)}
  dispatch(type){for(const listener of this.listeners[type]||[])listener({type})}
  focus(){document.activeElement=this}
  showModal(){assert.equal(this.open,false);this.open=true;this.showCount++;nodes.get('close-human').focus()}
  close(){this.open=false;this.dispatch('close')}
 }
 for(const id of html.matchAll(/\bid="([^"]+)"/g))nodes.set(id[1],new Node('div',id[1]));
 document={getElementById:id=>{assert.ok(nodes.has(id),'HTML node missing: '+id);return nodes.get(id)},
  createElement:tag=>new Node(tag),body:new Node('body'),documentElement:new Node('html'),
  querySelectorAll:selector=>selector==='#suggestions button'?nodes.get('suggestions').children:[]};
 const storage=new Map();
 const context={document,navigator:{clipboard:{writeText:async value=>copies.push(value)}},
  window:{location:{hash:'',pathname:'/',search:''},history:{replaceState(){}},innerHeight:900,
   addEventListener(){},matchMedia:()=>({matches:false})},
  localStorage:{getItem:key=>storage.get(key),setItem:(key,value)=>storage.set(key,value)},
  crypto:{randomUUID:()=> 'unit-thread'},URLSearchParams,URL,FormData,Date,Error,
  clearInterval(){},setInterval(){throw Error('Unexpected trial timer in UI test')},
  fetch:async (url,options={})=>{
   requests.push({url,options});
   const result=url==='/api/me'?{authenticated:true,trial_remaining:null,upload_limit_bytes:3*1024*1024}
    :url.startsWith('/api/history?')?state.history:url==='/api/threads'?[]:url==='/api/ask'?state.reply:null;
   assert.notEqual(result,null,'Unexpected API call: '+url);
   return {ok:true,status:200,json:async()=>result};
  }};
 vm.runInNewContext(script+'\nglobalThis.ui={renderReply,loadHistory,submit,openHumanContact};',context,{filename:'pilot.js'});
 await new Promise(resolve=>setImmediate(resolve));
 function all(node){return [node,...node.children.flatMap(all)]}
 function contactButtons(){return all(nodes.get('messages')).filter(node=>node.className.includes('human-contact-button'))}
 return {nodes,requests,copies,state,context,ui:context.ui,document,contactButtons};
}

test('historical replies retain a manual contact button without reopening popups',async()=>{
 const a=await app();
 a.state.history=[{question:'以前的问题',reply},{question:'另一个以前的问题',reply}];
 await a.ui.loadHistory();
 assert.equal(a.nodes.get('human-dialog').showCount,0);
 assert.equal(a.contactButtons().length,2);
 const before=a.requests.length;
 a.contactButtons()[0].onclick();
 assert.equal(a.nodes.get('human-dialog').showCount,1);
 assert.equal(a.nodes.get('human-summary').textContent,handoff.summary);
 assert.equal(a.requests.length,before,'Opening contact must not send a report or model request');
});

test('a fresh unsupported reply automatically opens exactly one popup in the same chat',async()=>{
 const a=await app();
 a.nodes.get('question').value='LFU-80电机怎么接线';
 await a.ui.submit();
 assert.equal(a.nodes.get('human-dialog').showCount,1);
 assert.equal(a.nodes.get('human-dialog').open,true);
 assert.equal(a.contactButtons().length,1);
 assert.equal(a.nodes.get('human-contact').textContent,handoff.contact_message);
 assert.equal(a.nodes.get('question').value,'');
 assert.notEqual(a.document.activeElement,a.nodes.get('question'),'submit finally must not steal modal focus');
 assert.equal(a.requests.filter(request=>request.url==='/api/ask').length,1);
 assert.equal(a.requests.filter(request=>request.url==='/api/feedback').length,0);
 assert.match(html,/尚未接通客服，也未安排维修/);
});

test('close buttons and native close restore the original input, and copying is explicit',async()=>{
 const a=await app();
 a.ui.openHumanContact(handoff);
 const before=a.requests.length;
 assert.deepEqual(a.copies,[],'Opening does not write to the clipboard');
 await a.nodes.get('copy-human-summary').onclick();
 assert.deepEqual(a.copies,[handoff.summary]);
 a.nodes.get('close-human').onclick();
 assert.equal(a.nodes.get('human-dialog').open,false);
 assert.equal(a.document.activeElement,a.nodes.get('question'));
 a.ui.openHumanContact(handoff);
 a.nodes.get('continue-human').onclick();
 assert.equal(a.nodes.get('human-dialog').open,false);
 a.ui.openHumanContact(handoff);
 a.nodes.get('human-dialog').close(); // Browser Escape follows this native close event path.
 assert.equal(a.document.activeElement,a.nodes.get('question'));
 assert.equal(a.requests.length,before);
});

test('clipboard denial leaves a readable manual-copy summary and sends nothing',async()=>{
 const a=await app();
 a.context.navigator.clipboard.writeText=async()=>{throw Error('permission denied')};
 a.ui.openHumanContact(handoff);
 const before=a.requests.length;
 await a.nodes.get('copy-human-summary').onclick();
 assert.match(a.nodes.get('human-copy-status').textContent,/手动复制/);
 assert.equal(a.nodes.get('human-summary').textContent,handoff.summary);
 assert.equal(a.nodes.get('human-dialog').open,true);
 assert.equal(a.requests.length,before);
});

test('handoff content is rendered as text, and ordinary replies never open a popup',async()=>{
 const a=await app();
 const unsafe='<img src=x onerror="unexpected()">';
 a.ui.openHumanContact({...handoff,reason:unsafe,contact_message:unsafe,summary:unsafe});
 for(const id of ['human-reason','human-contact','human-summary']){
  assert.equal(a.nodes.get(id).textContent,unsafe);
  assert.equal(a.nodes.get(id).children.length,0);
 }
 a.nodes.get('human-dialog').close();
 const shows=a.nodes.get('human-dialog').showCount;
 a.state.reply={...reply,handoff:{required:false}};
 a.nodes.get('question').value='查配置';
 await a.ui.submit();
 assert.equal(a.nodes.get('human-dialog').showCount,shows);
 assert.equal(a.nodes.get('human-dialog').open,false);
 assert.equal(a.contactButtons().length,0);
});
