"""Work out where every highlight goes in the new copy of a book"""

from dataclasses import dataclass, field
from datetime import datetime, timezone

from calibre_plugins.keep_my_highlights.matcher import (
    CONTEXT,
    IN_PLACE,
    MISSING,
    REVIEW,
    FoldedText,
    Match,
    find_passage,
    fold,
)


@dataclass
class Row:
    highlight: dict
    match: Match
    old_context: tuple = ('', '')
    new_context: tuple = ('', '')
    new_text: str = ''
    chapter: str = ''
    result: dict = field(default_factory=dict)

    @property
    def can_save(self):
        return bool(self.result)


def collect_highlights(annotations, fmt):
    """The highlights made in the calibre viewer, as a map of uuid to highlight"""
    newest = {}
    for x in annotations:
        a = x['annotation']
        if (x['user_type'], x['user']) != ('local', 'viewer'):
            continue
        if x['format'].upper() != fmt.upper() or a.get('type') != 'highlight' or not a.get('uuid'):
            continue
        old = newest.get(a['uuid'])
        if old is None or (a.get('timestamp') or '') > (old.get('timestamp') or ''):
            newest[a['uuid']] = a
    return newest


def _order(highlight):
    from calibre.ebooks.epub.cfi.parse import cfi_sort_key
    try:
        key = cfi_sort_key(highlight.get('start_cfi') or '/0')
    except Exception:
        key = cfi_sort_key('/0')
    return highlight.get('spine_index') or 0, key


def _around(book, span):
    # Whitespace is dropped when comparing, so take more than is needed
    start, end = span
    return book.text[max(0, start - CONTEXT * 3):start], book.text[end:end + CONTEXT * 3]


def _span_in_old_copy(old, old_folded, highlight):
    """Where the highlight is in the old copy, checked against its own text"""
    text = fold(highlight.get('highlighted_text') or '')
    span = old.span_of(highlight)
    if span and text:
        found = FoldedText(old.text[slice(*span)])
        # Calibre can store a start that is too early when a highlight begins
        # right after italic or bold text, so only the end has to agree
        if found.folded.endswith(text):
            return span[0] + found.where[len(found.folded) - len(text)], span[1]
    pos = old_folded.folded.find(text) if text else -1
    if pos > -1 and old_folded.folded.find(text, pos + 1) == -1:
        return old_folded.to_original(pos, pos + len(text))
    return None


def _now():
    return datetime.now(timezone.utc).isoformat()


def plan(old, new, highlights, existing, same_book=False, progress=lambda done, total: True):
    """Match highlights, a list, against new. Returns a list of Rows in book
    order, or None if progress returned False.

    old is the BookText of the old copy, or None if it no longer exists.
    existing maps uuid to highlight for those already saved in the new copy.
    """
    folded = FoldedText(new.text, new.block_starts)
    old_folded = FoldedText(old.text) if old else None
    highlights = sorted(highlights, key=_order)
    rows = []
    taken = [
        (span, uuid) for uuid, h in existing.items()
        if not h.get('removed') and (span := new.span_of(h)) and _matches(new, span, h)
    ]
    saved_spans = dict((uuid, span) for span, uuid in taken)
    last_seen = 0.0
    for i, h in enumerate(highlights):
        if not progress(i, len(highlights)):
            return None
        text = h.get('highlighted_text') or ''
        before = after = ''
        expected = last_seen
        span = old and _span_in_old_copy(old, old_folded, h)
        if span:
            before, after = _around(old, span)
            expected = span[0] / max(1, len(old.text))
        if h['uuid'] in saved_spans:
            match = Match(IN_PLACE, *saved_spans[h['uuid']], 1.0, 'Already in the right place')
        else:
            match = find_passage(folded, text, before, after, expected)
        row = Row(h, match, (before, after))
        rows.append(row)
        if match.status == MISSING:
            continue
        if match.status != REVIEW:
            last_seen = match.start / max(1, len(new.text))
        row.new_context = _around(new, (match.start, match.end))
        row.new_text = new.display_text(match.start, match.end)
        titles = new.chapter_at(match.start)
        row.chapter = titles[-1] if titles else ''
    # Confident matches claim their place first, so that a guess cannot make
    # one of them look like it is overlapping something
    for row in sorted(rows, key=lambda r: r.match.status == REVIEW):
        h, match = row.highlight, row.match
        if match.status in (IN_PLACE, MISSING):
            continue
        where = new.location(match.start, match.end)
        if where is None:
            match.status = MISSING
            match.reason = 'Found, but it is now split across two files, which calibre cannot highlight'
            continue
        clash = any(s < match.end and match.start < e for (s, e), uuid in taken if uuid != h['uuid'])
        if clash:
            match.status = REVIEW
            match.reason = 'Overlaps another highlight'
        if existing.get(h['uuid'], {}).get('removed'):
            match.status = REVIEW
            match.reason = 'You deleted this highlight from the new copy, tick it to bring it back'
        taken.append(((match.start, match.end), h['uuid']))
        titles = new.chapter_at(match.start)
        ans = {k: v for k, v in h.items() if k != 'toc_family_titles'}
        ans.update(where)
        ans['highlighted_text'] = row.new_text
        if titles:
            ans['toc_family_titles'] = titles
        # Calibre keeps the newest version of a highlight. Copies keep their
        # original date unless they have to replace something.
        if same_book or h['uuid'] in existing:
            ans['timestamp'] = _now()
        row.result = ans
    progress(len(highlights), len(highlights))
    return rows


def _matches(book, span, highlight):
    text = fold(highlight.get('highlighted_text') or '')
    return bool(text) and fold(book.text[slice(*span)]) == text


def save(db, book_id, fmt, rows):
    """Add the highlights to the ones the book has. db is a calibre Cache."""
    results = [r.result for r in rows if r.can_save]
    if results:
        db.merge_annotations_for_book(book_id, fmt, results)
    return len(results)
