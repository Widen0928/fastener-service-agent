import tempfile
import unittest
from pathlib import Path
from service import Store
from knowledge import begin,advance,ISSUES,CATALOG

class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.s=Store(Path(self.tmp.name)/'db')
    def tearDown(self):self.tmp.cleanup()
    def test_catalog_install_is_idempotent(self):
        n=len(self.s.chunks());Store(self.s.path)
        self.assertEqual(len(self.s.chunks()),n)
        self.assertEqual(len(CATALOG),6)
    def test_guided_flow_and_handoff(self):
        d=begin(self.s,'cold-heading-1','LF-01-01','s')
        for answer in ['准确型号稍后核对，显示 IE','今天开始，还未尝试']:
            d=advance(self.s,d['id'],'s',answer)
        self.assertEqual(d['status'],'checking')
        while d['status']=='checking':d=advance(self.s,d['id'],'s','仍未解决')
        self.assertEqual(d['status'],'escalated')
        self.assertEqual(len(d['summary']['attempted']),3)
    def test_resolved(self):
        d=begin(self.s,ISSUES[0]['id'],'','s')
        for answer in ['已核对','刚发生']:d=advance(self.s,d['id'],'s',answer)
        d=advance(self.s,d['id'],'s','已解决')
        self.assertEqual(d['status'],'resolved')
    def test_session_isolation(self):
        d=begin(self.s,ISSUES[0]['id'],'','s')
        with self.assertRaises(ValueError):advance(self.s,d['id'],'other','转人工')
    def test_assets_match(self):
        with self.assertRaises(ValueError):begin(self.s,'cold-heading-1','DEV-001','s')
    def test_official_evidence_metadata(self):
        hit=self.s.retrieve('爆头 冷镦开裂','COLD-HEADING')[0]
        self.assertEqual(hit['issue_id'],'cold-heading-1')
        self.assertTrue(hit['source_url'].startswith('https://www.yxty.com/'))
