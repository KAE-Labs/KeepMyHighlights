import os
import shutil
import tempfile
import unittest

from helpers import highlight, make_epub

from calibre_plugins.keep_my_highlights.epub_text import load_epub
from calibre_plugins.keep_my_highlights.matcher import CLOSE, IN_PLACE, MISSING, REVIEW, SAME
from calibre_plugins.keep_my_highlights.transfer import collect_highlights, plan, save

PAD = ''.join(f'<p>Paragraph {i} wanders through subject {i * 13 % 97} without a point.</p>' for i in range(60))
OLD = [
    ('one.html', 'One', f'<h1>One</h1><p>He said <i>nothing</i>, then left the room quietly.</p>{PAD}<p>She nodded once. "Of course," she said, smiling at the moon.</p>'),
    ('two.html', 'Two', f'<h1>Two</h1>{PAD}<p>He frowned deeply. "Of course," he lied, staring at the floor.</p><p>The harbour was grey and the boats lay still.</p><p>This line is deleted from later editions entirely, zounds!</p>'),
]
# Everything in one differently named file, with other markup and a few edits
NEW = [
    ('front.xhtml', 'Front', '<p>A new foreword.</p>'),
    ('text.xhtml', 'The Text', f'<section><!-- note --><div id="a"><h2>One</h2><p><span>H</span>e said <em>nothing</em>, then left the room quietly.</p>{PAD}<p>She nodded once. \u201cOf course,\u201d she said, smiling at the moon.</p></div><h2>Two</h2>{PAD}<p>He frowned deeply. \u201cOf course,\u201d he lied, staring at the floor.</p><p>The harbor was gray and the boats lay still.</p></section>'),
]


