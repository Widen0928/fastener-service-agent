"""Real local-model smoke tests, isolated from application customer records."""
import json
import sys
import tempfile
import time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dotenv import load_dotenv
from service import ROOT, Store, Engine
from model_config import config


def main():
    load_dotenv(ROOT / '.env')
    c = config()
    if c['provider'] != 'ollama' or not c['local']:
        raise SystemExit('This test only permits loopback Ollama.')
    results = []
    with tempfile.TemporaryDirectory() as tmp:
        store = Store(Path(tmp) / 'smoke.db')
        for mode, question in [
            ('rag', '冷镦后头部开裂，换料后才出现，先检查什么？'),
            ('llm', '冷镦后头部开裂，查一下资料告诉我先核对什么。'),
            ('rag', 'E99 对应哪个报警？')]:
            started = time.perf_counter()
            try:
                reply = Engine(store).ask(question, 'COLD-HEADING', mode=mode)
                results.append({'mode': mode, 'question': question, 'answer': reply['answer'],
                    'sources': [{'source': h['source'], 'page': h['page']} for h in reply['citations']],
                    'tools': [t['tool'] for t in reply['trace'] if 'tool' in t],
                    'seconds': round(time.perf_counter() - started, 2), 'jobs_created': len(store.jobs())})
            except Exception as exc:
                results.append({'mode': mode, 'error': type(exc).__name__ + ': ' + str(exc)[:300]})
            print(json.dumps(results[-1], ensure_ascii=False), flush=True)
    (ROOT / 'local_model_validation.json').write_text(json.dumps({
        'model': c['model'], 'provider': 'Ollama native /api/chat',
        'scope': 'Three smoke tests, not a model quality benchmark or physical repair validation.',
        'results': results}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
