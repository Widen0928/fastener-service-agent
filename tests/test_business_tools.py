"""Demonstration business data and explicit-confirmation contracts, no models."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
import uuid
from unittest.mock import patch

from business_tools import BusinessTools, DATA_LABEL, TOOL_DEFINITIONS, normalize_model
from service import Store


class BusinessToolsTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.store = Store(Path(self.temporary.name) / 'business.db')
        self.now = 1000.0
        self.tools = BusinessTools(self.store, clock=lambda: self.now)

    def context(self, model='LFU-80', **kwargs):
        return self.tools.set_context('visitor-a', 'thread-a', model, **kwargs)

    def draft(self, context=None, **kwargs):
        context = context or self.context()
        return self.tools.prepare_service_ticket('visitor-a', 'thread-a', context['context_token'],
                                                 symptom='开机后主电机无声音', **kwargs)

    def count(self, table):
        with self.store.connect() as c:
            return c.execute('SELECT COUNT(*) FROM ' + table).fetchone()[0]

    def test_explicit_model_aliases_do_not_merge_similar_models(self):
        for raw in ['lfu80', 'LFU 80', 'ＬＦＵ－８０', 'LFU_80']:
            self.assertEqual(normalize_model(raw), 'LFU-80')
        for raw in ['LFU-N110', 'LFUN110', 'LFU-110N', 'LFU-110-N']:
            self.assertEqual(normalize_model(raw), 'LFU-N-110')
        self.assertNotEqual(normalize_model('LFN-80'), normalize_model('LFU-80'))
        for raw in ['80', '徕富80吨', 'LFU-80 OR 1=1', '', None]:
            self.assertIsNone(normalize_model(raw))

    def test_missing_model_does_not_invent_series_or_stock(self):
        response = self.tools.lookup_parts_stock()
        self.assertEqual(response['status'], 'missing_parameters')
        self.assertEqual(response['missing'], ['model'])
        self.assertNotIn('parts', response)
        self.assertEqual(self.tools.lookup_parts_stock('80')['status'], 'invalid_parameters')

    def test_demo_inventory_is_exact_model_scoped_and_preserves_zero_stock(self):
        response = self.tools.lookup_parts_stock('LFU80', '滤芯')
        self.assertTrue(response['demo'])
        self.assertEqual(response['data_label'], DATA_LABEL)
        self.assertEqual(len(response['parts']), 1)
        self.assertEqual(response['parts'][0]['stock'], 0)
        self.assertEqual(response['parts'][0]['model'], 'LFU-80')
        other = self.tools.lookup_parts_stock('LFU110N', '滤芯')
        self.assertEqual(other['parts'][0]['model'], 'LFU-N-110')
        self.assertEqual(other['parts'][0]['stock'], 4)
        missing = self.tools.lookup_parts_stock('LFU-160', '滤芯')
        self.assertEqual(missing['status'], 'not_found')
        self.assertEqual(missing['parts'], [])

    def test_history_only_returns_fictional_matching_devices(self):
        response = self.tools.lookup_device_history('LFU-80')
        self.assertEqual(response['status'], 'ok')
        self.assertTrue(response['demo'])
        self.assertEqual(response['devices'][0]['device_id'], 'DEMO-LFU80-01')
        self.assertTrue(all(d['model'] == 'LFU-80' for d in response['devices']))
        self.assertTrue(response['devices'][0]['repairs'])
        self.assertIn('演示记录', response['devices'][0]['repairs'][0]['outcome'])
        self.assertEqual(self.tools.lookup_device_history('LFN-160', 'DEMO-LFU80-01')['status'], 'not_found')
        self.assertEqual(self.tools.lookup_device_history(device_id='DEV-001')['status'], 'not_found')
        self.assertEqual(self.tools.lookup_device_history()['status'], 'missing_parameters')

    def test_unknown_provider_result_is_not_invented_when_read_times_out(self):
        class SlowProvider:
            def lookup_parts_stock(self, *args):
                time.sleep(.2)
                return [{'stock': 999}]
            def lookup_device_history(self, *args):
                raise TimeoutError('secret connection detail must not escape')
        tools = BusinessTools(self.store, provider=SlowProvider(), read_timeout=.01)
        tools.prepare()
        started = time.perf_counter()
        response = tools.lookup_parts_stock('LFU-80')
        self.assertLess(time.perf_counter() - started, .15)
        self.assertEqual(response['status'], 'timeout')
        self.assertEqual(response['parts'], [])
        self.assertTrue(response['retryable'])
        result = tools.lookup_device_history('LFU-80')
        self.assertEqual(result['status'], 'timeout')
        self.assertNotIn('secret', json.dumps(result))
        time.sleep(.21)  # Complete the finite read before its temporary DB disappears.

    def test_draft_is_immutable_and_does_not_create_or_reserve(self):
        context = self.context(device_id='DEMO-LFU80-01')
        response = self.draft(context, observations=[{'text': '屏幕亮着', 'kind': 'reported'}],
                              part_id='DEMO-P-LFU80-FILTER', idempotency_key='request-0001')
        self.assertEqual(response['status'], 'awaiting_confirmation')
        self.assertTrue(response['requires_confirmation'])
        self.assertEqual(response['draft']['model'], 'LFU-80')
        self.assertEqual(response['draft']['requested_part']['stock'], 0)
        self.assertEqual(self.count('demo_service_tickets'), 0)
        self.assertNotIn('owner', response['draft'])
        self.assertEqual(self.tools.lookup_parts_stock('LFU-80', '滤芯')['parts'][0]['stock'], 0)
        repeated = self.draft(context, observations=[{'text': '屏幕亮着', 'kind': 'reported'}],
                              part_id='DEMO-P-LFU80-FILTER', idempotency_key='request-0001')
        self.assertEqual(response['draft_id'], repeated['draft_id'])
        self.assertTrue(repeated['reused'])
        conflicting = self.tools.prepare_service_ticket('visitor-a', 'thread-a', context['context_token'],
                                                        symptom='另一个不同的症状', idempotency_key='request-0001')
        self.assertEqual(conflicting['status'], 'idempotency_conflict')
        self.assertEqual(self.count('demo_service_drafts'), 1)

    def test_model_cannot_confirm_and_explicit_confirmation_is_idempotent(self):
        names = [t['function']['name'] for t in TOOL_DEFINITIONS]
        self.assertEqual(names, ['lookup_parts_stock', 'lookup_device_history', 'prepare_service_ticket'])
        context = self.context()
        draft = self.draft(context)
        for choice in [False, None, 1, 'true']:
            result = self.tools.confirm_service_ticket('visitor-a', 'thread-a', draft['draft_id'], context['context_token'], confirmed=choice)
            self.assertEqual(result['status'], 'confirmation_required')
        self.assertEqual(self.count('demo_service_tickets'), 0)
        first = self.tools.confirm_service_ticket('visitor-a', 'thread-a', draft['draft_id'], context['context_token'], confirmed=True)
        second = self.tools.confirm_service_ticket('visitor-a', 'thread-a', draft['draft_id'], context['context_token'], confirmed=True)
        self.assertEqual(first['status'], 'created')
        self.assertTrue(first['ticket']['demo'])
        self.assertEqual(first['ticket']['status'], 'open')
        self.assertEqual(first['ticket_id'], second['ticket_id'])
        self.assertFalse(first['reused'])
        self.assertTrue(second['reused'])
        self.assertEqual(self.count('demo_service_tickets'), 1)

    def test_other_visitor_or_thread_cannot_get_or_confirm_a_draft(self):
        context = self.context()
        draft = self.draft(context)
        for owner, thread in [('visitor-b', 'thread-a'), ('visitor-a', 'thread-b')]:
            self.assertEqual(self.tools.get_draft(owner, thread, draft['draft_id'])['status'], 'not_found')
            response = self.tools.confirm_service_ticket(owner, thread, draft['draft_id'], context['context_token'], confirmed=True)
            self.assertEqual(response['status'], 'not_found')
        result = self.tools.confirm_service_ticket('visitor-a', 'thread-a', draft['draft_id'], context['context_token'], confirmed=True)
        self.assertEqual(self.tools.get_ticket('visitor-b', 'thread-a', result['ticket_id'])['status'], 'not_found')

    def test_model_change_or_same_model_device_switch_invalidates_old_draft(self):
        for new_model in ['LFN-160', 'LFU-80']:
            with self.subTest(new_model=new_model):
                context = self.context(device_id='DEMO-LFU80-01', force_new=True)
                draft = self.draft(context)
                changed = self.context(new_model, force_new=True)
                self.assertNotEqual(context['context_token'], changed['context_token'])
                self.assertEqual(changed['device_id'], '')
                for token in [context['context_token'], changed['context_token']]:
                    response = self.tools.confirm_service_ticket('visitor-a', 'thread-a', draft['draft_id'], token, confirmed=True)
                    self.assertEqual(response['status'], 'stale_context')
        self.assertEqual(self.count('demo_service_tickets'), 0)

    def test_unknown_model_correction_invalidates_previous_draft(self):
        context = self.context()
        draft = self.draft(context)
        unknown = self.context('', force_new=True)
        self.assertEqual(unknown['model'], '')
        self.assertEqual(unknown['status'], 'missing_parameters')
        self.assertNotEqual(unknown['context_token'], context['context_token'])
        response = self.tools.confirm_service_ticket('visitor-a', 'thread-a', draft['draft_id'], context['context_token'], confirmed=True)
        self.assertEqual(response['status'], 'stale_context')
        self.assertEqual(self.draft(unknown)['status'], 'missing_parameters')

    def test_draft_rejects_part_or_device_from_another_model(self):
        self.assertEqual(self.context(device_id='DEMO-LFN160-01')['status'], 'invalid_parameters')
        context = self.context()
        response = self.draft(context, part_id='DEMO-P-LFN160-FILTER')
        self.assertEqual(response['status'], 'invalid_parameters')
        self.assertEqual(self.count('demo_service_drafts'), 0)

    def test_invalid_switch_parameters_do_not_leave_an_old_draft_confirmable(self):
        for kwargs in [{'model': '不知道', 'force_new': True},
                       {'model': 'LFU-80', 'device_id': 'DEMO-LFN160-01', 'force_new': True}]:
            with self.subTest(kwargs=kwargs):
                context = self.context(force_new=True)
                draft = self.draft(context)
                changed = self.tools.set_context('visitor-a', 'thread-a', **kwargs)
                self.assertEqual(changed['status'], 'invalid_parameters')
                self.assertNotEqual(changed['context_token'], context['context_token'])
                result = self.tools.confirm_service_ticket('visitor-a', 'thread-a', draft['draft_id'], context['context_token'], confirmed=True)
                self.assertEqual(result['status'], 'stale_context')
        self.assertEqual(self.count('demo_service_tickets'), 0)

    def test_missing_symptom_invalid_observation_and_expiry_never_create_ticket(self):
        context = self.context()
        missing = self.tools.prepare_service_ticket('visitor-a', 'thread-a', context['context_token'])
        self.assertEqual(missing['status'], 'missing_parameters')
        self.assertEqual(self.draft(context, observations=['x' * 301])['status'], 'invalid_parameters')
        self.assertEqual(self.draft(context, observations=[{'text': '报告', 'kind': 'confirmed_cause'}])['status'], 'invalid_parameters')
        draft = self.draft(context)
        self.now += 1801
        response = self.tools.confirm_service_ticket('visitor-a', 'thread-a', draft['draft_id'], context['context_token'], confirmed=True)
        self.assertEqual(response['status'], 'draft_unavailable')
        self.assertEqual(self.count('demo_service_tickets'), 0)

    def test_repeated_confirmation_across_instances_and_threads_creates_one_ticket(self):
        context = self.context()
        draft = self.draft(context)
        path = self.store.path
        def confirm(_):
            # Simulate multiple application instances, not a shared Python lock.
            tool = BusinessTools(Store(path), clock=lambda: self.now)
            return tool.confirm_service_ticket('visitor-a', 'thread-a', draft['draft_id'], context['context_token'], confirmed=True)
        with ThreadPoolExecutor(max_workers=6) as executor:
            results = list(executor.map(confirm, range(6)))
        self.assertTrue(all(r['status'] == 'created' for r in results))
        self.assertEqual(len({r['ticket_id'] for r in results}), 1)
        self.assertEqual(sum(r['reused'] is False for r in results), 1)
        self.assertEqual(self.count('demo_service_tickets'), 1)

    def test_demo_initialization_preserves_existing_business_and_customer_records(self):
        self.tools.prepare()
        self.store.remember('private-existing', 'PRESS', '', 'existing question', 'existing answer')
        with self.store.connect() as c:
            c.execute('UPDATE demo_business_parts SET stock=? WHERE part_id=?', (2, 'DEMO-P-LFU80-BUTTON'))
        other = BusinessTools(Store(self.store.path))
        self.assertEqual(other.lookup_parts_stock('LFU-80', '按钮')['parts'][0]['stock'], 2)
        self.assertEqual(len(self.store.history('private-existing', 'PRESS', '')), 1)
        self.assertEqual(self.count('demo_business_parts'), 5)


@unittest.skipUnless(os.environ.get('TEST_POSTGRES_URL'), 'Set TEST_POSTGRES_URL for an isolated PostgreSQL business-tools contract')
class BusinessPostgresTests(unittest.TestCase):
    def test_draft_confirmation_ownership_and_idempotency(self):
        import psycopg
        from psycopg import sql
        from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode, quote
        base = os.environ['TEST_POSTGRES_URL']
        schema = 'business_test_' + uuid.uuid4().hex
        with psycopg.connect(base, autocommit=True) as c:
            c.execute(sql.SQL('CREATE SCHEMA {}').format(sql.Identifier(schema)))
        try:
            parts = urlsplit(base)
            query = dict(parse_qsl(parts.query));query['options'] = '-c search_path=' + schema
            url = urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query, quote_via=quote), parts.fragment))
            with patch.dict(os.environ, {'DATABASE_URL': url, 'VERCEL': '1'}):
                tool = BusinessTools(Store())
                self.assertEqual(tool.lookup_parts_stock('LFU-80')['status'], 'ok')
                context = tool.set_context('owner', 'thread', 'LFU80')
                draft = tool.prepare_service_ticket('owner', 'thread', context['context_token'], symptom='合成测试故障')
                self.assertEqual(tool.confirm_service_ticket('other', 'thread', draft['draft_id'], context['context_token'], confirmed=True)['status'], 'not_found')
                first = tool.confirm_service_ticket('owner', 'thread', draft['draft_id'], context['context_token'], confirmed=True)
                second = BusinessTools(Store()).confirm_service_ticket('owner', 'thread', draft['draft_id'], context['context_token'], confirmed=True)
                self.assertEqual(first['ticket_id'], second['ticket_id'])
        finally:
            with psycopg.connect(base, autocommit=True) as c:
                c.execute(sql.SQL('DROP SCHEMA {} CASCADE').format(sql.Identifier(schema)))
