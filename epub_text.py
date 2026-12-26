"""Read the text of an EPUB and convert between text positions and the CFIs
that the calibre viewer uses to store highlights.

The CFI rules mirror src/pyj/read_book/cfi.pyj in calibre. Points to note:
  * Offsets count UTF-16 code units, as in JavaScript.
  * The offset of a position counts all the text directly inside the parent
    element that comes before it, and the last step points at the parent's
    first child.
  * Comments do not exist in the viewer, so text on both sides of one is
    treated as neighboring text.
"""

import re
from bisect import bisect_right

XHTML = '{http://www.w3.org/1999/xhtml}'
# Same list as the viewer's own text search
IGNORED = frozenset('style script noscript title meta head link html img rt rp rtc'.split())
BLOCKS = frozenset(
    'address article aside blockquote body br dd div dl dt figcaption figure footer h1 h2 h3 h4 h5 h6 header hr li main'
    ' nav ol p pre section table td th tr ul'.split())
STEP = re.compile(r'/(\d+)(?:\[((?:\^.|[^\]^])*)\])?')
SIMPLE_ID = re.compile(r'[A-Za-z0-9_.\-]+\Z')


def utf16_len(text):
    return len(text) + sum(c > '\uffff' for c in text) if not text.isascii() else len(text)


def from_utf16(text, units):
    """Index into text that is units UTF-16 code units from its start"""
    if text.isascii():
        return min(units, len(text))
    for i, c in enumerate(text):
        if units <= 0:
            return i
        units -= 2 if c > '\uffff' else 1
    return len(text)


class Run:
    """A run of text: one text node in the viewer"""

    __slots__ = ('new_block', 'offset', 'parent', 'start', 'text')

    def __init__(self, start, text, parent, offset, new_block):
        self.start, self.text, self.parent, self.offset, self.new_block = start, text, parent, offset, new_block


class Parent:

    __slots__ = ('cfi', 'first_step', 'runs')

    def __init__(self, cfi, first_step):
        self.cfi, self.first_step, self.runs = cfi, first_step, []


def local_name(elem):
    tag = elem.tag
    return tag.rpartition('}')[2].lower() if isinstance(tag, str) else None


def child_nodes(elem):
    """The children of elem as the viewer sees them: strings and elements"""
    if elem.text:
        yield elem.text
    for child in elem:
        if isinstance(child.tag, str):
            yield child
        if child.tail:
            yield child.tail


class FileText:

    def __init__(self, name, index, root, start):
        self.name, self.index, self.start = name, index, start
        self.runs, self.anchors, self.parents = [], {}, {}
        self.pieces, self.size = [], 0
        self.elements = {}
        self.new_block = True
        self.id_counts = {}
        for elem in root.iter('*'):
            eid = elem.get('id')
            if eid:
                self.id_counts[eid] = self.id_counts.get(eid, 0) + 1
        bodies = [x for x in root if local_name(x) == 'body']
        if bodies:
            self.walk(bodies[0], '/2/4' + self.id_spec(bodies[0]), '/2/4')
            self.extra_bodies(bodies)
        self.run_starts = [r.start for r in self.runs]

    def extra_bodies(self, bodies):
        # The viewer appends any further <body> tags to the first as <div>s
        count = sum(1 for x in bodies[0] if isinstance(x.tag, str))
        for i, body in enumerate(bodies[1:], count + 1):
            step = f'/{2 * i}'
            self.walk(body, '/2/4' + self.id_spec(bodies[0]) + step + self.id_spec(body), '/2/4' + step)

    def id_spec(self, elem):
        eid = elem.get('id')
        if eid and self.id_counts.get(eid) == 1 and SIMPLE_ID.match(eid):
            return f'[{eid}]'
        return ''

    def walk(self, root, cfi, path):
        # An explicit stack, as some books nest deeper than Python can recurse
        stack = [self.visit(root, cfi, path)]
        while stack:
            step = next(stack[-1], None)
            if step is None:
                stack.pop()
            else:
                stack.append(self.visit(*step))

    def visit(self, elem, cfi, path):
        eid = elem.get('id')
        if eid:
            self.anchors.setdefault(eid, self.size)
        self.elements[path] = self.size
        if eid and self.id_counts.get(eid) == 1:
            self.elements['#' + eid] = path
        name = local_name(elem)
        if name in IGNORED and name != 'html':
            return
        is_block = name in BLOCKS
        if is_block:
            self.new_block = True
        parent, step, offset = None, 0, 0
        for child in child_nodes(elem):
            if isinstance(child, str):
                step |= 1
                parent = parent or self.add_parent(cfi, path, step)
                run = Run(self.size, child, parent, offset, self.new_block)
                self.new_block = False
                parent.runs.append(run)
                self.runs.append(run)
                self.pieces.append(child)
                self.size += len(child)
                offset += utf16_len(child)
            else:
                step = (step | 1) + 1
                parent = parent or self.add_parent(cfi, path, step)
                yield child, f'{cfi}/{step}{self.id_spec(child)}', f'{path}/{step}'
        if is_block:
            self.new_block = True

    def add_parent(self, cfi, path, first_step):
        # When the first child is an element its id is left out, so that the
        # step keeps meaning "the first child"
        ans = self.parents[path] = Parent(cfi, first_step)
        return ans

    def cfi_at(self, pos, is_end):
        i = bisect_right(self.run_starts, pos) - 1
        if is_end and i > 0 and self.runs[i].start == pos:
            i -= 1
        while not is_end and i + 1 < len(self.runs) and pos >= self.runs[i].start + len(self.runs[i].text):
            i += 1
            pos = self.runs[i].start
        run = self.runs[i]
        offset = run.offset + utf16_len(run.text[:pos - run.start])
        ans = f'{run.parent.cfi}/{run.parent.first_step}:{offset}'
        if not is_end and pos == run.start and offset:
            # The usual form also means the end of the previous text node in
            # this parent, so the viewer would include whatever is in between,
            # for example an italic word. Use the end of that word instead. Do
            # not count text nodes, as showing other highlights splits them.
            before = self.position_of(ans)
            if before is not None and ''.join(self.pieces)[before:pos].strip():
                ans = self.cfi_at(pos, True)
        return ans

    def position_of(self, cfi):
        """The position a CFI points at or None"""
        steps, end = [], 0
        for m in STEP.finditer(cfi):
            if m.start() != end:
                break
            steps.append((int(m.group(1)), re.sub(r'\^(.)', r'\1', m.group(2) or '')))
            end = m.end()
        offset = re.match(r':(\d+)', cfi[end:])
        path = ''
        last = len(steps) - 1
        for i, (num, eid) in enumerate(steps):
            if i == last and offset and num % 2:
                break
            known = eid and self.elements.get('#' + eid)
            path = known or f'{path}/{num}'
        if not offset:
            return self.elements.get(path)
        units = int(offset.group(1))
        num = steps[-1][0] if steps else 0
        parent = self.parents.get(path if num % 2 else path.rpartition('/')[0])
        if parent is None or not parent.runs:
            return None
        # Odd steps name a text node, even ones the element text is counted from
        first = num // 2 if num % 2 else 0
        if first >= len(parent.runs):
            return None
        units += parent.runs[first].offset
        for run in parent.runs[first:]:
            size = utf16_len(run.text)
            if units <= run.offset + size:
                return run.start + from_utf16(run.text, max(0, units - run.offset))
        return None


