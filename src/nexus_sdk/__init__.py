"""Nexus bot authoring API. No network connection is required for local runs."""
from importlib.metadata import version as _package_version
from pathlib import Path
import tomllib


def _sdk_version() -> str:
    # A checkout can coexist with metadata from an older installation.
    source = Path(__file__).resolve().parent.parent
    project = source.parent / 'pyproject.toml'
    if source.name == 'src' and project.is_file():
        with project.open('rb') as stream:
            return tomllib.load(stream)['project']['version']
    return _package_version('nexus-sdk')


__version__ = _sdk_version()

from .core import Automation, TransactionalAutomation, Context, RobotError, robot
from .errors import BusinessError, ConfigurationError, ValidationError, TransientError
from .models import Model

__all__ = ['Automation', 'TransactionalAutomation', 'Context', 'RobotError', 'robot', 'Model', 'BusinessError',
           'ConfigurationError', 'ValidationError', 'TransientError']
