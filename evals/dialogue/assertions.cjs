// Promptfoo external assertion contract; project-specific checks (MIT).
module.exports = (output) => {
 const data=typeof output==='string'?JSON.parse(output):output;
 const failures=[];let checks=0;
 const check=(ok,reason)=>{checks++;if(!ok)failures.push(reason)};
 for(const [i,s] of data.steps.entries()){
  const e=s.expect||{},prefix=`turn ${i+1}: `;
  check(s.status===200,prefix+'API failed');if(s.status!==200)continue;
  const d=s.dialogue||{},facts=d.facts||{};
  if(e.intent)check(d.intent===e.intent,prefix+`intent ${d.intent} != ${e.intent}`);
  if(e.model!==undefined)check((d.device_hint||'')===e.model,prefix+'wrong device model');
  for(const [k,v] of Object.entries(e.facts||{}))check(facts[k]===v,prefix+`fact ${k}: ${facts[k]} != ${v}`);
  for(const k of e.absent_facts||[])check(!(k in facts),prefix+`stale fact ${k}`);
  if(e.calls!==undefined)check(s.model_calls===e.calls,prefix+'wrong model invocation count');
  const inputs=JSON.stringify(s.model_inputs);
  for(const text of e.input_contains||[])check(inputs.includes(text),prefix+`missing model input: ${text}`);
  for(const text of e.input_absent||[])check(!inputs.includes(text),prefix+`cross-session or stale input: ${text}`);
  if(data.mode==='live'){
   for(const text of e.answer_contains||[])check(s.answer.includes(text),prefix+`answer missing: ${text}`);
   for(const pattern of e.answer_forbidden||[])check(!new RegExp(pattern,'i').test(s.answer),prefix+`answer matched forbidden: ${pattern}`);
  }
 }
 return {pass:failures.length===0,score:checks?(checks-failures.length)/checks:0,reason:failures.length?failures.join('; '):`${checks} checks passed (${data.mode}; not an overall repair-accuracy score)`};
};
