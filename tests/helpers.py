import os
import zipfile

CONTAINER = '''<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
<rootfiles><rootfile full-path="content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>'''


def make_epub(path, chapters, title='Test Book'):
    """chapters is a list of (file name, chapter title, body markup)"""
    items = ''.join(f'<item id="c{i}" href="{n}" media-type="application/xhtml+xml"/>' for i, (n, _, _) in enumerate(chapters))
    refs = ''.join(f'<itemref idref="c{i}"/>' for i in range(len(chapters)))
    points = ''.join(
        f'<navPoint id="n{i}" playOrder="{i + 1}"><navLabel><text>{t}</text></navLabel><content src="{n}"/></navPoint>'
        for i, (n, t, _) in enumerate(chapters))
    with zipfile.ZipFile(path, 'w') as zf:
        zf.writestr('mimetype', 'application/epub+zip')
        zf.writestr('META-INF/container.xml', CONTAINER)
        zf.writestr('content.opf', f'''<package xmlns="http://www.idpf.org/2007/opf" version="2.0" unique-identifier="u">
<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>{title}</dc:title><dc:creator>Tester</dc:creator>
<dc:language>en</dc:language><dc:identifier id="u">{os.path.basename(path)}</dc:identifier></metadata>
<manifest><item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>{items}</manifest>
<spine toc="ncx">{refs}</spine></package>''')
        zf.writestr('toc.ncx', f'''<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1"><head/>
<docTitle><text>{title}</text></docTitle><navMap>{points}</navMap></ncx>''')
        for name, chapter, body in chapters:
            zf.writestr(name, f'''<?xml version="1.0" encoding="utf-8"?>
<html xmlns="http://www.w3.org/1999/xhtml"><head><title>{chapter}</title></head><body>{body}</body></html>''')
    return path


def highlight(book, text, uuid, nth=0, notes=None):
    """A highlight on the nth occurrence of text, as calibre would store it"""
    pos = -1
    for _ in range(nth + 1):
        pos = book.text.index(text, pos + 1)
    ans = {
        'type': 'highlight', 'uuid': uuid, 'timestamp': '2025-01-02T03:04:05.000Z', 'highlighted_text': text,
        'style': {'kind': 'color', 'type': 'builtin', 'which': 'yellow'},
        'toc_family_titles': ['Old chapter name'], **book.location(pos, pos + len(text))}
    if notes:
        ans['notes'] = notes
    return ans
