import unittest
import test_api
class ReviewTests(unittest.TestCase):
    setUp=test_api.ApiTests.setUp
    tearDown=test_api.ApiTests.tearDown
    def test_feedback_links_original_answer(self):
        result=self.client.post('/api/ask',json={'question':'LFU-80','model':'LAIFU-CATALOG'}).json()
        rid=result['run_id']
        for rating in ['incorrect','helpful']:
            self.assertEqual(self.client.post('/api/feedback',json={'run_id':rid,'rating':rating,'note':'核对原页'}).status_code,200)
        rows=self.client.get('/api/feedback/export').json()
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['rating'],'helpful')
        self.assertEqual(rows[0]['question'],'LFU-80')
        self.assertTrue(rows[0]['result']['citations'])
    def test_reject_missing_run(self):
        self.assertEqual(self.client.post('/api/feedback',json={'run_id':'missing','rating':'incorrect'}).status_code,404)
    def test_catalogue_keyword_search(self):
        response=self.client.get('/api/laifu/search',params={'q':'LFU-80','series':'LFU'}).json()
        self.assertTrue(any(x['page']==9 for x in response['matches']))
        self.assertEqual(self.client.get('/api/laifu/search',params={'series':'MI-AIR'}).status_code,400)
