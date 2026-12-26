"""Find where a highlighted passage lives in a different copy of a book.

Pure Python with no calibre imports, so it can be tested on its own.

Text is compared in a "folded" form: no whitespace, lower case, and with
typographic variants (curly quotes, dashes, ligatures) made equal. Every folded
character remembers where it came from, so a match converts back to a position
in the original text.
"""

import unicodedata
from bisect import bisect_left
from collections import Counter
from dataclasses import dataclass
from difflib import SequenceMatcher

SAME = 'same'            # same wording, one clear location
CLOSE = 'close'          # wording changed slightly
REVIEW = 'review'        # a plausible location that needs a human decision
MISSING = 'missing'      # nothing similar enough
IN_PLACE = 'in_place'    # already correct in the new copy

# How sure to be before a match is ticked by default. Raising these means more
# highlights to review by hand, lowering them risks saving a wrong location.
CLOSE_SCORE = 0.85
REVIEW_SCORE = 0.60
CONTEXT_SCORE = 0.60
CONTEXT_LEAD = 0.15
# A short phrase found once can still be the wrong one, so without matching
# surroundings it has to be at least this many folded characters long.
MIN_LONE_LENGTH = 12

CONTEXT = 80             # folded characters compared on each side
MAX_OCCURRENCES = 20000
MAX_COMPARED = 60        # occurrences whose surroundings are compared in full
SEED = 10

_FOLD = {}
for _chars, _to in (
    ("\u2018\u2019\u201a\u201b\u2032\u02bc", "'"),
    ('\u201c\u201d\u201e\u201f\u2033\u00ab\u00bb', '"'),
    ('\u2010\u2011\u2012\u2013\u2014\u2015\u2212', '-'),
    ('\u00ad\u200b\u200c\u200d\u2060\ufeff', ''),
):
    for _c in _chars:
        _FOLD[_c] = _to


def _fold_char(c):
    ans = _FOLD.get(c)
    if ans is None:
        ans = '' if c.isspace() else ''.join(
            x for x in unicodedata.normalize('NFKD', c).lower() if not x.isspace())
        _FOLD[c] = ans
    return ans


def fold(text):
    return ''.join(map(_fold_char, text))


class FoldedText:

    def __init__(self, text, breaks=()):
        self.text = text
        self.breaks = frozenset(breaks)  # where paragraphs start
        out, where = [], []
        for i, c in enumerate(text):
            f = _fold_char(c)
            if f:
                out.append(f)
                where.extend([i] * len(f))
        self.folded = ''.join(out)
        self.where = where

    def to_original(self, start, end):
        return self.where[start], self.where[end - 1] + 1

    def to_folded(self, pos):
        return bisect_left(self.where, pos)


@dataclass
class Match:
    status: str
    start: int = -1      # position in the original text of the new copy
    end: int = -1
    score: float = 0.0
    reason: str = ''


def similarity(a, b):
    if not a and not b:
        return 1.0
    if a == b:
        return 1.0
    return SequenceMatcher(None, a, b, autojunk=False).ratio()


def occurrences(needle, haystack, limit=MAX_OCCURRENCES):
    ans = []
    pos = haystack.find(needle)
    while pos > -1 and len(ans) < limit:
        ans.append(pos)
        pos = haystack.find(needle, pos + 1)
    return ans


def _context_score(folded, start, end, before, after):
    scores = []
    if before:
        scores.append(similarity(before, folded[max(0, start - len(before)):start]))
    if after:
        scores.append(similarity(after, folded[end:end + len(after)]))
    # One matching side is good evidence: an edit often touches only one side.
    return max(scores) * 0.7 + min(scores) * 0.3 if scores else 0.0


def _snap_to_words(book, start, end):
    text = book.text

    def joined(i):
        return 0 < i < len(text) and i not in book.breaks and all(
            c.isalnum() and ord(c) < 0x2e80 for c in (text[i - 1], text[i]))
    for _ in range(20):
        if not joined(start):
            break
        start -= 1
    for _ in range(20):
        if not joined(end):
            break
        end += 1
    return start, end


def _shared(a, b):
    n = 0
    for x, y in zip(a, b):
        if x != y:
            break
        n += 1
    return n


def _most_promising(found, folded, size, before, after, expected):
    """Cut a long list of occurrences down to those worth a full comparison"""
    if len(found) <= MAX_COMPARED:
        return found

    def shared(p):
        return _shared(before[::-1], folded[max(0, p - len(before)):p][::-1]) + _shared(
            after, folded[p + size:p + size + len(after)])
    half = MAX_COMPARED // 2
    ans = set(sorted(found, key=shared, reverse=True)[:half])
    if expected is not None:
        ans.update(sorted(found, key=lambda p: abs(p - expected))[:half])
    return sorted(ans)


