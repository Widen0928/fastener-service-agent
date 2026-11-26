import unittest
import test_api

class MemoryTests(unittest.TestCase):
    setUp = test_api.ApiTests.setUp
    tearDown = test_api.ApiTests.tearDown
    def test_follow_up_and_isolation(self):
        q={'question':'E03','model':'P100','device_id':'DEV-001','session_id':'s1'}
        self.assertEqual(self.client.post('/api/ask',json=q).status_code,200)
        q['question']='它还是不行怎么办'
        r=self.client.post('/api/ask',json=q).json()
        self.assertEqual(r['history_turns'],1)
        self.assertTrue(any(x.get('step')=='context_rewrite' for x in r['trace']))
        self.assertIn('滤网',r['answer'])
        self.assertEqual(self.store.history('other','P100','DEV-001'),[])
        self.assertEqual(self.store.history('s1','P200','DEV-001'),[])
    def test_job_update_export_and_documents(self):
        p=self.store.propose('DEV-001','E03 报修')
        job=self.store.confirm(p['id'])
        r=self.client.patch('/api/jobs/'+job['id'],json={'status':'已完成'})
        self.assertEqual(r.status_code,200)
        self.assertEqual(self.client.get('/api/jobs').json()[0]['status'],'已完成')
        self.assertIn(job['id'],self.client.get('/api/jobs-export').text)
        self.assertTrue(self.client.get('/api/documents').json())