class BookText:
    """The text of all the files in the spine of an EPUB, joined together"""

    def __init__(self, files, toc=()):
        self.files, pieces, start, blocks = [], [], 0, []
        for index, name, root in files:
            f = FileText(name, index, root, start)
            self.files.append(f)
            pieces.extend(f.pieces)
            blocks.extend(start + r.start for r in f.runs if r.new_block)
            start += f.size
        self.text = ''.join(pieces)
        self.block_starts = blocks
        self.by_name = {f.name: f for f in self.files}
        self.file_starts = [f.start for f in self.files]
        self.chapters = []
        for name, frag, titles in toc:
            f = self.by_name.get(name)
            if f is not None:
                self.chapters.append((f.start + f.anchors.get(frag, 0), titles))
        self.chapters.sort(key=lambda x: x[0])
        self.chapter_starts = [x[0] for x in self.chapters]

    def file_at(self, pos):
        i = bisect_right(self.file_starts, pos) - 1
        while i > 0 and not self.files[i].size:
            i -= 1
        return self.files[i]

    def chapter_at(self, pos):
        i = bisect_right(self.chapter_starts, pos) - 1
        return list(self.chapters[i][1]) if i > -1 else []

    def display_text(self, start, end):
        """The text from start to end, with line breaks between paragraphs"""
        lo = bisect_right(self.block_starts, start)
        ans, prev = [], start
        for pos in self.block_starts[lo:]:
            if pos >= end:
                break
            ans.append(self.text[prev:pos])
            prev = pos
        ans.append(self.text[prev:end])
        return '\n'.join(filter(None, (' '.join(x.split()) for x in ans)))

    def span_of(self, highlight):
        """The start and end a stored highlight points at, or None"""
        f = self.by_name.get(highlight.get('spine_name'))
        if f is None:
            return None
        start = f.position_of(highlight.get('start_cfi') or '')
        end = f.position_of(highlight.get('end_cfi') or '')
        if start is None or end is None or end <= start:
            return None
        return f.start + start, f.start + end

    def location(self, start, end):
        """The fields of a highlight that covers start to end. A highlight
        cannot cross from one file to the next, so None is returned then."""
        text = self.text
        while start < end and text[start].isspace():
            start += 1
        while end > start and text[end - 1].isspace():
            end -= 1
        f = self.file_at(start)
        if start == end or end > f.start + f.size:
            return None
        return {
            'spine_name': f.name, 'spine_index': f.index,
            'start_cfi': f.cfi_at(start - f.start, False),
            'end_cfi': f.cfi_at(end - f.start, True),
        }


def load_epub(path):
    from calibre.ebooks.oeb.polish.container import EpubContainer, get_container
    from calibre.ebooks.oeb.polish.toc import get_toc
    from calibre.srv.render_book import find_epub_cover

    container = get_container(path, tweak_mode=True, ebook_cls=EpubContainer)
    try:
        title_page, cover = find_epub_cover(container)
    except Exception:
        title_page = cover = None
    files = []
    for index, (name, is_linear) in enumerate(container.spine_names):
        # The viewer replaces the cover page with just an image
        if cover and name == title_page:
            continue
        if container.has_name(name):
            root = container.parsed(name)
            if hasattr(root, 'iter'):
                files.append((index, name, root))
    toc = []

    def add(node, titles):
        for child in node:
            family = titles + ([child.title] if child.title else [])
            if child.dest and family:
                toc.append((child.dest, child.frag or '', family))
            add(child, family)
    try:
        add(get_toc(container, verify_destinations=False), [])
    except Exception:
        toc = []
    return BookText(files, toc)
