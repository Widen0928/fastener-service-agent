import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
import server
from service import Store

class ApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.store=Store(Path(self.tmp.name)/'api.db')
        self.patch=patch.object(server,'store',self.store)
        self.patch.start()
        self.client=TestClient(server.app)
    def tearDown(self):
        self.client.close();self.patch.stop();self.tmp.cleanup()
    def test_page_and_status(self):
        self.assertEqual(self.client.get('/').status_code,200)
        self.assertIn('P100',self.client.get('/api/status').json()['models'])
    def test_import_and_retrieve(self):
        r=self.client.post('/api/documents',data={'model':'P300'},files={'file':('new.md','P300 出现 E07 表示风扇堵转，需要断电。'.encode(),'text/markdown')})
        self.assertEqual(r.status_code,200)
        a=self.client.post('/api/ask',json={'question':'E07','model':'P300'}).json()
        self.assertIn('风扇',a['answer'])
        self.assertEqual(a['citations'][0]['source'],'new.md')
    def test_confirm_flow(self):
        a=self.client.post('/api/ask',json={'question':'E03 报修','model':'P100','device_id':'DEV-001'}).json()
        self.assertEqual(self.client.get('/api/jobs').json(),[])
        url='/api/proposals/'+a['proposal']['id']+'/confirm'
        first=self.client.post(url).json()
        self.assertEqual(first,self.client.post(url).json())
        self.assertEqual(len(self.client.get('/api/jobs').json()),1)
    def test_bad_requests(self):
        self.assertEqual(self.client.post('/api/ask',json={'question':'','model':'P100'}).status_code,422)
        self.assertEqual(self.client.post('/api/proposals/missing/confirm').status_code,404)
        self.assertEqual(self.client.post('/api/documents',data={'model':'P100'},files={'file':('a.exe',b'a')}).status_code,400)
        with patch.dict('os.environ',{'LLM_API_KEY':''}):
            self.assertEqual(self.client.post('/api/ask',json={'question':'E03','model':'P100','mode':'llm'}).status_code,400)
