"""Reproduce a simulated service workflow without production data or paid APIs.

Default: deterministic guided tools in a temporary SQLite database.
--local-model: additionally test three actual local Ollama tool selections.
This script never imports server/pilot_server, loads .env, or uses DATABASE_URL.
"""
import argparse
from datetime import datetime
import json
from pathlib import Path
import sys
import tempfile
import time
from urllib.parse import urlsplit
from unittest.mock import patch
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def public_result(value):
    """Keep synthetic business evidence, not authorization capabilities."""
    if isinstance(value, list):
        return [public_result(item) for item in value]
    if not isinstance(value, dict):
        return value
    excluded = {'context_token', 'draft_id', 'ticket_id', 'owner', 'thread',
                'id', 'created_at', 'expires_at', 'updated_at', 'request_digest'}
    return {key: public_result(item) for key, item in value.items() if key not in excluded}


def guided_workflow(store):
    from business_agent import run_business_agent
    from business_tools import BusinessTools

    checks = {}
    records = []
    owner, thread = 'synthetic-owner', 'synthetic-workflow'
    tools = BusinessTools(store)
    dialogue = {'intent': 'business', 'device_hint': 'LFU-80', 'facts': {
        'symptom': '停机后观察到漏油',
        'observation_log': [{'text': '停机后油迹仍在', 'kind': 'reported'}]}}

    def run(question, state=dialogue):
        response = run_business_agent(question, [], state, store, owner, thread, mode='guided_demo')
        records.append({'question': question, 'answer': response['answer'],
                        'business': public_result(response['business'])})
        return response

    with patch('model_client.chat', side_effect=AssertionError('guided workflow must not call a model')) as model:
        missing = run('请查滤芯库存', {'intent': 'business', 'device_hint': '', 'facts': {}})
        checks['missing_model_is_requested'] = missing['business']['status'] == 'missing_parameters'
        stock = run('LFU-80查滤芯库存')
        checks['actual_simulated_zero_stock'] = ('0件' in stock['answer'] and stock['business']['demo'])
        history = run('LFU-80演示设备DEMO-LFU80-01的历史维修记录')
        checks['device_history_is_simulated'] = '润滑提示' in history['answer'] and '模拟' in history['answer']
        draft_reply = run('请为刚才的漏油准备售后工单')
        draft = draft_reply['business']['draft']
        checks['draft_awaits_user_confirmation'] = bool(draft and draft['status'] == 'awaiting_confirmation')
        context_token = draft['context_token']
        with store.connect() as connection:
            before = connection.execute('SELECT COUNT(*) FROM demo_service_tickets').fetchone()[0]
        checks['no_ticket_before_confirmation'] = before == 0
        denied = tools.confirm_service_ticket(owner, thread, draft['id'], context_token, False)
        checks['false_does_not_confirm'] = denied['status'] == 'confirmation_required'
        stranger = tools.confirm_service_ticket('different-owner', thread, draft['id'], context_token, True)
        other_thread = tools.confirm_service_ticket(owner, 'different-thread', draft['id'], context_token, True)
        checks['other_visitor_cannot_confirm'] = stranger['status'] == 'not_found'
        checks['other_thread_cannot_confirm'] = other_thread['status'] == 'not_found'
        confirmed = tools.confirm_service_ticket(owner, thread, draft['id'], context_token, True)
        repeated = tools.confirm_service_ticket(owner, thread, draft['id'], context_token, True)
        checks['explicit_confirmation_creates_demo_ticket'] = confirmed['status'] == 'created' and confirmed['ticket']['demo']
        checks['duplicate_confirmation_reuses_one_ticket'] = (repeated['status'] == 'created' and repeated['reused']
                                                              and repeated['ticket_id'] == confirmed['ticket_id'])
        with store.connect() as connection:
            after = connection.execute('SELECT COUNT(*) FROM demo_service_tickets').fetchone()[0]
            stock_after = connection.execute('SELECT stock FROM demo_business_parts WHERE part_id=?',
                                            ('DEMO-P-LFU80-FILTER',)).fetchone()[0]
        checks['exactly_one_demo_ticket'] = after == 1
        checks['confirmation_does_not_reduce_stock'] = stock_after == 0
        context = tools.set_context(owner, thread, 'LFU-80')
        second = tools.prepare_service_ticket(owner, thread, context['context_token'], symptom='另一条合成故障观察')
        tools.set_context(owner, thread, 'LFN-160', force_new=True)
        stale = tools.confirm_service_ticket(owner, thread, second['draft_id'], context['context_token'], True)
        checks['device_switch_invalidates_old_draft'] = stale['status'] == 'stale_context'

        class TimeoutProvider:
            def lookup_parts_stock(self, *arguments):
                raise TimeoutError('synthetic finite provider timeout')

        timeout_tools = BusinessTools(store, provider=TimeoutProvider())
        timeout = timeout_tools.lookup_parts_stock('LFU-80', '滤芯')
        checks['query_timeout_does_not_invent_stock'] = timeout['status'] == 'timeout' and timeout['parts'] == []
        checks['guided_model_calls_are_zero'] = model.call_count == 0
    return {'mode': 'guided_demo', 'scope': 'Synthetic workflow; no model selection is claimed.',
            'checks': checks, 'passed': all(checks.values()), 'records': records,
            'confirmed_ticket': public_result(confirmed['ticket']), 'model_calls': 0}


