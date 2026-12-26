from calibre.gui2 import error_dialog, info_dialog
from calibre.gui2.actions import InterfaceAction

FMT = 'EPUB'


class KeepMyHighlightsAction(InterfaceAction):

    name = 'Keep My Highlights'
    action_spec = (
        'Keep My Highlights', None,
        'Move your highlights and notes to a new edition or copy of a book', None)
    action_type = 'current'
    dont_add_to = frozenset(('context-menu-device',))

    def genesis(self):
        self.qaction.setIcon(get_icons('images/icon.png', self.name))  # noqa: F821
        self.qaction.triggered.connect(self.start)

    def location_selected(self, loc):
        self.qaction.setEnabled(loc == 'library')

    def start(self):
        from calibre_plugins.keep_my_highlights.transfer import collect_highlights

        def problem(msg):
            error_dialog(self.gui, 'Keep My Highlights', msg, show=True)

        db = self.gui.current_db.new_api
        ids = list(self.gui.library_view.get_selected_ids())
        if len(ids) not in (1, 2):
            return problem(
                'Select two books: the one with your highlights and the new copy.<br><br>If you replaced the file inside'
                ' a single book, select just that book.')
        titles = {i: db.field_for('title', i) for i in ids}
        no_epub = [titles[i] for i in ids if not db.has_format(i, FMT)]
        if no_epub:
            from calibre import prepare_string_for_xml as esc
            return problem('Only EPUB books are supported for now. There is no EPUB for: ' + esc(', '.join(no_epub)))
        counts = {
            i: sum(not h.get('removed') for h in collect_highlights(db.all_annotations_for_book(i), FMT).values())
            for i in ids}
        if not any(counts.values()):
            return problem(
                'There are no highlights here. This works with highlights made in the calibre viewer on books opened'
                ' from your library.')
        # If both have highlights, the copy added to the library first is the
        # old one. The dialog has a button to swap them.
        ids.sort(key=lambda i: (not counts[i], db.field_for('timestamp', i), i))
        source, target = ids[0], ids[-1]

        from calibre_plugins.keep_my_highlights.dialog import TransferDialog
        d = TransferDialog(self.gui, db, source, target, counts)
        if d.exec() and d.saved:
            from calibre import prepare_string_for_xml as esc
            n = d.saved
            info_dialog(
                self.gui, 'Keep My Highlights',
                f'Saved {n} highlight{"" if n == 1 else "s"} to {esc(d.title_of(d.target))}. If that book is open in the'
                ' viewer, close and reopen it to see them.', show=True)
