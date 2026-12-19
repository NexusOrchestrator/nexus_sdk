"""Shared runtime for the local CLI and the remote agent subprocess."""
import argparse
import json
import logging
import os
from pathlib import Path
import runpy
import sys
import time
import traceback
from .core import Robot, RobotError, Context, SecretFilter, write_object, redact, event_sink
from .project import validate_project


def execute_script(script, *, allow_legacy=False, context=None):
    namespace = runpy.run_path(str(script), run_name='__main__')
    robots = {id(value): value for value in namespace.values()
              if isinstance(value, Robot) and value.__module__ == '__main__'}
    if len(robots) > 1:
        raise RobotError('Defina apenas uma função @robot por arquivo de entrada.')
    if not robots:
        if allow_legacy:
            return None
        raise RobotError('Nenhuma função @robot encontrada no arquivo de entrada.')
    bot = next(iter(robots.values()))
    return bot.result if bot.executed else bot(context)


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--script', type=Path, required=True)
    parser.add_argument('--allow-legacy', action='store_true')
    parser.add_argument('--project-root', type=Path)
    parser.add_argument('--debug', action='store_true')
    parser.add_argument('--report-file', type=Path)
    args = parser.parse_args(argv)
    if args.project_root:
        sys.path.insert(0, str(args.project_root.resolve()))
    logging.basicConfig(level=logging.INFO, format='%(levelname)s %(name)s: %(message)s', stream=sys.stderr)
    started = time.monotonic()
    report = {'status': 'failed', 'events': [], 'events_truncated': False}

    def emit(event):
        if args.report_file:
            if len(report['events']) < 2000:
                report['events'].append(event)
            else:
                report['events_truncated'] = True
        else:
            # The agent forwards JSON lines through its existing log stream.
            print(json.dumps(event), file=sys.stderr)

    token = event_sink.set(emit)
    values = []
    handlers = []
    try:
        context = Context.from_environment()
        mask = SecretFilter(context.secrets)
        values = mask.values
        handlers = list(logging.getLogger().handlers)
        for handler in handlers:
            handler.addFilter(mask)
        if args.project_root and (args.project_root / 'nexus.toml').exists():
            validate_project(args.project_root, credentials=context.secrets, queues=context.queues.context)
        logging.getLogger('nexus.runtime').info('Execução iniciada')
        execute_script(args.script, allow_legacy=args.allow_legacy, context=context)
        logging.getLogger('nexus.runtime').info('Execução concluída')
        report['status'] = 'completed'
        return 0
    except Exception as error:
        # Do not send arbitrary exception strings/tracebacks into central results.
        code = error.code if isinstance(error, RobotError) else 'UNEXPECTED_ERROR'
        message = str(error) if isinstance(error, RobotError) else f'Falha não tratada no bot ({type(error).__name__}).'
        message = redact(message, values)[:1000]
        target = os.environ.get('NEXUS_ERROR_FILE')
        frames = [{"file": redact(Path(frame.filename).name, values), "line": frame.lineno,
                   "function": redact(frame.name, values)}
                  for frame in traceback.extract_tb(error.__traceback__)[-12:]]
        failure = {'code': code, 'message': message, 'exception_type': type(error).__name__, 'frames': frames}
        if target:
            write_object(target, failure)
        report['error'] = {key: failure[key] for key in ('code', 'exception_type', 'frames')}
        print(f'{code}: {message}', file=sys.stderr)
        if args.debug:
            print(redact(traceback.format_exc(), values), file=sys.stderr)
        return 1
    finally:
        event_sink.reset(token)
        for handler in handlers:
            handler.removeFilter(mask)
        if args.report_file:
            report['duration_ms'] = round((time.monotonic() - started) * 1000, 2)
            try:
                write_object(args.report_file, report, limit=4 * 1024 * 1024)
            except (OSError, RobotError):
                logging.getLogger('nexus.runtime').warning('Não foi possível salvar o relatório local.')


if __name__ == '__main__':
    raise SystemExit(main())
