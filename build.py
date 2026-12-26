"""Build dist/KeepMyHighlights.zip, ready to install in calibre"""

import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FILES = [
    '__init__.py', 'plugin-import-name-keep_my_highlights.txt', 'ui.py', 'dialog.py', 'transfer.py', 'matcher.py',
    'epub_text.py', 'images/icon.png', 'LICENSE']


def build():
    out = ROOT / 'dist' / 'KeepMyHighlights.zip'
    out.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as zf:
        for name in FILES:
            zf.write(ROOT / name, name)
    return out


if __name__ == '__main__':
    print(build())
