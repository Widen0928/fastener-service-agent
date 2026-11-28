"""Private history recovery never bypasses visitor auth or exposes credentials."""
from contextlib import ExitStack
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient
import pilot_server as pilot
from service import Store


TOKEN = 'test-recovery-' + 'A' * 32


class HistoryRestoreAPITests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.store = Store(Path(self.temporary.name) / 'restore.db')
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.enter_context(patch.dict(os.environ, {
            'TEST_ACCESS_CODE': 'test-access-code', 'PILOT_PUBLIC_ACCESS': '0',
            'PILOT_TRIAL_ACCESS': '0', 'LLM_API_KEY': '',
        }))
        self.stack.enter_context(patch.object(pilot.admin, 'store', self.store))
        self.claim = Mock(return_value={'threads': 2, 'turns': 7, 'private_archive': 'never return'})
        module = types.ModuleType('history_migration')
        module.claim_archive = self.claim
        self.stack.enter_context(patch.dict(sys.modules, {'history_migration': module}))
        pilot.RATE_BUCKETS.clear()
        self.client = self.stack.enter_context(TestClient(pilot.app, base_url='https://testserver'))

    def login(self, client=None):
        client = client or self.client
        response = client.post('/api/login', json={'code': 'test-access-code'})
        self.assertEqual(response.status_code, 200, response.text)
        return client

    def owner(self):
        with self.store.connect() as connection:
            return connection.execute('SELECT owner FROM pilot_sessions WHERE token_hash=?',
                (pilot.digest(self.client.cookies.get(pilot.COOKIE)),)).fetchone()['owner']

    def test_restore_requires_visitor_auth_even_if_payload_contains_access_code(self):
        response = self.client.post('/api/history/restore', json={'token': TOKEN, 'code': 'test-access-code'})
        self.assertEqual(response.status_code, 401)
        self.claim.assert_not_called()
        self.assertNotIn(TOKEN, response.text)

    def test_expired_trial_cannot_claim_until_existing_login_succeeds(self):
        with patch.dict(os.environ, {'PILOT_TRIAL_ACCESS': '1'}):
            self.assertEqual(self.client.get('/api/me').status_code, 200)
        previous_owner = self.owner()
        with self.store.connect() as connection:
            connection.execute('UPDATE pilot_trials SET deadline=0')
        response = self.client.post('/api/history/restore', json={'token': TOKEN})
        self.assertEqual(response.status_code, 401)
        self.claim.assert_not_called()
        self.login()
        response = self.client.post('/api/history/restore', json={'token': TOKEN})
        self.assertEqual(response.status_code, 200)
        self.claim.assert_called_once_with(self.store, TOKEN, previous_owner)

    def test_valid_claim_passes_current_owner_and_returns_counts_only(self):
        self.login()
        owner = self.owner()
        with patch('pilot_server.rate', wraps=pilot.rate) as rate:
            response = self.client.post('/api/history/restore', json={'token': TOKEN})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {'threads': 2, 'turns': 7})
        self.claim.assert_called_once_with(self.store, TOKEN, owner)
        rate.assert_any_call('history-restore:' + owner, 3)
        rate.assert_any_call('history-restore-global', 10)
        self.assertNotIn(TOKEN, response.text)
        self.assertNotIn(owner, response.text)
        self.assertNotIn('private_archive', response.text)
        self.assertIn("frame-ancestors 'none'", response.headers['content-security-policy'])

    def test_invalid_format_and_invalid_json_never_echo_private_input(self):
        self.login()
        for token in ['short-secret', 'A' * 129, 'private/credential?' + 'A' * 32, '', 123]:
            with self.subTest(token_type=type(token).__name__):
                response = self.client.post('/api/history/restore', json={'token': token})
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json(), {'detail': pilot.RESTORE_FAILURE})
        response = self.client.post('/api/history/restore', content='{private-secret',
                                    headers={'Content-Type': 'application/json'})
        self.assertEqual(response.status_code, 400)
        self.assertNotIn('private-secret', response.text)
        self.claim.assert_not_called()

    def test_claim_failure_is_generic_without_archive_details(self):
        self.login()
        self.claim.side_effect = ValueError('private archive name and ' + TOKEN)
        response = self.client.post('/api/history/restore', json={'token': TOKEN})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {'detail': pilot.RESTORE_FAILURE})
        self.assertNotIn(TOKEN, response.text)
        self.assertNotIn('private archive', response.text)

    def test_owner_limit_blocks_fourth_claim(self):
        self.login()
        for _ in range(3):
            self.assertEqual(self.client.post('/api/history/restore', json={'token': TOKEN}).status_code, 200)
        response = self.client.post('/api/history/restore', json={'token': TOKEN})
        self.assertEqual(response.status_code, 429)
        self.assertEqual(self.claim.call_count, 3)

    def test_global_limit_is_shared_across_distinct_visitors(self):
        for index in range(11):
            with TestClient(pilot.app, base_url='https://testserver') as visitor:
                self.login(visitor)
                response = visitor.post('/api/history/restore', json={'token': TOKEN})
                self.assertEqual(response.status_code, 200 if index < 10 else 429)
        self.assertEqual(self.claim.call_count, 10)

    def test_no_archive_browsing_or_admin_endpoint_is_exposed(self):
        self.login()
        self.assertEqual(self.client.get('/api/threads').json(), [])
        for path in ['/api/history/all', '/api/history/archive', '/api/pilot/export', '/api/feedback/export']:
            self.assertEqual(self.client.get(path).status_code, 404, path)
        self.assertEqual(self.client.get('/api/history/restore').status_code, 405)
        self.claim.assert_not_called()


class HistoryRestoreBrowserTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'), 'Node.js required for browser recovery contract')
    def test_fragment_is_removed_and_kept_only_in_memory_until_authenticated_claim(self):
        script = r'''
const fs=require('fs'),vm=require('vm'),assert=require('assert');
const source=fs.readFileSync(process.argv[1],'utf8');
async function scenario(mode){
 const token='browser-recovery-'+ 'B'.repeat(32),stored=[],calls=[],elements=new Map();
 let stripped=false,authenticated=mode!=='login-first',claimCount=0,meCount=0;
 function element(){return {hidden:false,value:'',textContent:'',disabled:false,style:{setProperty(){}},classList:{add(){},remove(){}},append(){},replaceChildren(){},setAttribute(){},addEventListener(){},focus(){},remove(){},click(){}}}
 function get(id){if(!elements.has(id))elements.set(id,element());return elements.get(id)}
 const context={URLSearchParams,URL,FormData,crypto:require('crypto').webcrypto,
  setInterval(){return 1},clearInterval(){},
  localStorage:{getItem(){return null},setItem(key,value){stored.push([key,value])}},
  document:{getElementById:get,createElement:element,querySelectorAll(){return []},body:{classList:{add(){},remove(){}}},documentElement:{style:{setProperty(){}}}},
  window:{location:{hash:'#restore='+token,pathname:'/',search:'?view=demo'},innerHeight:900,
   history:{replaceState(_state,_title,url){assert.equal(url,'/?view=demo');stripped=true}},
   addEventListener(){},matchMedia(){return {matches:true}}},
  fetch:async function(path,options){
   assert(stripped,'fragment must be stripped before the first request');calls.push(path);
   let status=200,body={};
   if(path==='/api/me'){meCount++;status=authenticated?200:401;body=authenticated?{authenticated:true,trial_remaining:null,upload_limit_bytes:3145728}:{detail:'请先输入测试口令'}}
   else if(path==='/api/login'){authenticated=true;body={authenticated:true}}
   else if(path==='/api/history/restore'){
    assert.equal(JSON.parse(options.body).token,token);claimCount++;
    if(mode==='claim-401'&&claimCount===1){status=401;body={detail:'请先输入测试口令'}}
    else if(mode==='invalid'){status=400;body={detail:'never reflect token'}}
    else body={threads:2,turns:7};
   }else if(path.startsWith('/api/history?'))body=[];
   else if(path==='/api/threads')body=[];
   else throw new Error('Unexpected request: '+path);
   return {ok:status===200,status,json:async()=>body};
  }
 };
 vm.runInNewContext(source,context);
 for(let i=0;i<10;i++)await new Promise(setImmediate);
 if(mode==='login-first')assert.equal(claimCount,0,'must not claim before authentication');
 if(mode==='login-first'||mode==='claim-401'){
  get('access-code').value='test-code';
  await get('login-form').onsubmit({preventDefault(){}});
  for(let i=0;i<10;i++)await new Promise(setImmediate);
 }
 assert.equal(claimCount,mode==='claim-401'?2:1);
 assert(!stored.some(([key,value])=>key.includes('restore')||value.includes(token)),'credential must never enter localStorage');
 assert(!calls.some(path=>path.includes(token)||path==='/api/ask'),'credential stays out of URLs; recovery makes no model call');
 if(mode==='invalid')assert(get('ask-error').textContent.includes('恢复链接无效'));
 else assert(get('request-status').textContent.includes('2 段旧对话，共 7 轮'));
}
(async()=>{for(const mode of ['success','login-first','claim-401','invalid'])await scenario(mode)})().catch(error=>{console.error(error);process.exitCode=1});
'''
        path = Path(__file__).resolve().parents[1] / 'static/pilot.js'
        result = subprocess.run(['node', '-e', script, str(path)], capture_output=True,
                                text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
