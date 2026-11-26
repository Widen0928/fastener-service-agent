import json
import unittest
from unittest.mock import Mock
from model_client import chat


class NativeModelTests(unittest.TestCase):
    def test_ollama_tool_conversion_and_thinking_control(self):
        client = Mock()
        client.post.return_value.json.return_value = {
            'message': {'content': '最终回答', 'thinking': 'internal', 'tool_calls': [
                {'function': {'name': 'search_manual', 'arguments': {'query': '头裂'}}}]},
            'prompt_eval_count': 20, 'eval_count': 10}
        messages = [{'role': 'assistant', 'content': None, 'tool_calls': [
            {'id': 'first', 'function': {'name': 'search_manual', 'arguments': '{"query":"头裂"}'}}]},
            {'role': 'tool', 'tool_call_id': 'first', 'content': 'data'}]
        before = json.dumps(messages)
        result = chat(client, {'provider': 'ollama', 'base': 'http://127.0.0.1:11434/v1', 'model': 'qwen3:4b'}, messages, [])
        url = client.post.call_args.args[0]
        payload = client.post.call_args.kwargs['json']
        self.assertEqual(url, 'http://127.0.0.1:11434/api/chat')
        self.assertIs(payload['think'], False)
        self.assertEqual(payload['messages'][1]['tool_name'], 'search_manual')
        self.assertIsInstance(payload['messages'][0]['tool_calls'][0]['function']['arguments'], dict)
        self.assertEqual(json.dumps(messages), before)
        answer = result['choices'][0]['message']
        self.assertNotIn('thinking', answer)
        self.assertEqual(answer['content'], '最终回答')
        self.assertEqual(json.loads(answer['tool_calls'][0]['function']['arguments']), {'query': '头裂'})

    def test_local_final_schema_and_invalid_output(self):
        client = Mock()
        client.post.return_value.json.return_value = {'message': {'content': json.dumps({
            'first_check': '核对料批', 'basis': '公开资料[1]', 'needed_information': '机型'})}}
        config = {'provider': 'ollama', 'base': 'http://localhost:11434/v1', 'model': 'fastener-qwen3:4b'}
        result = chat(client, config, [{'role': 'user', 'content': '怎么查？'}])
        self.assertIn('format', client.post.call_args.kwargs['json'])
        self.assertEqual(result['choices'][0]['message']['content'], '先查：核对料批\n\n依据：公开资料[1]\n\n需补充：机型')
        client.post.return_value.json.return_value = {'message': {'content': 'invalid narration'}}
        with self.assertRaises(ValueError):
            chat(client, config, [{'role': 'user', 'content': '怎么查？'}])

    def test_agent_finishes_from_tool_results_in_constrained_call(self):
        client = Mock()
        client.post.return_value.json.side_effect = [
            {'message': {'content': 'planning text'}},
            {'message': {'content': json.dumps({'first_check': '料批', 'basis': '[1]', 'needed_information': '型号'})}}]
        config = {'provider': 'ollama', 'base': 'http://localhost:11434/v1', 'model': 'fastener-qwen3:4b'}
        messages = [{'role': 'user', 'content': '头部开裂'}, {'role': 'tool', 'tool_call_id': 't', 'content': '核对料批'}]
        result = chat(client, config, messages, [])
        self.assertNotIn('planning text', result['choices'][0]['message']['content'])
        self.assertEqual(client.post.call_count, 2)
        self.assertNotIn('tools', client.post.call_args.kwargs['json'])