class TestTransfer(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.tdir = tempfile.mkdtemp()
        cls.old_path = make_epub(os.path.join(cls.tdir, 'old.epub'), OLD, 'Old Copy')
        cls.new_path = make_epub(os.path.join(cls.tdir, 'new.epub'), NEW, 'New Copy')
        cls.old, cls.new = load_epub(cls.old_path), load_epub(cls.new_path)
        cls.highlights = [
            highlight(cls.old, 'said nothing, then left', 'cross-italic'),
            highlight(cls.old, '"Of course,"', 'second', nth=1, notes='He is lying!'),
            highlight(cls.old, '"Of course,"', 'first'),
            highlight(cls.old, 'The harbour was grey and the boats lay still.', 'spelling'),
            highlight(cls.old, 'This line is deleted from later editions entirely, zounds!', 'gone'),
        ]

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tdir, ignore_errors=True)

    def test_new_edition(self):
        rows = {r.highlight['uuid']: r for r in plan(self.old, self.new, self.highlights, {})}
        self.assertEqual({k: r.match.status for k, r in rows.items()}, {
            'cross-italic': SAME, 'first': SAME, 'second': SAME, 'spelling': CLOSE, 'gone': MISSING})
        self.assertLess(rows['first'].match.start, rows['second'].match.start)
        r = rows['second'].result
        self.assertEqual(r['notes'], 'He is lying!')
        self.assertEqual(r['timestamp'], '2025-01-02T03:04:05.000Z')
        self.assertEqual((r['spine_name'], r['spine_index']), ('text.xhtml', 1))
        self.assertEqual(r['toc_family_titles'], ['The Text'])
        self.assertEqual(rows['spelling'].result['highlighted_text'], 'The harbor was gray and the boats lay still.')
        self.assertFalse(rows['gone'].can_save)
        for row in rows.values():
            if row.can_save:
                s, e = self.new.span_of(row.result)
                self.assertEqual(self.new.display_text(s, e), row.result['highlighted_text'])

    def test_replaced_file_in_same_book(self):
        existing = {h['uuid']: h for h in self.highlights}
        rows = {r.highlight['uuid']: r for r in plan(None, self.new, self.highlights, existing, same_book=True)}
        self.assertEqual(rows['cross-italic'].match.status, SAME)
        # Nothing is left to tell the two apart, so ask
        self.assertEqual(rows['first'].match.status, REVIEW)
        self.assertGreater(rows['cross-italic'].result['timestamp'], '2026')
        rows = plan(None, self.old, self.highlights, existing, same_book=True)
        self.assertEqual({r.match.status for r in rows}, {IN_PLACE})

    def test_calibre_start_after_italics(self):
        h = highlight(self.old, ', then left the room', 'native')
        self.assertTrue(h['start_cfi'].endswith('/2/1:7'), h['start_cfi'])  # the end of the italic word
        h['start_cfi'] = h['start_cfi'].replace('/2/1:7', '/1:8')  # what calibre itself writes
        row = plan(self.old, self.new, [h], {})[0]
        self.assertEqual((row.match.status, row.old_context[0][-7:]), (SAME, 'nothing'))

    def test_overlap_and_cancel(self):
        there = highlight(self.new, 'then left the room', 'mine')
        rows = plan(self.old, self.new, self.highlights[:1], {'mine': there})
        self.assertEqual(rows[0].match.status, REVIEW)
        self.assertIsNone(plan(self.old, self.new, self.highlights, {}, progress=lambda *a: False))

    def test_deleted_highlight_is_not_brought_back(self):
        gone = {'uuid': 'spelling', 'type': 'highlight', 'removed': True, 'timestamp': '2026-01-01T00:00:00Z'}
        row = plan(self.old, self.new, self.highlights[3:4], {'spelling': gone})[0]
        self.assertEqual(row.match.status, REVIEW)
        self.assertIn('deleted', row.match.reason)

    def test_guess_does_not_demote_a_good_match(self):
        guess = highlight(self.old, '"Of course,"', 'guess')
        good = highlight(self.old, '"Of course," she said, smiling at the moon.', 'good')
        rows = {r.highlight['uuid']: r.match for r in plan(None, self.new, [guess, good], {})}
        self.assertEqual((rows['guess'].status, rows['good'].status), (REVIEW, SAME))

    def test_only_viewer_highlights(self):
        def a(user_type, user):
            return {'format': 'EPUB', 'user_type': user_type, 'user': user, 'annotation': {
                'type': 'highlight', 'uuid': user, 'timestamp': ''}}
        self.assertEqual(set(collect_highlights([a('local', 'viewer'), a('web', 'kim')], 'EPUB')), {'viewer'})

    def test_library_round_trip(self):
        from calibre.db.backend import DB
        from calibre.db.cache import Cache
        from calibre.ebooks.metadata.book.base import Metadata
        lib = tempfile.mkdtemp()
        cache = Cache(DB(lib))
        cache.init()
        try:
            ids = [cache.add_books([(Metadata(t, ['Tester']), {'EPUB': p})])[0][0]
                   for t, p in (('Old', self.old_path), ('New', self.new_path))]
            cache.merge_annotations_for_book(ids[0], 'EPUB', self.highlights)
            before = cache.all_annotations_for_book(ids[0])
            mine = highlight(self.new, 'A new foreword.', 'mine')
            cache.merge_annotations_for_book(ids[1], 'EPUB', [mine])

            def run():
                hs = collect_highlights(cache.all_annotations_for_book(ids[0]), 'EPUB')
                there = collect_highlights(cache.all_annotations_for_book(ids[1]), 'EPUB')
                rows = plan(self.old, self.new, list(hs.values()), there)
                return rows, save(cache, ids[1], 'EPUB', rows)
            self.assertEqual(run()[1], 4)
            saved = collect_highlights(cache.all_annotations_for_book(ids[1]), 'EPUB')
            self.assertEqual(set(saved), {'mine', 'cross-italic', 'first', 'second', 'spelling'})
            self.assertEqual(cache.all_annotations_for_book(ids[0]), before)
            # Running again must not add or change anything
            rows, count = run()
            self.assertEqual(count, 0)
            self.assertEqual({r.match.status for r in rows}, {IN_PLACE, MISSING})
        finally:
            cache.close()
            shutil.rmtree(lib, ignore_errors=True)
