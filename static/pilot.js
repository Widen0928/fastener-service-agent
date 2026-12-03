'use strict';
// The recovery credential lives only in this page's memory. URL fragments are
// not sent to the server; remove it before bootstrapping or making any requests.
const recoveryFragment = new URLSearchParams(window.location.hash.slice(1));
let pendingRestoreToken = recoveryFragment.get('restore');
if(recoveryFragment.has('restore')){
 window.history.replaceState(null,'',window.location.pathname+window.location.search);
 recoveryFragment.delete('restore');
}
const $=id=>document.getElementById(id);
let trialTimer;
let humanSummary='';
let uploadLimitBytes=3*1024*1024;
let busy=false,version=0,imageId='',imageConfirmed=false,previewUrl='';
const businessDemo=new URLSearchParams(window.location.search).get('business_demo')==='1';
const businessCards=new Set();
let businessContext='';
let thread=localStorage.getItem('laifu-pilot-thread')||crypto.randomUUID();
localStorage.setItem('laifu-pilot-thread',thread);
function el(tag,value,cls){const n=document.createElement(tag);n.textContent=value;if(cls)n.className=cls;return n}
async function api(path,body){
 const form=body instanceof FormData;
 const response=await fetch(path,body===undefined?{credentials:'same-origin'}:{method:'POST',credentials:'same-origin',...(form?{}:{headers:{'Content-Type':'application/json'}}),body:form?body:JSON.stringify(body)});
 const result=await response.json();
 if(!response.ok){if(response.status===401){$('workspace').hidden=true;$('login-panel').hidden=false;document.body.classList.remove('signed-in')}const error=Error(typeof result.detail==='string'?result.detail:'请求未完成，请稍后重试');error.status=response.status;throw error}
 return result;
}
function bottom(){$('messages').scrollTop=$('messages').scrollHeight}
function message(role,body){const row=el('div','','message '+role),bubble=el('div','','bubble');bubble.append(el('div',body,'body'));row.append(el('div',role==='user'?'你':'助手','avatar'),bubble);$('messages').append(row);bottom();return {row,bubble}}
function setBusy(value){busy=value;for(const id of ['send','new-chat','logout','choose-image','confirm-image','remove-image'])$(id).disabled=value;document.querySelectorAll('#suggestions button').forEach(b=>b.disabled=value);for(const card of businessCards)card.button.disabled=value||card.stale||card.confirmed}
const initial=[{label:'设备有报警',question:'设备有报警，先看什么？',action:'send'},{label:'查询徕富配置',question:'LFU的标准配置有哪些？',action:'send'},{label:'官方黄油教程',question:'黄油官方教程在哪里？',action:'send'},{label:'查询模拟库存',question:'查询LFU-80的模拟零件库存。',action:'send'},{label:'查询模拟维修记录',question:'查询LFU-80的模拟维修记录。',action:'send'},{label:'准备模拟工单',question:'LFU-80开机后主电机没有声音，请准备模拟售后工单。',action:'send'}];
function suggestions(items=initial){
 $('suggestions').replaceChildren();
 for(const item of items){const b=el('button',item.label,'secondary');b.type='button';b.onclick=()=>{if(busy)return;$('question').value=item.question;if(item.action==='fill'){$('question').focus();return}submit()};$('suggestions').append(b)}
}
function welcome(){message('assistant','你好，我先帮你确认设备和问题。直接描述：设备型号（不知道可先不填）＋现象/报警原文＋何时出现＋已检查内容。也可以查询模拟库存、演示设备履历，或准备需要你确认的模拟工单。');if(businessDemo)message('assistant','当前为业务流程规则演示：不调用模型选择业务工具，库存、设备与维修记录均为模拟数据。');suggestions();$('device-status').textContent='先告诉我设备和现象'}
function invalidateBusinessCards(reason='设备或对话已变化，请为当前设备重新准备草稿。'){
 for(const card of businessCards){if(card.confirmed)continue;card.stale=true;card.button.disabled=true;card.info.textContent=reason}
}
function updateBusinessContext(reply){
 const context=reply.business?.context||reply.dialogue?.facts?.business_context;
 if(context&&typeof context.context_token==='string'){
  businessContext=context.context_token;
  for(const card of businessCards)if(card.contextToken!==businessContext&&!card.confirmed){card.stale=true;card.button.disabled=true;card.info.textContent='设备信息已变化，旧草稿不能确认。'}
 }
}
function renderBusiness(reply,parent){
 updateBusinessContext(reply);
 const business=reply.business;if(!business?.demo)return;
 const panel=el('section','','business-panel');
 panel.append(el('strong','模拟售后业务'),el('p',business.selection_mode==='guided_demo'?'规则流程演示 · 未使用模型选择工具':business.results?.length?'模型选择业务工具 · 结果来自模拟业务数据':'业务工具流程 · 暂未取得查询结果','business-mode'));
 const toolNames={lookup_parts_stock:'查询零件与库存',lookup_device_history:'查询设备与维修记录',prepare_service_ticket:'准备工单草稿'};
 const statusNames={ok:'已查询',awaiting_confirmation:'待你确认',missing_parameters:'请补充参数',not_found:'未找到匹配的模拟记录',timeout:'查询超时，可重试',invalid_parameters:'信息需要核对',invalid_model:'型号不一致',not_requested:'尚未请求此操作'};
 for(const item of business.results||[])panel.append(el('p',(toolNames[item.tool]||'业务查询')+'：'+(statusNames[item.result?.status]||'本轮未完成'),'business-tool-result'));
 const draft=business.draft;
 if(draft&&typeof draft.id==='string'&&typeof draft.context_token==='string'){
  const draftBox=el('div','','business-draft');draftBox.append(el('h3','待确认的模拟工单草稿'));
  draftBox.append(el('p','型号：'+String(draft.model||'待核对')+(draft.device_id?'\n演示设备：'+draft.device_id:'')),el('p','故障现象：'+String(draft.symptom||'待补充')));
  if(draft.observations?.length)draftBox.append(el('p','用户报告的检查结果（未现场核验）：\n'+draft.observations.map(item=>(typeof item==='string'?item:(item.kind==='correction'?'更正：':'')+String(item.text||''))).join('\n')));
  if(draft.requested_part)draftBox.append(el('p','拟查询零件：'+String(draft.requested_part.name||draft.requested_part.part_id||'待核对')+'；模拟库存快照：'+String(draft.requested_part.stock??'未知')+'件'));
  draftBox.append(el('p','确认仅保存模拟工单，不联系商家、不安排维修、不扣减库存。','business-notice'));
  const button=el('button','确认创建模拟工单'),info=el('p','核对以上信息后再确认。','business-confirm-status');button.type='button';info.setAttribute('role','status');
  const card={button,info,contextToken:draft.context_token,stale:false,confirmed:false};businessCards.add(card);
  const selectedThread=thread;
  if(businessContext&&businessContext!==draft.context_token){card.stale=true;button.disabled=true;info.textContent='设备信息已变化，请重新准备草稿。'}
  button.onclick=async()=>{
   if(busy||card.confirmed||card.stale)return;
   if(card.stale||thread!==selectedThread||businessContext!==draft.context_token){card.stale=true;button.disabled=true;info.textContent='已切换对话或设备，不能确认旧草稿。';return}
   setBusy(true);info.textContent='正在保存模拟工单…';
   try{const saved=await api('/api/business/confirm',{thread:selectedThread,draft_id:draft.id,context_token:draft.context_token,confirmed:true});const id=saved.ticket_id||saved.ticket?.id;if(!id)throw Error('未取得工单编号，请稍后核对。');card.confirmed=true;button.textContent='模拟工单已创建';info.textContent=(saved.reused?'该工单已存在，未重复创建：':'模拟工单编号：')+id+'。未安排真实维修。'}
   catch(error){info.textContent=error.message;if(error.status===409||error.status===404){card.stale=true}}
   finally{setBusy(false)}
  };
  draftBox.append(button,info);panel.append(draftBox);
 }
 parent.append(panel);
}
function openHumanContact(handoff){
 if(!handoff?.required)return;
 const dialog=$('human-dialog');
 $('human-reason').textContent=handoff.reason||'当前资料不足以可靠回答，需要人工核对。';
 $('human-contact').textContent=handoff.contact_message||(handoff.phone?'人工联系电话：'+handoff.phone:'请联系购机合同上的商家或厂家售后联系人。');
 humanSummary=handoff.summary||'请提供设备型号、故障现象、报警原文及已经做过的检查，供人工核对。';
 $('human-summary').textContent=humanSummary;
 $('human-copy-status').textContent='';
 if(!dialog.open)dialog.showModal();
}
function closeHumanContact(){if($('human-dialog').open)$('human-dialog').close()}
$('close-human').onclick=closeHumanContact;
$('continue-human').onclick=closeHumanContact;
$('human-dialog').addEventListener('close',()=>{$('question').focus({preventScroll:true})});
$('copy-human-summary').onclick=async()=>{
 try{
  if(!navigator.clipboard?.writeText)throw Error('clipboard unavailable');
  await navigator.clipboard.writeText(humanSummary);
  $('human-copy-status').textContent='交接摘要已复制。请自行发送给商家或现场维修人员。';
 }catch(error){$('human-copy-status').textContent='复制未完成。请长按或选中上方摘要，手动复制。'}
};
function renderReply(reply){
 const answer=reply.answer.replace(/^【通用分析，未获厂家资料验证】\s*/, '');
 const m=message('assistant',answer);
 renderBusiness(reply,m.bubble);
 const d=reply.dialogue||{};
 if(d.device_hint)$('device-status').textContent='客户提供的型号：'+d.device_hint;
 else $('device-status').textContent=d.intent==='catalogue'?'徕富产品资料查询':['fault','wiring'].includes(d.intent)?'疑似冲床售后问题 · 型号待确认':'先告诉我设备和现象';
 for(const c of reply.citations||[]){if(c.kind==='official_article_index_only'&&c.url){const a=el('a','打开官方教程：'+c.title.replace('徕富官方文章索引：',''),'video-link');a.href=c.url;a.target='_blank';a.rel='noopener noreferrer';m.bubble.append(a)}}
 if(reply.handoff?.required){const contact=el('button','联系人工售后','secondary human-contact-button');contact.type='button';contact.onclick=()=>openHumanContact(reply.handoff);m.bubble.append(contact)}
 m.bubble.append(el('div',(reply.elapsed_ms/1000).toFixed(1)+' 秒','meta'));
 if(reply.citations?.length){const details=document.createElement('details');details.append(el('summary','查看依据 · '+reply.citations.length+' 条'));for(const c of reply.citations){const box=el('div','','source');box.append(el('strong','['+c.number+'] '+c.title+' · 第 '+c.page+' 页'),el('p',c.text),el('p',c.status));if(c.url){const a=el('a','打开公开来源');a.href=c.url;a.target='_blank';a.rel='noopener noreferrer';box.append(a)}details.append(box)}m.bubble.append(details)}
 if(reply.run_id){const review=el('details','','review');review.append(el('summary','评价回答 / 维修反馈'));const note=document.createElement('textarea');note.maxLength=2000;note.placeholder='补充现象、检查结果；需要人工联系时，可自愿填写联系方式。';note.setAttribute('aria-label','回答反馈备注');const buttons=el('div','','review-buttons'),status=el('p','');for(const [rating,label] of [['helpful','有帮助'],['incorrect','有错误'],['missing','资料不够'],['repair','提交维修反馈']]){const b=el('button',label,'secondary');b.type='button';b.onclick=async()=>{b.disabled=true;try{const saved=await api('/api/feedback',{run_id:reply.run_id,rating,note:note.value});status.textContent=saved.message||'反馈已保存，谢谢。'}catch(e){status.textContent=e.message}finally{b.disabled=false}};buttons.append(b)}review.append(note,buttons,status);m.bubble.append(review)}
 suggestions(reply.suggestions?.length?reply.suggestions:initial);bottom();
}
async function refreshThreads(){const rows=await api('/api/threads');$('thread-list').replaceChildren(...rows.map(r=>{const b=el('button',r.title+' · '+r.turns+'轮','secondary');b.setAttribute('aria-current',r.id===thread?'true':'false');b.onclick=async()=>{if(busy)return;thread=r.id;localStorage.setItem('laifu-pilot-thread',thread);clearImage();$('question').value='';$('workspace').classList.remove('history-open');try{await loadHistory();await refreshThreads()}catch(e){$('ask-error').textContent=e.message}};return b}))}
$('toggle-history').onclick=()=>$('workspace').classList.toggle('history-open');
async function loadHistory(){const marker=++version;const rows=await api('/api/history?'+new URLSearchParams({thread}));if(marker!==version)return;businessCards.clear();businessContext='';$('messages').replaceChildren();if(!rows.length)welcome();else for(const row of rows){message('user',row.question);renderReply(row.reply)}}
async function restorePendingHistory(){
 if(pendingRestoreToken===null)return null;
 try{
  const restored=await api('/api/history/restore',{token:pendingRestoreToken});
  pendingRestoreToken=null;
  return restored;
 }catch(error){
  // A login/trial-expiry interruption must not lose the credential: the existing
  // login form calls enter() again after authentication succeeds.
  if(error.status===401)throw error;
  if(error.status===400)pendingRestoreToken=null;
  $('ask-error').textContent=error.status===400?'旧对话恢复链接无效、已使用或已过期，请联系负责人获取新的私有恢复链接。':'旧对话暂未恢复，请稍后通过原私有恢复链接重试。';
  return null;
 }
}
async function enter(status){
 if(!status)status=await api('/api/me');
 $('loading-panel').hidden=true;setupTrial(status);uploadLimitBytes=status.upload_limit_bytes||5*1024*1024;
 $('upload-limit-label').textContent=(uploadLimitBytes/1024/1024)+'MB内，发送至DeepSeek识别';
 $('provider-label').textContent='售后咨询';$('login-panel').hidden=true;$('workspace').hidden=false;
 document.body.classList.add('signed-in');syncViewport();
 const restored=await restorePendingHistory();
 await loadHistory();await refreshThreads();
 if(restored){
  $('request-status').textContent='已恢复 '+restored.threads+' 段旧对话，共 '+restored.turns+' 轮；请从历史对话中选择查看。';
  $('workspace').classList.add('history-open');
 }
}
$('login-form').onsubmit=async e=>{e.preventDefault();$('login-button').disabled=true;$('login-error').textContent='';try{await api('/api/login',{code:$('access-code').value});$('access-code').value='';await enter()}catch(error){$('login-error').textContent=error.message}finally{$('login-button').disabled=false}};
$('logout').onclick=async()=>{if(busy)return;try{await api('/api/logout',{});$('messages').replaceChildren();clearImage();$('workspace').hidden=true;$('login-panel').hidden=false;document.body.classList.remove('signed-in');await enter()}catch(e){$('ask-error').textContent=e.message}};
$('new-chat').onclick=()=>{if(busy)return;invalidateBusinessCards();businessCards.clear();businessContext='';version++;thread=crypto.randomUUID();localStorage.setItem('laifu-pilot-thread',thread);$('messages').replaceChildren();$('question').value='';$('ask-error').textContent='';clearImage();welcome();refreshThreads().catch(()=>{})};
async function submit(){
 const question=$('question').value.trim();if(busy||!question)return;
 if(/换台|另一台|新设备|换一台|换个设备/.test(question))invalidateBusinessCards();
 if(imageId&&!imageConfirmed){$('ask-error').textContent='请先核对并确认图片识别文字，或移除图片';return}
 version++;setBusy(true);$('ask-error').textContent='';$('request-status').textContent='正在确认问题并查阅资料…';message('user',question);$('question').value='';
 const pending=message('assistant','正在查阅资料并分析，请稍候…');pending.row.classList.add('pending');
 try{const reply=await api('/api/ask',{question,thread,image_id:imageId,image_confirmed:imageConfirmed,image_confirmation:imageId?$('image-observation').value:'',...(businessDemo?{business_mode:'guided_demo'}:{})});pending.row.remove();renderReply(reply);clearImage();if(reply.handoff?.required)openHumanContact(reply.handoff);await refreshThreads()}
 catch(error){pending.row.remove();message('assistant','本次咨询未完成：'+error.message);$('ask-error').textContent=error.message;$('question').value=question}
 finally{setBusy(false);$('request-status').textContent='继续补充信息，助手会结合前文分析';if(!$('human-dialog').open&&!window.matchMedia('(pointer:coarse)').matches)$('question').focus()}
}
$('ask-form').onsubmit=e=>{e.preventDefault();submit()};
$('question').onkeydown=e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();submit()}};
function clearImage(){imageId='';imageConfirmed=false;$('image-panel').hidden=true;$('image-file').value='';$('image-observation').value='';$('image-status').textContent='';if(previewUrl)URL.revokeObjectURL(previewUrl);previewUrl=''}
$('choose-image').onclick=()=>{if(!busy)$('image-file').click()};
$('remove-image').onclick=()=>{if(!busy)clearImage()};
$('image-observation').oninput=()=>{imageConfirmed=false;$('image-status').textContent='已修改，请重新确认'};
$('confirm-image').onclick=()=>{if(!imageId||!$('image-observation').value.trim())return;imageConfirmed=true;$('image-status').textContent='已确认。请在下方描述问题，再发送。';$('question').focus()};
$('image-file').onchange=async()=>{
 const file=$('image-file').files[0];if(!file||busy)return;
 if(file.size>uploadLimitBytes){$('ask-error').textContent='图片大小限'+(uploadLimitBytes/1024/1024)+'MB';$('image-file').value='';return}
 clearImage();previewUrl=URL.createObjectURL(file);$('image-preview').src=previewUrl;$('image-panel').hidden=false;$('image-status').textContent='DeepSeek正在读取可见文字…';$('ask-error').textContent='';setBusy(true);
 try{const form=new FormData();form.append('file',file);const data=await api('/api/images/analyze',form);imageId=data.image_id;const o=data.observation;$('image-observation').value=[['品牌',o.brand],['型号',o.model],['设备类型',o.device_type],['报警文字',o.alarm_text],['可见文字',o.visible_text],['不确定项',o.uncertainties]].filter(x=>x[1]).map(x=>x.join('：')).join('\n').slice(0,1500);$('image-status').textContent=data.message}
 catch(error){$('image-status').textContent=error.message}
 finally{setBusy(false)}
};
api('/api/me').then(status=>{if(status.authenticated)$('logout').textContent='清除会话';return enter(status)}).catch(error=>{$('loading-panel').hidden=true;$('login-panel').hidden=false;if(!error.message.includes('口令')&&!error.message.includes('过期'))$('login-error').textContent=error.message});
function syncViewport(){document.documentElement.style.setProperty('--pilot-height',Math.round(window.visualViewport?.height||window.innerHeight)+'px')}
window.addEventListener('resize',syncViewport);window.visualViewport?.addEventListener('resize',syncViewport);syncViewport();

function setupTrial(status){
 clearInterval(trialTimer);
 const remaining=status.trial_remaining;
 $('unlock-trial').hidden=remaining==null;
 $('trial-status').textContent=remaining==null?'':'免口令体验3分钟；输入口令可继续，刷新不会重置计时。';
 if(remaining==null)return;
 const deadline=Date.now()+remaining*1000;
 trialTimer=setInterval(()=>{const left=Math.max(0,Math.ceil((deadline-Date.now())/1000));$('trial-status').textContent='免口令体验剩余 '+left+' 秒；输入口令可继续。';if(!left){clearInterval(trialTimer);$('login-panel').hidden=false;$('login-error').textContent='3分钟体验已结束，请输入口令继续';}},1000);
}
$('unlock-trial').onclick=()=>{$('login-panel').hidden=false;$('access-code').focus()};

$('close-login').onclick=()=>{
 $('login-panel').hidden=true;
 if($('workspace').hidden){$('loading-panel').hidden=false;$('loading-panel').textContent='请输入口令后继续，或刷新页面重试。';}
};
