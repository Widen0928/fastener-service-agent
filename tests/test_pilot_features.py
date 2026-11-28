import io
import json
from unittest.mock import patch
import unittest
import httpx
from PIL import Image
import test_pilot
from pilot_dialogue import plan, suggestions
from vision import prepare_image


class DialogueTests(unittest.TestCase):
    def test_scope_and_tentative_device_inference(self):
        self.assertEqual(plan('我的冷镦机坏了',[])['intent'],'out_of_scope')
        p=plan('LFU-80显示E99报警',[])
        self.assertEqual(p['intent'],'fault')
        self.assertEqual(p['device_hint'],'LFU-80')
        self.assertIn('不是确认',p['basis'])
        self.assertEqual(plan('你好',[])['intent'],'general')
        self.assertEqual(plan('LFU 的标准配置有哪些？',[])['resolved_model'],'LAIFU-CATALOG')
        self.assertFalse(any('DeepSeek' in s['label'] for s in suggestions(p,'none')))

    def test_invalid_picture_and_resize(self):
        with self.assertRaises(Exception):prepare_image(b'not an image')
        image=Image.new('RGB',(2500,1000),'white');buf=io.BytesIO();image.save(buf,format='PNG')
        data=prepare_image(buf.getvalue())
        with Image.open(io.BytesIO(data)) as out:
            self.assertEqual(out.format,'JPEG');self.assertLessEqual(max(out.size),1800)
            self.assertFalse(out.getexif())


class PilotFeatureTests(unittest.TestCase):
    setUp=test_pilot.PilotTests.setUp
    login=test_pilot.PilotTests.login
    question=test_pilot.PilotTests.question

    def paid(self):
        return patch.dict('os.environ',{'FREE_MODEL_ONLY':'0','LLM_PROVIDER':'deepseek','LLM_BASE_URL':'https://api.deepseek.com','LLM_MODEL':'deepseek-flash','LLM_API_KEY':'test-not-real','PILOT_ALLOW_PAID_MODEL':'1'})

    def test_no_directory_needed_and_followup_is_unified(self):
        self.login()
        first=self.client.post('/api/ask',json={'question':'设备坏了','thread':'b'*32}).json()
        self.assertEqual(first['evidence_level'],'clarification')
        self.assertTrue(first['suggestions'])
        self.assertEqual(len(self.client.get('/api/catalog').json()),1)
        self.assertEqual(len(self.client.get('/api/history',params={'thread':'b'*32}).json()),1)
        self.assertEqual(self.client.post('/api/ask',json=self.question(model='NUT-TAPPING')).status_code,400)
        self.assertNotIn('id="category"',self.client.get('/').text)

    def test_automatic_general_advice_without_extra_button(self):
        self.login()
        missing={'answer':'资料不足','citations':[],'trace':[],'mode':'rag','proposal':None}
        def generated(client,config,messages,tools=None):
            self.assertIn('没有可验证',messages[0]['content'])
            return {'choices':[{'message':{'content':'请先提供报警完整文字，不推断编号含义。'}}]}
        with self.paid(),patch('server.Engine.ask',return_value=missing),patch('model_client.chat',generated):
            r=self.client.post('/api/ask',json={'question':'LFU-80显示E99报警','thread':'c'*32})
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(r.json()['evidence_level'],'model_general')
        self.assertIn('请先提供报警完整文字，不推断编号含义。',r.json()['answer'])
        self.assertIn('人工',r.json()['answer'])
        self.assertNotIn('【通用分析',r.json()['answer'])
        self.assertFalse(any(s['action']=='general_advice' for s in r.json()['suggestions']))

    def test_photo_is_owned_and_requires_confirmation(self):
        self.login()
        observation={k:'' for k in ['brand','model','device_type','alarm_text','visible_text','uncertainties']}
        observation.update(brand='LAIFU',model='LFU-80',visible_text='LFU-80')
        with self.paid(),patch('vision.analyze',return_value=observation):
            photo=self.client.post('/api/images/analyze',files={'file':('nameplate.png',b'example','image/png')})
        self.assertEqual(photo.status_code,200,photo.text)
        photo_id=photo.json()['image_id']
        payload={'question':'这台机器的标准配置有哪些？','thread':'d'*32,'image_id':photo_id}
        self.assertEqual(self.client.post('/api/ask',json=payload).status_code,400)
        fake={'answer':'按LFU目录核对','citations':[],'trace':[],'mode':'rag','proposal':None}
        with patch('server.Engine.ask',return_value=fake) as engine:
            r=self.client.post('/api/ask',json={**payload,'image_confirmed':True,'image_confirmation':'型号LFU-80'})
        self.assertEqual(r.status_code,200,r.text)
        self.assertIn('LFU-80',engine.call_args.args[0])
        with __import__('fastapi').testclient.TestClient(__import__('pilot_server').app,base_url='https://testserver') as other:
            self.login(other)
            self.assertEqual(other.post('/api/ask',json={**payload,'image_confirmed':True}).status_code,404)

    def test_invalid_and_oversized_images_fail(self):
        self.login()
        with self.paid():
            r=self.client.post('/api/images/analyze',files={'file':('x.jpg',b'not an image','image/jpeg')})
            self.assertEqual(r.status_code,400)
            r=self.client.post('/api/images/analyze',files={'file':('x.jpg',b'x'*(5*1024*1024+1),'image/jpeg')})
            self.assertEqual(r.status_code,413)
        import pilot_server
        self.assertTrue(pilot_server.MODEL_SLOT.acquire(blocking=False));pilot_server.MODEL_SLOT.release()
