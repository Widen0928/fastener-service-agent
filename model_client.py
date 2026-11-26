"""Small provider adapter; local Ollama uses its native thinking controls."""
import copy
import json
import uuid
from model_config import options


def chat(client, config, messages, tools=None):
    if config['provider'] != 'ollama':
        payload = {'model': config['model'], 'messages': messages,
                   'temperature': 0, 'max_tokens': 1200, **options(config)}
        if tools is not None:
            payload['tools'] = tools
        response = client.post(config['base'] + '/chat/completions',
                               headers={'Authorization': 'Bearer ' + config['key']}, json=payload)
        response.raise_for_status()
        return response.json()

    native = copy.deepcopy(messages)
    # Qwen3's published soft switch also helps model packages whose metadata
    # advertises thinking-only. Keep it out of the saved user conversation.
    if config['model'].lower().startswith('qwen3:'):
        for message in reversed(native):
            if message['role'] == 'user':
                message['content'] += '\n/no_think'
                break
    names = {}
    for message in native:
        for call in message.get('tool_calls') or []:
            names[call['id']] = call['function']['name']
            arguments = call['function'].get('arguments') or '{}'
            call['function']['arguments'] = json.loads(arguments) if isinstance(arguments, str) else arguments
        if message['role'] == 'tool':
            message['tool_name'] = names.get(message.get('tool_call_id'), '')
        if message.get('content') is None:
            message['content'] = ''
    payload = {'model': config['model'], 'messages': native,
               'stream': False, 'think': False,
               'options': {'temperature': 0, 'num_predict': 600 if tools is not None else 900, 'num_ctx': 8192}}
    if tools is not None:
        payload['tools'] = tools
    else:
        # A small local model may keep narrating despite thinking controls.
        # Constrain the final response, rather than exposing that narration.
        payload['format'] = {'type': 'object', 'properties': {
            key: {'type': 'string', 'maxLength': 300}
            for key in ['first_check', 'basis', 'needed_information']},
            'required': ['first_check', 'basis', 'needed_information'],
            'additionalProperties': False}
    base = config['base'].removesuffix('/v1')
    response = client.post(base + '/api/chat', json=payload)
    response.raise_for_status()
    data = response.json()
    message = data['message']
    calls = []
    for call in message.get('tool_calls') or []:
        arguments = call['function'].get('arguments') or {}
        calls.append({'id': 'call_' + uuid.uuid4().hex, 'type': 'function',
                      'function': {'name': call['function']['name'],
                                   'arguments': json.dumps(arguments, ensure_ascii=False) if not isinstance(arguments, str) else arguments}})
    # Only final content enters chat/history; native thinking is never displayed.
    content = message.get('content', '')
    if '</think>' in content:
        content = content.rsplit('</think>', 1)[-1].strip()
    elif '<think>' in content:
        content = ''
    if tools is not None and not calls:
        # Finish in a separate constrained generation with actual tool results.
        # Never parse or display a model's free-form planning as the final reply.
        return chat(client, config, messages, tools=None)
    if tools is None:
        try:
            final = json.loads(content)
            fields = ['first_check', 'basis', 'needed_information']
            if not isinstance(final, dict) or any(not isinstance(final.get(k), str) for k in fields):
                raise ValueError('invalid final-answer schema')
            content = '\n\n'.join(label + final[k] for label, k in zip(
                ['先查：', '依据：', '需补充：'], fields))
        except (ValueError, TypeError):
            raise ValueError('本地模型未生成有效的结构化回答，请重试或查看检索原文')
    normalized = {'role': 'assistant', 'content': content}
    if calls:
        normalized['tool_calls'] = calls
    return {'choices': [{'message': normalized}], 'usage': {
        'prompt_tokens': data.get('prompt_eval_count', 0),
        'completion_tokens': data.get('eval_count', 0)}}
