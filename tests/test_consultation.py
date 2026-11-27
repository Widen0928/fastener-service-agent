import os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from consultation import handoff,notify_feedback
from service import Store
class ConsultationTests(unittest.TestCase):
    def test_warranty_never_invents_eligibility_or_phone(self):
        with patch.dict(os.environ,{'SERVICE_PHONE':''}):
            answer=handoff('保修多久？')
        self.assertIn('合同',answer);self.assertIn('尚未配置',answer);self.assertNotIn('一年',answer)
        self.assertIsNone(handoff('LFU参数在哪页'))
    def test_unconfigured_email_does_not_claim_delivery(self):
        with patch.dict(os.environ,{'FEEDBACK_SMTP_HOST':''}):
            self.assertEqual(notify_feedback('a','问题','备注'),'not_configured')
    def test_shared_upload_is_retrievable_across_internal_routes(self):
        with tempfile.TemporaryDirectory() as tmp:
            store=Store(Path(tmp)/'test.db')
            store.ingest('用户维修记录.txt','SHARED',[(1,'独特测试症状 紫色指示灯闪烁仅为测试记录')])
            for scope in ['PRESS','LAIFU-CATALOG']:
                hits=store.retrieve('独特测试症状 紫色指示灯闪烁',scope)
                self.assertTrue(any(h['source']=='用户维修记录.txt' for h in hits))