def _match_exact(book, target, before, after, expected):
    found = occurrences(target, book.folded)
    if not found:
        return None
    size = len(target)

    def result(status, pos, score, reason):
        return Match(status, *book.to_original(pos, pos + size), score, reason)

    has_context = bool(before or after)
    ranked = []
    if has_context:
        ranked = sorted(((_context_score(book.folded, p, p + size, before, after), p)
            for p in _most_promising(found, book.folded, size, before, after, expected)), reverse=True)
    if len(found) == 1:
        pos = found[0]
        if size >= MIN_LONE_LENGTH or (ranked and ranked[0][0] >= CONTEXT_SCORE):
            return result(SAME, pos, 1.0, 'Found word for word')
        return result(REVIEW, pos, 1.0, 'Very short, so please check it is the right place')
    if ranked:
        best, pos = ranked[0]
        if best >= CONTEXT_SCORE and best - ranked[1][0] >= CONTEXT_LEAD:
            return result(SAME, pos, 1.0, f'Appears {len(found)} times, chosen by the text around it')
        if expected is not None:
            tied = [p for s, p in ranked if best - s < CONTEXT_LEAD]
            pos = min(tied, key=lambda p: abs(p - expected))
    else:
        pos = found[0] if expected is None else min(found, key=lambda p: abs(p - expected))
    return result(REVIEW, pos, 1.0, f'Appears {len(found)} times, this is the best guess')


def _candidate_offsets(query, folded, limit=4):
    """Offsets at which query probably starts, by voting with short snippets"""
    last = len(query) - SEED
    if last < 0:
        return []
    step = max(3, last // 60)
    votes = Counter()
    for i in range(0, last + 1, step):
        hits = occurrences(query[i:i + SEED], folded, 30)
        for pos in hits:
            # Rare snippets are better evidence than common ones
            votes[(pos - i) // 50] += 1 / len(hits)
    # Join neighboring buckets, as an edit shifts everything after it
    merged = Counter({k: v + votes.get(k - 1, 0) + votes.get(k + 1, 0) for k, v in votes.items()})
    ans = []
    for bucket, _ in merged.most_common(limit * 3):
        if all(abs(bucket - x) > 2 for x in ans):
            ans.append(bucket)
        if len(ans) == limit:
            break
    return [b * 50 for b in ans]


def _project(blocks, start, end):
    """Carry the span start:end of the old text through an alignment"""
    new_start = new_end = None
    previous_end = None
    for a, b, size in blocks:
        if not size:
            continue
        if new_start is None and a + size > start:
            if a <= start:
                new_start = b + start - a
            else:
                new_start = b if previous_end is None else previous_end
        if new_start is not None:
            if a >= end:
                if new_end is None or not ended_exactly:
                    new_end = b
                break
            ended_exactly = a + size >= end
            new_end = b + min(end - a, size)
            if ended_exactly:
                break
        previous_end = b + size
    return new_start, new_end


def _match_close(book, target, before, after, expected):
    query = before + target + after
    lead = len(before)
    pad = 60 + len(target) // 4
    best = None
    for offset in _candidate_offsets(query, book.folded):
        lo = max(0, offset - pad)
        window = book.folded[lo:offset + len(query) + 50 + pad]
        blocks = SequenceMatcher(None, query, window, autojunk=False).get_matching_blocks()
        # Stray one and two letter matches drag the ends of the span around
        blocks = [x for x in blocks if x[2] >= 3] or blocks
        start, end = _project(blocks, lead, lead + len(target))
        if start is None or end is None or end <= start:
            continue
        score = similarity(target, window[start:end])
        around = _context_score(book.folded, lo + start, lo + end, before, after)
        key = score + around * 0.5
        if best is None or key > best[0]:
            best = key, score, around, lo + start, lo + end
    if best is None:
        return None
    _, score, around, start, end = best
    # A changed word inside a short highlight ruins its own score, but the
    # surrounding text can still prove that the place is right.
    short_but_certain = len(target) < 40 and around >= 0.9 and score >= 0.4
    if score < REVIEW_SCORE and not short_but_certain:
        return None
    span = _snap_to_words(book, *book.to_original(start, end))
    sure = score >= CLOSE_SCORE and (len(target) >= 40 or around >= CONTEXT_SCORE)
    if sure:
        return Match(CLOSE, *span, score, 'Wording changed slightly')
    return Match(REVIEW, *span, score, 'Wording changed, so please check it')


def find_passage(book, text, before='', after='', expected=None):
    """Locate text in book, a FoldedText.

    before and after are the text around the highlight in the old copy, if that
    is known. expected is a rough position, from 0 to 1, used to break ties.
    """
    target = fold(text)
    if not target:
        return Match(MISSING, reason='The highlight has no text')
    before, after = fold(before)[-CONTEXT:], fold(after)[:CONTEXT]
    if expected is not None:
        expected *= len(book.folded)
    ans = _match_exact(book, target, before, after, expected) or _match_close(book, target, before, after, expected)
    return ans or Match(MISSING, reason='Not found in the new copy')
