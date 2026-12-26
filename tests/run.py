"""Run with: calibre-debug tests/run.py"""

import importlib
import os
import sys
import types
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def install_package():
    """Make the source folder importable the way calibre exposes plugins"""
    name = 'calibre_plugins.keep_my_highlights'
    if name not in sys.modules:
        importlib.import_module('calibre_plugins')
        pkg = types.ModuleType(name)
        pkg.__path__ = [ROOT]
        sys.modules[name] = pkg


if __name__ == '__main__':
    install_package()
    sys.path.insert(0, os.path.join(ROOT, 'tests'))
    suite = unittest.defaultTestLoader.discover(os.path.join(ROOT, 'tests'), 'test_*.py')
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    raise SystemExit(not result.wasSuccessful())