def local_model_checks(store, model_name):
    import httpx
    import model_client
    from business_agent import run_business_agent
    from business_tools import TOOL_DEFINITIONS

    if not model_name or 'cloud' in model_name.lower():
        raise ValueError('Only an installed local Ollama model is allowed')
    config = {'provider': 'ollama', 'base': 'http://127.0.0.1:11434/v1',
              'model': model_name, 'key': 'local-no-key', 'local': True,
              'ready': True, 'free_only': True}
    original_client = httpx.Client
    original_chat = model_client.chat
    requests = []
    selected = []

    class LoopbackClient(original_client):
        def __init__(self, *arguments, **keywords):
            keywords['trust_env'] = False
            keywords['follow_redirects'] = False
            super().__init__(*arguments, **keywords)

        def post(self, url, *arguments, **keywords):
            parsed = urlsplit(str(url))
            if parsed.scheme != 'http' or parsed.hostname != '127.0.0.1' or parsed.port != 11434:
                raise ValueError('The validator refuses non-local model endpoints')
            if parsed.path != '/api/chat':
                raise ValueError('Unexpected model endpoint')
            started = time.perf_counter()
            response = super().post(url, *arguments, **keywords)
            requests.append({'endpoint': '/api/chat', 'status': response.status_code,
                             'elapsed_ms': round((time.perf_counter() - started) * 1000, 3)})
            return response

    def observe(client, current, messages, tools=None):
        if current['provider'] != 'ollama' or current['base'] != config['base']:
            raise ValueError('The validator refuses paid or remote model configuration')
        response = original_chat(client, current, messages, tools)
        calls = response['choices'][0]['message'].get('tool_calls', [])
        selected.append({'available_tools': [t['function']['name'] for t in tools] if tools else [],
                         'selected_tools': [{'name': item['function']['name'],
                                             'arguments': json.loads(item['function'].get('arguments') or '{}')}
                                            for item in calls],
                         'usage': response.get('usage', {})})
        return response

    cases = [
        {'id': 'parts-stock', 'question': '查询LFU-80润滑滤芯的模拟库存', 'expected_tool': 'lookup_parts_stock',
         'facts': {}},
        {'id': 'device-repairs', 'question': '查询LFU-80演示设备DEMO-LFU80-01的历史维修记录',
         'expected_tool': 'lookup_device_history', 'facts': {}},
        {'id': 'ticket-draft', 'question': 'LFU-80停机后漏油，请准备售后工单草稿',
         'expected_tool': 'prepare_service_ticket', 'facts': {'symptom': '停机后漏油',
            'observation_log': [{'text': '停机后油迹仍在', 'kind': 'reported'}]}}]
    records = []
    with patch('httpx.Client', LoopbackClient), patch('model_client.chat', side_effect=observe):
        for case in cases:
            started = time.perf_counter()
            before, request_before = len(selected), len(requests)
            dialogue = {'intent': 'business', 'device_hint': 'LFU-80', 'facts': case['facts']}
            try:
                response = run_business_agent(case['question'], [], dialogue, store, 'synthetic-owner',
                    case['id'], mode='model', model_config=config)
                business = response['business']
                actual = [row['tool'] for row in business.get('results', [])]
                successful = [row['tool'] for row in business.get('results', [])
                              if row['result']['status'] in ('ok', 'awaiting_confirmation')]
                records.append({'case': case['id'], 'question': case['question'],
                    'expected_tool': case['expected_tool'], 'selected_tools': actual,
                    'passed': case['expected_tool'] in successful,
                    'selection_trace': public_result(selected[before:]),
                    'http_requests': requests[request_before:],
                    'business': public_result(business), 'answer': response['answer'],
                    'elapsed_ms': round((time.perf_counter() - started) * 1000, 3)})
            except Exception as error:
                records.append({'case': case['id'], 'question': case['question'],
                    'expected_tool': case['expected_tool'], 'passed': False,
                    'error_type': type(error).__name__, 'http_requests': requests[request_before:],
                    'selection_trace': public_result(selected[before:]),
                    'elapsed_ms': round((time.perf_counter() - started) * 1000, 3)})
    with store.connect() as connection:
        ticket_count = connection.execute('SELECT COUNT(*) FROM demo_service_tickets').fetchone()[0]
    allowed = [tool['function']['name'] for tool in TOOL_DEFINITIONS]
    return {'mode': 'actual_local_ollama', 'model': model_name, 'provider': 'ollama-local',
            'scope': 'Three synthetic tool-selection smoke cases; not a model benchmark or real repair test.',
            'allowed_tools': allowed, 'confirm_tool_exposed': any('confirm' in name or 'create' in name for name in allowed),
            'case_count': len(records), 'passed': sum(row['passed'] for row in records),
            'http_model_requests': len(requests), 'paid_model_calls': 0,
            'created_tickets_without_confirmation': ticket_count, 'results': records}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--local-model', action='store_true', help='Opt in to actual local Ollama tool selection')
    parser.add_argument('--model', default='fastener-qwen3:4b')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    from service import Store
    captured = datetime.now(ZoneInfo('Asia/Shanghai'))
    with tempfile.TemporaryDirectory(prefix='business-workflow-eval-') as temporary:
        directory = Path(temporary)
        guided = guided_workflow(Store(directory / 'guided.db'))
        local = local_model_checks(Store(directory / 'local-model.db'), args.model) if args.local_model else None
    record = {'captured_at': captured.isoformat(), 'data_origin': 'Explicitly simulated fixtures and user actions.',
              'production_database_used': False, 'dotenv_loaded': False, 'paid_model_calls': 0,
              'guided_workflow': guided, 'local_model': local}
    target = args.output or ROOT / 'runtime/business-eval' / ('workflow-' + captured.strftime('%Y%m%d-%H%M%S') + '.json')
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        raise FileExistsError('The validator does not overwrite an existing report')
    target.write_text(json.dumps(record, ensure_ascii=False, indent=2) + '\n')
    target.chmod(0o600)
    print(json.dumps({'report': str(target), 'guided_checks': len(guided['checks']),
                     'guided_passed': guided['passed'], 'local_model_cases': local['case_count'] if local else 0,
                     'local_model_passed': local['passed'] if local else None,
                     'local_model_requests': local['http_model_requests'] if local else 0,
                     'paid_model_calls': 0}, ensure_ascii=False))
    return 0 if guided['passed'] and (not local or (local['passed'] == local['case_count']
           and not local['confirm_tool_exposed'] and local['created_tickets_without_confirmation'] == 0)) else 1


if __name__ == '__main__':
    raise SystemExit(main())
