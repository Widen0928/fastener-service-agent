"""Run unit tests and both dialogue surfaces without network or production data."""
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]

def main():
    with tempfile.TemporaryDirectory(prefix='fastener-offline-') as temporary:
        target = Path(temporary) / 'project'
        shutil.copytree(ROOT, target, ignore=shutil.ignore_patterns(
            '.git', '.env', '.env.*', '.venv', 'runtime', '__pycache__', 'node_modules', '.vercel'))
        os.chdir(target)
        sys.path.insert(0, str(target))
        for key in ['DATABASE_URL','POSTGRES_URL','VERCEL','VERCEL_ENV','PILOT_DAILY_ASK_LIMIT','PILOT_PUBLIC_ACCESS','PILOT_TRIAL_ACCESS']:
            os.environ.pop(key,None)
        os.environ.update(LLM_API_KEY='offline-not-real', LLM_PROVIDER='deepseek', LLM_BASE_URL='https://api.deepseek.com', FREE_MODEL_ONLY='0', PILOT_ALLOW_PAID_MODEL='1', FEEDBACK_SMTP_HOST='')
        def blocked(*args, **kwargs):
            raise RuntimeError('Offline verification: external network blocked')
        socket.socket.connect = blocked
        socket.create_connection = blocked
        tests = unittest.TextTestRunner().run(unittest.defaultTestLoader.discover('tests'))
        sys.path.insert(0, str(target / 'evals/dialogue'))
        from provider import call_api
        results = []
        for surface in ('admin', 'pilot'):
            for scenario in json.loads((target / 'evals/dialogue/cases.json').read_text()):
                result = call_api('', {'config': {'mode': 'offline', 'surface': surface}}, {'vars': {'scenario': scenario}})
                script = "const fs=require('fs');const grade=require('./evals/dialogue/assertions.cjs');process.stdout.write(JSON.stringify(grade(fs.readFileSync(0,'utf8'))));"
                grade = json.loads(subprocess.check_output(['node', '-e', script], input=result['output'], text=True))
                results.append({'surface': surface, 'case': scenario['id'], 'grade': grade})
                print(surface, scenario['id'], grade['pass'], grade['reason'])
        passed = tests.wasSuccessful() and all(r['grade']['pass'] for r in results)
        print(json.dumps({'unit_tests': tests.testsRun, 'scenarios': len(results), 'passed': passed}))
        return 0 if passed else 1

if __name__ == '__main__':
    sys.exit(main())
