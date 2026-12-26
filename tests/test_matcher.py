import unittest

from calibre_plugins.keep_my_highlights.matcher import (
    CLOSE, MISSING, REVIEW, SAME, FoldedText, find_passage, fold)

FILLER = ' '.join(f'Sentence number {i} talks about topic {i * 7 % 101} at some length.' for i in range(400))


class TestMatcher(unittest.TestCase):

    def find(self, book, text, *a, **kw):
        m = find_passage(FoldedText(book), text, *a, **kw)
        return m, book[m.start:m.end] if m.start > -1 else None

    def test_fold(self):
        self.assertEqual(fold('\u201cIt\u2019s\u00ad  \ufb01ne\u201d \u2014 OK\n'), '"it\'sfine"-ok')
        f = FoldedText('a \ufb01 b')
        self.assertEqual(f.to_original(1, 3), (2, 3))

    def test_same_wording(self):
        want = 'The quick brown fox jumped over \u201cthe\u201d dog'
        m, got = self.find(FILLER + want + '. ' + FILLER, 'the quick\n\nbrown fox jumped over "the" dog')
        self.assertEqual((m.status, got), (SAME, want))

    def test_repeated_phrase_uses_context(self):
        book = f'{FILLER} Alice laughed. I do not know, she said to the cat. {FILLER} Bob sighed. I do not know, he told the dog. {FILLER}'
        m, _ = self.find(book, 'I do not know', 'Bob sighed. ', ', he told the dog.')
        self.assertEqual(m.status, SAME)
        self.assertEqual(m.start, book.index('I do not know, he'))
        m, _ = self.find(book, 'I do not know', 'Alice laughed. ', ', she said to the cat.')
        self.assertEqual(m.start, book.index('I do not know, she'))

    def test_repeated_phrase_without_context_needs_review(self):
        book = f'I do not know. {FILLER} I do not know. {FILLER}'
        m, _ = self.find(book, 'I do not know', expected=0.55)
        self.assertEqual(m.status, REVIEW)
        self.assertGreater(m.start, 100)

    def test_short_lone_match_needs_review(self):
        self.assertEqual(self.find(FILLER + ' zebra ' + FILLER, 'zebra')[0].status, REVIEW)
        self.assertEqual(
            self.find(f'{FILLER} a striped zebra ran off {FILLER}', 'zebra', 'a striped ', ' ran off')[0].status, SAME)

    def test_changed_wording(self):
        new = 'It was the best of times, it was the very worst of times, it was the age of wisdom'
        m, got = self.find(
            f'{FILLER} {new}. {FILLER}', 'It was the best of times, it was the worst of times, it was the age of wisdom')
        self.assertEqual((m.status, got), (CLOSE, new))

    def test_changed_first_and_last_words(self):
        new = 'Whenever travelers cross the mountains in winter they carry lanterns'
        m, got = self.find(
            f'{FILLER} He paused. {new}. Then silence. {FILLER}',
            'When travellers cross the mountains in winter they carry torches', 'He paused. ', '. Then silence.')
        self.assertIn(m.status, (CLOSE, REVIEW))
        self.assertEqual(got, new)

    def test_short_highlight_with_typo_fixed(self):
        m, got = self.find(
            f'{FILLER} You will receive a letter from the lawyers by the end of the week. {FILLER}', 'recieve',
            'You will ', ' a letter from the lawyers by the end of the week.')
        self.assertEqual((m.status, got), (CLOSE, 'receive'))

    def test_very_common_word(self):
        words = [f'w{i * 37 % 1009} x{i * 91 % 997}' for i in range(900)]
        book = ' Alice '.join(words)
        pos = book.index(' Alice ' + words[700]) + 1
        m, _ = self.find(book, 'Alice', book[pos - 200:pos], book[pos + 5:pos + 205])
        self.assertEqual((m.status, m.start), (SAME, pos))

    def test_words_are_not_joined_across_paragraphs(self):
        first, second = 'The end of a paragraph', 'Winter came early that year and the rivers froze over'
        book = first + second
        m = find_passage(FoldedText(book, [len(first)]), 'Winter came early that year and the river froze over')
        self.assertEqual(book[m.start:m.end], second)

    def test_missing(self):
        self.assertEqual(self.find(FILLER, 'Completely unrelated prose concerning whales and harpoons')[0].status, MISSING)
        self.assertEqual(self.find(FILLER, '  \n')[0].status, MISSING)
        self.assertEqual(self.find('', 'anything at all here')[0].status, MISSING)

    def test_other_scripts(self):
        jp = '\u543e\u8f29\u306f\u732b\u3067\u3042\u308b\u3002\u540d\u524d\u306f\u307e\u3060\u7121\u3044\u3002'
        m, got = self.find('\u5e8f\u7ae0\u3002' * 50 + jp + '\u7d42\u3002' * 50, jp)
        self.assertEqual((m.status, got), (SAME, jp))
