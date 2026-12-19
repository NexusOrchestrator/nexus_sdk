import json
from . import __version__

# The scaffold must always follow the installed SDK package version. Never keep
# a second manually maintained SDK version here.
SDK_VERSION = __version__
SDK_RUNTIME_MIN = '0.4.0'
SDK_REQUIREMENT = f'nexus-sdk @ https://github.com/NexusOrchestrator/nexus_sdk/archive/refs/tags/v{SDK_VERSION}.zip'
SDK_GITIGNORE = '.venv/\n__pycache__/\nresult.json\n.env\n*.local.json\nfixtures.json\nartifacts/\ndist/\n'
TEMPLATES = ('simple', 'transactional', 'web', 'sap')

BOT = '''from dataclasses import dataclass
from nexus_sdk import Automation, Context, Model, RobotError, robot


@dataclass
class Entrada(Model):
    name: str


@dataclass
class Saida(Model):
    message: str
    processed: int


@robot
class MeuBot(Automation):
    input_model = Entrada
    output_model = Saida

    def run(self, ctx: Context):
        with ctx.step("Processar entrada"):
            nome = ctx.params.name
            if not nome.strip():
                raise RobotError("Informe um nome não vazio no parâmetro name.")
            ctx.log.info("Iniciando automação")
            return {"message": f"Olá, {nome}!", "processed": 1}
'''

TRANSACTIONAL = '''from nexus_sdk import TransactionalAutomation, robot


@robot
class MeuBot(TransactionalAutomation):
    def process_transaction(self, ctx, transaction):
        ctx.log.info("Processando mensagem %s", transaction.id)
        return {"processed": 1, "id": transaction.id}
'''

WEB = '''from nexus_sdk import Automation, robot
from nexus_sdk.web import Browser


@robot
class MeuBot(Automation):
    def setup(self, ctx):
        self.browser = ctx.use(Browser())

    def run(self, ctx):
        with ctx.step("Consultar título"):
            page = self.browser.open(ctx.require_input("url", str))
            return {"title": page.native.title()}
'''

SAP = '''from nexus_sdk import Automation, robot
from nexus_sdk.sap import SapGui


@robot
class MeuBot(Automation):
    def setup(self, ctx):
        self.session = SapGui.connect()

    def run(self, ctx):
        with ctx.step("Consultar status do SAP"):
            return self.session.status()
'''

TEST = '''import unittest
from unittest.mock import patch
from bot import MeuBot
from nexus_sdk.testing import run_robot


class BotTests(unittest.TestCase):
    def test_processa_entrada(self):
'''

TEST_CASES = {
    'simple': '''        response = run_robot(MeuBot, inputs={"name": "Teste"})
        self.assertEqual(response.result["processed"], 1)
''',
    'transactional': '''        queues = {"input": {"id": "1", "name": "entrada"},
                  "message": {"id": "m1", "payload": {}}}
        response = run_robot(MeuBot, queues=queues)
        self.assertEqual(response.result, {"processed": 1, "id": "m1"})
''',
    'web': '''        with patch("bot.Browser") as browser:
            page = browser.return_value.__enter__.return_value.open.return_value
            page.native.title.return_value = "Teste"
            response = run_robot(MeuBot, inputs={"url": "about:blank"})
            self.assertEqual(response.result, {"title": "Teste"})
            browser.return_value.__exit__.assert_called_once()
''',
    'sap': '''        with patch("bot.SapGui.connect") as connect:
            connect.return_value.status.return_value = {"text": "OK"}
            self.assertEqual(run_robot(MeuBot).result, {"text": "OK"})
''',
}


def init_project(path, template='simple'):
    bot = {'simple': BOT, 'transactional': TRANSACTIONAL, 'web': WEB, 'sap': SAP}[template]
    inputs = {}
    queues = {}
    requirement = SDK_REQUIREMENT
    notes = ''
    config = ''
    minimum = SDK_RUNTIME_MIN if template == 'simple' else '0.5.0'
    if template == 'simple':
        inputs = {'name': 'Minha empresa'}
    if template == 'transactional':
        queues['input'] = {'id': '1', 'name': 'entrada', 'message': {'id': 'm1', 'payload': {}}}
        config = '\n[queues]\ninput = "entrada"\n'
        notes = 'Vincule a fila de entrada chamada `entrada` no Nexus.'
    if template in ('web', 'sap'):
        requirement = requirement.replace('nexus-sdk @', f'nexus-sdk[{template}] @')
    if template == 'web':
        inputs = {'url': 'data:text/html,<title>Nexus</title>'}
        notes = 'Instale o Chromium com `python -m playwright install chromium`.'
    if template == 'sap':
        config = 'platforms = ["Windows"]\n'
        notes = 'Abra uma sessão no SAP GUI para Windows com Scripting habilitado.'

    path.mkdir(parents=True, exist_ok=False)
    (path / 'tests').mkdir()
    fixtures = {'inputs': inputs, 'environment': {}, 'credentials': {}, 'queues': queues}
    files = {
        'bot.py': bot,
        'tests/test_bot.py': TEST + TEST_CASES[template],
        'nexus.toml': (f'name = {json.dumps(path.resolve().name, ensure_ascii=False)}\n'
                       'entrypoint = "bot.py"\nversion = "1.0.0"\ncredentials = []\n\n'
                       f'[runtime]\npython = "3.12"\nsdk_min = "{minimum}"\n' + config),
        'inputs.json': json.dumps(inputs, ensure_ascii=False) + '\n',
        'fixtures.json': json.dumps(fixtures, ensure_ascii=False, indent=2) + '\n',
        'requirements.txt': requirement + '\n# Adicione abaixo apenas as bibliotecas usadas pelo seu bot.\n',
        '.gitignore': SDK_GITIGNORE,
        'README.md': f'''# Framework Nexus

Instale as dependências com `python -m pip install -r requirements.txt`.
{notes}

```sh
python -m unittest discover -s tests
nexus run --fixtures fixtures.json
nexus package
```

Cada execução local grava o relatório e as evidências em `artifacts/`.
Use apenas dados fictícios nos testes.
''',
    }
    for name, content in files.items():
        (path / name).write_text(content, encoding='utf-8')
