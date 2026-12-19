"""Isolated local runner and project entrypoint resolution."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import tomllib

from .core import RobotError, read_object, write_object
from .project import validate_project


def entrypoint(path):
    root = path.resolve()
    with (root / 'nexus.toml').open('rb') as stream:
        config = tomllib.load(stream)
    value = config.get('entrypoint', 'bot.py')
    if not isinstance(value, str):
        raise RobotError('entrypoint deve ser um caminho de arquivo.')
    script = (root / value).resolve()
    if not script.is_relative_to(root) or script.suffix != '.py' or not script.is_file():
        raise RobotError('entrypoint deve apontar para um arquivo Python dentro do projeto.')
    return script


def _default_playwright_browsers_path():
    """Where `playwright install` puts browsers on the real HOME, so isolated runs can still find them."""
    if 'PLAYWRIGHT_BROWSERS_PATH' in os.environ:
        return os.environ['PLAYWRIGHT_BROWSERS_PATH']
    if sys.platform == 'darwin':
        return str(Path.home() / 'Library' / 'Caches' / 'ms-playwright')
    if os.name == 'nt':
        base = os.environ.get('LOCALAPPDATA', str(Path.home() / 'AppData' / 'Local'))
        return str(Path(base) / 'ms-playwright')
    return str(Path(os.environ.get('XDG_CACHE_HOME', str(Path.home() / '.cache'))) / 'ms-playwright')


def _parse_dotenv(path):
    """Minimal KEY=VALUE parser: no interpolation, no multiline values, '#' starts a comment."""
    variables = {}
    for line in path.read_text(encoding='utf-8').splitlines():
        line = line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, _, value = line.partition('=')
        key = key.strip().removeprefix('export ').strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
            value = value[1:-1]
        if key:
            variables[key] = value
    return variables


def _flatten_fixture_queues(queues):
    """fixtures.json nests message under input for readability; the runtime queue context keeps it flat."""
    queues = dict(queues)
    source = queues.get('input')
    if isinstance(source, dict) and 'message' in source:
        source = dict(source)
        queues['message'] = source.pop('message')
        queues['input'] = source
    return queues


def run_local(args):
    script = entrypoint(args.project)
    fixtures = read_object(args.fixtures, limit=512 * 1024) if args.fixtures else {}
    for field in ('inputs', 'credentials', 'queues', 'environment'):
        if not isinstance(fixtures.get(field, {}), dict):
            raise RobotError(f'O campo {field} do fixture deve ser um objeto JSON.')
    inputs = read_object(args.inputs) if args.inputs else fixtures.get('inputs', {})
    validate_project(args.project, credentials=fixtures.get('credentials', {}), queues=fixtures.get('queues', {}))
    if args.output and args.output.resolve() in {script, args.inputs.resolve() if args.inputs else script, (args.project / 'nexus.toml').resolve()}:
        raise RobotError('O resultado não pode sobrescrever o código, parâmetros ou configuração.')
    protected = {script, (args.project / 'nexus.toml').resolve()}
    protected.update(value.resolve() for value in (args.inputs, args.fixtures) if value)
    for output in (args.output, args.publications_output):
        if output and (output.resolve() in protected or output.suffix.lower() != '.json'):
            raise RobotError('Use um arquivo JSON de saída diferente dos arquivos de entrada/configuração.')
    if args.output and args.publications_output and args.output.resolve() == args.publications_output.resolve():
        raise RobotError('Resultado e publicações precisam de arquivos distintos.')
    dotenv_path = args.project / '.env'
    bot_environment = _parse_dotenv(dotenv_path) if dotenv_path.is_file() else {}
    bot_environment.update({key: str(value) for key, value in fixtures.get('environment', {}).items()})
    root = args.project.resolve() / 'artifacts'
    if root.is_symlink():
        raise RobotError('A pasta artifacts não pode ser um link simbólico.')
    root.mkdir(mode=0o700, exist_ok=True)
    run_dir = Path(tempfile.mkdtemp(prefix='run-', dir=root))
    artifacts = run_dir / 'files'
    artifacts.mkdir(mode=0o700)
    print(f'Artefatos e relatório: {run_dir}', file=sys.stderr)
    with tempfile.TemporaryDirectory(prefix='nexus-local-') as directory:
        work = Path(directory)
        source = work / 'inputs.json'
        result_file = work / 'result.json'
        secrets_file = work / 'secrets.json'
        queue_file = work / 'queues.json'
        write_object(source, inputs)
        write_object(secrets_file, fixtures.get('credentials', {}), limit=256 * 1024)
        write_object(queue_file, _flatten_fixture_queues(fixtures.get('queues', {})))
        environment = {key: os.environ[key] for key in ('PATH', 'SYSTEMROOT', 'WINDIR', 'LANG') if key in os.environ}
        environment.update(bot_environment)
        environment.update(HOME=str(work), TMPDIR=str(work), TEMP=str(work), TMP=str(work),
                           PLAYWRIGHT_BROWSERS_PATH=_default_playwright_browsers_path(),
                           NEXUS_ARTIFACTS_DIR=str(artifacts),
                           NEXUS_INPUT_FILE=str(source), NEXUS_RESULT_FILE=str(result_file), NEXUS_EXECUTION_ID='local',
                           NEXUS_SECRETS_FILE=str(secrets_file), NEXUS_QUEUE_CONTEXT_FILE=str(queue_file),
                           NEXUS_QUEUE_OUTPUT_FILE=str(work / 'publications.json'))
        command = [sys.executable, '-I', '-m', 'nexus_sdk.runtime', '--script', str(script),
                   '--project-root', str(args.project.resolve()), '--report-file', str(run_dir / 'report.json')]
        if args.debug:
            command.append('--debug')
        result = subprocess.run(command,
                                cwd=args.project.resolve(), env=environment)
        if result.returncode:
            return result.returncode
        output = read_object(result_file)
        if args.output:
            write_object(args.output, output)
        if args.publications_output:
            publications = work / 'publications.json'
            value = read_object(publications, limit=257 * 1024) if publications.exists() else {'publications': []}
            write_object(args.publications_output, value, limit=257 * 1024)
        print(json.dumps(output, ensure_ascii=False, indent=2))
        return 0
