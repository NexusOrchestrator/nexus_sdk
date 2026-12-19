import json
import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
import zipfile

from nexus_sdk import (BusinessError, Model, TransactionalAutomation, TransientError,
                       ValidationError, robot)
from nexus_sdk.testing import run_robot
import test_sdk


QUEUES = {'input': {'id': '1', 'name': 'entrada'}, 'message': {'id': 'm1', 'payload': {}}}


@dataclass
class Output(Model):
    count: int


class TransactionTests(unittest.TestCase):
    def test_success_and_empty_queue(self):
        events = []

        @robot
        class Bot(TransactionalAutomation):
            output_model = Output

            def process_transaction(self, ctx, transaction):
                events.append(transaction.id)
                events.append(ctx.queues.consume())
                return Output(1)

            def on_success(self, ctx, transaction, result):
                events.append(result)

            def teardown(self, ctx):
                events.append('closed')

        self.assertEqual(run_robot(Bot, queues=QUEUES).result, {'count': 1})
        self.assertEqual(run_robot(Bot).result, {})
        self.assertEqual(events, ['m1', None, {'count': 1}, 'closed', 'closed'])

    def test_failure_hooks_and_resource_order(self):
        events = []

        @contextmanager
        def connection(name):
            try:
                yield name
            except Exception as error:
                events.append((name, type(error)))
                raise

        @robot
        class Bot(TransactionalAutomation):
            output_model = Output

            def setup(self, ctx):
                ctx.use(connection('first'))
                ctx.use(connection('second'))

            def process_transaction(self, ctx, transaction):
                if ctx.inputs['invalid']:
                    return {'count': '1'}
                raise TransientError('unavailable')

            def on_business_error(self, ctx, transaction, error):
                events.append('business')
                raise ValueError('secondary')

            def on_system_error(self, ctx, transaction, error):
                events.append('system')

            def teardown(self, ctx):
                events.append('teardown')
                raise RuntimeError('cleanup')

        for error, hook in [(ValidationError, 'business'), (TransientError, 'system')]:
            events.clear()
            with self.assertRaises(error):
                run_robot(Bot, queues=QUEUES, inputs={'invalid': hook == 'business'})
            self.assertEqual(events, [hook, 'teardown', ('second', error), ('first', error)])

    def test_closing_resources_cannot_hide_primary_failure(self):
        @contextmanager
        def resource():
            try:
                yield
            finally:
                raise RuntimeError('secondary')

        @robot
        def bot(ctx):
            ctx.use(resource())
            raise BusinessError('original')

        with self.assertRaisesRegex(BusinessError, 'original'):
            run_robot(bot)

    def test_concurrent_results(self):
        barrier = threading.Barrier(2, timeout=5)

        @robot
        def bot(ctx):
            return ctx.inputs

        def run(number):
            run_robot(bot, inputs={'id': number})
            barrier.wait()
            return bot.result['id']

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(list(pool.map(run, [1, 2])), [1, 2])
        self.assertFalse(bot.executed)


class LocalTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.cli = test_sdk.SDKTests().cli

    def test_templates(self):
        for template in ('simple', 'transactional', 'web', 'sap'):
            project = self.root / template
            result = self.cli('init', project, '--template', template)
            self.assertEqual(result.returncode, 0, result.stderr)
            test = subprocess.run([sys.executable, '-m', 'unittest', 'discover', '-s', 'tests'],
                                  cwd=project, text=True, capture_output=True)
            self.assertEqual(test.returncode, 0, test.stderr)
            package = self.cli('package', cwd=project)
            self.assertEqual(package.returncode, 0, package.stderr)
            if template == 'transactional':
                run = self.cli('run', '--fixtures', 'fixtures.json', cwd=project)
                self.assertEqual(run.returncode, 0, run.stderr)
                self.assertEqual(json.loads(run.stdout)['id'], 'm1')

    def test_local_failure_and_zip_contents(self):
        project = self.root / 'bot'
        self.cli('init', project)
        (project / 'fixtures.json').write_text('{"credentials": {"pin": "X9Z"}}')
        (project / 'bot.py').write_text("""from nexus_sdk import robot, BusinessError
@robot
def bot(ctx):
    pin = ctx.credential('pin')
    with ctx.step('Login ' + pin):
        ctx.artifact_path('proof.txt').write_text('evidence')
        raise BusinessError(pin)
""")
        for _ in range(2):
            run = self.cli('run', '--fixtures', 'fixtures.json', '--debug', cwd=project)
            self.assertEqual(run.returncode, 1)
            self.assertNotIn('X9Z', run.stderr)
            self.assertIn('Traceback', run.stderr)
        reports = list(project.glob('artifacts/*/report.json'))
        self.assertEqual(len(reports), 2)
        report = json.loads(reports[0].read_text())
        self.assertEqual(report['error']['code'], 'BUSINESS_ERROR')
        self.assertEqual(report['events'][-1]['status'], 'failed')
        self.assertEqual(report['events'][-1]['name'], 'Login ***')
        self.assertTrue((reports[0].parent / 'files/proof.txt').is_file())
        package = self.cli('package', cwd=project)
        with zipfile.ZipFile(json.loads(package.stdout)['file']) as archive:
            self.assertNotIn('fixtures.json', archive.namelist())
            self.assertFalse(any(name.startswith('artifacts/') for name in archive.namelist()))

    def test_async_methods_rejected_before_import(self):
        project = self.root / 'bot'
        self.cli('init', project)
        for method in ('setup', 'run', 'teardown', 'process_transaction', 'on_success'):
            (project / 'bot.py').write_text(f'@robot\nclass Bot(TransactionalAutomation):\n    async def {method}(self, ctx): pass\n')
            validation = self.cli('validate', '--strict', cwd=project)
            self.assertEqual(validation.returncode, 1)
            self.assertIn(method, validation.stderr)

    def test_remote_step_json(self):
        script = self.root / 'bot.py'
        script.write_text("""from nexus_sdk import robot
@robot
def bot(ctx):
    with ctx.step('Ler'):
        return {}
""")
        run = subprocess.run([sys.executable, '-I', '-m', 'nexus_sdk.runtime', '--script', str(script)],
                             capture_output=True, text=True, env={**os.environ, 'NEXUS_EXECUTION_ID': 'exec-1'})
        self.assertEqual(run.returncode, 0, run.stderr)
        events = [json.loads(line) for line in run.stderr.splitlines() if line.startswith('{')]
        self.assertEqual([e['status'] for e in events], ['started', 'completed'])
        self.assertEqual(events[0]['execution_id'], 'exec-1')
