"""Source-bound retrieval evaluation contracts; no production data or model API."""
import copy
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('rag_evaluation',ROOT/'tools/evaluate_rag.py')
eval_rag=importlib.util.module_from_spec(spec);spec.loader.exec_module(eval_rag)


class RagEvaluationTests(unittest.TestCase):
    def setUp(self):
        self.case={'id':'example','expected_decision':'answer','relevant_sources':[
            {'source':'manual-A','page':7,'supporting_quote':'油泵正常状态须核对'}]}

    def test_duplicate_chunks_do_not_inflate_source_recall(self):
        hits=[{'source':'manual-A','page':7,'text':'油泵正常状态须核对'},
              {'source':'manual-A','page':7,'text':'重复页片段'},
              {'source':'manual-B','page':1,'text':'其他'}]
        metrics=eval_rag.retrieval_metrics(self.case,hits)
        self.assertEqual(metrics['recall_at_3'],1)
        self.assertEqual(metrics['returned_source_pages'],2)
        self.assertEqual(metrics['ndcg_at_5'],1)

    def test_right_page_and_lost_table_field_are_separate(self):
        row=eval_rag.retrieval_metrics(self.case,[{'source':'manual-A','page':7,'text':'表格丢了目标字段'}])
        self.assertEqual(row['recall_at_1'],1)
        self.assertEqual(row['evidence_quote_coverage_at_1'],0)

    def test_no_answer_candidates_are_not_reported_as_refusal_accuracy(self):
        case={'expected_decision':'insufficient','relevant_sources':[]}
        row=eval_rag.retrieval_metrics(case,[{'source':'irrelevant','page':1,'text':'目录'}])
        self.assertIsNone(row['recall_at_5'])
        self.assertTrue(row['candidate_evidence_on_unanswerable'])
        self.assertNotIn('refusal_accuracy',row)

    def test_dataset_labels_have_no_group_leakage(self):
        data=eval_rag.load_dataset(ROOT/'evals/rag/cases.json')
        self.assertEqual(len(data['cases']),150)
        self.assertTrue(any(c['category']=='multi_turn' for c in data['cases']))
        self.assertEqual(sum(c['expected_decision']=='insufficient' for c in data['cases']),30)
        groups={}
        for case in data['cases']:
            groups.setdefault(case['group_id'],set()).add(case['split'])
        self.assertTrue(all(len(v)==1 for v in groups.values()))

    def test_changed_gold_quote_is_rejected_against_seeded_sources(self):
        from service import Store
        with tempfile.TemporaryDirectory() as t:
            docs=Store(Path(t)/'seed.db').chunks()
            data=eval_rag.load_dataset(ROOT/'evals/rag/cases.json')
            eval_rag.validate_annotations(data['cases'],docs)
            broken=copy.deepcopy(data['cases'][0]);broken['relevant_sources'][0]['supporting_quote']='不存在的厂家数值123456789'
            with self.assertRaises(ValueError):eval_rag.validate_annotations([broken],docs)

    def test_synthetic_heldout_leakage_is_rejected(self):
        data=eval_rag.load_dataset(ROOT/'evals/rag/cases.json')
        a=copy.deepcopy(data['cases'][0]);b=copy.deepcopy(a);b['id']='other';b['split']='test' if a['split']=='dev' else 'dev'
        with tempfile.TemporaryDirectory() as t:
            path=Path(t)/'bad.json';path.write_text(json.dumps({'schema_version':1,'cases':[a,b]}))
            with self.assertRaisesRegex(ValueError,'leakage'):eval_rag.load_dataset(path)

    def test_answer_proxy_flags_invented_citation_without_claiming_full_faithfulness(self):
        checks=eval_rag.evaluate_answer(self.case,'油泵正常状态须核对',['invented#page=99'],[{'source':'manual-A','page':7,'text':'油泵正常状态须核对'}])
        self.assertFalse(checks['citation_validity'])
        self.assertEqual(checks['strict_reference_quote_match'],1)
        self.assertEqual(checks['human_faithfulness_review'],'pending')

    def test_device_switch_cuts_old_request_in_context_policy(self):
        case={'question':'换一台LFN，查标准配置防震脚','history':['LFU-45标配是手动吗？']}
        query=eval_rag.effective_query(case)
        self.assertNotIn('LFU-45',query)
        self.assertIn('LFN',query)


if __name__=='__main__':unittest.main()
