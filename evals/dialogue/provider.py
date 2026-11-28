"""Promptfoo custom provider: run isolated multi-turn API scenarios.
Interface adapted from promptfoo's MIT-licensed provider-python example;
scenario logic and fixtures are original to this project.
"""
import json,sys,tempfile,uuid,time,os
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))

def call_api(prompt,options,context):
    from fastapi.testclient import TestClient
    import server,service,model_client
    from service import Store
    scenario=context['vars']['scenario']
    mode=options.get('config',{}).get('mode','offline')
    if mode not in ['offline','live']:raise ValueError('Unknown eval mode')
    surface=options.get('config',{}).get('surface','admin')
    original=model_client.chat
    captured=[];usage={'total':0,'prompt':0,'completion':0}
    def observe(client,config,messages,tools=None):
        # Capture model input, never config/key/headers.
        captured.append(json.loads(json.dumps(messages,ensure_ascii=False)))
        if mode=='live':
            result=original(client,config,messages,tools)
            u=result.get('usage',{})
            for dest,src in [('total','total_tokens'),('prompt','prompt_tokens'),('completion','completion_tokens')]:usage[dest]+=u.get(src,0)
            return result
        return {'choices':[{'message':{'content':'[offline stub: only routing and prompt propagation are evaluated]'}}]}
    started=time.perf_counter();steps=[];sessions={}
    with tempfile.TemporaryDirectory(prefix='dialogue-eval-') as tmp:
        store=Store(Path(tmp)/'eval.db')
        with ExitStack() as stack:
            stack.enter_context(patch.object(server,'store',store))
            stack.enter_context(patch('service.chat',side_effect=observe))
            stack.enter_context(patch('model_client.chat',side_effect=observe))
            if surface=='pilot':
                import pilot_server
                code='eval-only-'+uuid.uuid4().hex
                env={'TEST_ACCESS_CODE':code}
                if mode=='offline':env.update(LLM_PROVIDER='deepseek',LLM_BASE_URL='https://api.deepseek.com',LLM_API_KEY='offline-not-real',FREE_MODEL_ONLY='0',PILOT_ALLOW_PAID_MODEL='1')
                stack.enter_context(patch.dict(os.environ,env))
                pilot_server.RATE_BUCKETS.clear()
                # Only isolated offline long-context fixtures bypass rate checks.
                # Live cases retain the real production limiter (<=4 turns).
                if mode=='offline':stack.enter_context(patch('pilot_server.rate'))
                client=stack.enter_context(TestClient(pilot_server.app,base_url='https://testserver'))
                client.post('/api/login',json={'code':code}).raise_for_status()
            else:client=stack.enter_context(TestClient(server.app))
            for turn in scenario['turns']:
                who=turn.get('session','main');session=sessions.setdefault(who,uuid.uuid4().hex)
                before=len(captured)
                endpoint='/api/ask' if surface=='pilot' else '/api/consult'
                payload={'question':turn['user'],('thread' if surface=='pilot' else 'session_id'):session}
                response=client.post(endpoint,json=payload)
                if response.status_code!=200:
                    steps.append({'user':turn['user'],'status':response.status_code,'error':response.json(),'expect':turn.get('expect',{})});continue
                data=response.json()
                steps.append({'user':turn['user'],'status':200,'answer':data['answer'],'dialogue':data.get('dialogue',{}),
                              'citations':data.get('citations',[]),'model_inputs':captured[before:],
                              'expect':turn.get('expect',{}),'model_calls':len(captured)-before})
    output={'case':scenario['id'],'mode':mode,'surface':surface,'steps':steps,'model_calls':len(captured),'elapsed_ms':round((time.perf_counter()-started)*1000)}
    return {'output':json.dumps(output,ensure_ascii=False),'tokenUsage':usage,'metadata':{'mode':mode,'case':scenario['id']}}
