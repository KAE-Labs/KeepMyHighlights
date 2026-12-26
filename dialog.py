import traceback
from html import escape
from threading import Thread

from calibre.gui2 import error_dialog
from qt.core import (
    QAbstractItemView,
    QColor,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QProgressBar,
    QPushButton,
    QSplitter,
    Qt,
    QTableWidget,
    QTableWidgetItem,
    QTextBrowser,
    QVBoxLayout,
    pyqtSignal,
)

from calibre_plugins.keep_my_highlights.epub_text import load_epub
from calibre_plugins.keep_my_highlights.matcher import CLOSE, IN_PLACE, MISSING, REVIEW, SAME
from calibre_plugins.keep_my_highlights.transfer import collect_highlights, plan, save

FMT = 'EPUB'
LABELS = {
    SAME: 'Same text', CLOSE: 'Text changed', REVIEW: 'Please check', MISSING: 'Not found', IN_PLACE: 'Already there'}


def shorten(text, size=140):
    text = ' '.join(text.split())
    return text if len(text) <= size else text[:size - 1] + '…'


class TransferDialog(QDialog):

    progressed = pyqtSignal(object, int, int)
    finished_plan = pyqtSignal(object, object, object)

    def __init__(self, parent, db, source, target, counts):
        super().__init__(parent)
        self.db, self.source, self.target, self.counts = db, source, target, counts
        self.saved = 0
        self.rows = []
        self.job = None
        self.setWindowTitle('Keep My Highlights')
        self.resize(980, 640)

        layout = QVBoxLayout(self)
        top = QHBoxLayout()
        self.heading = QLabel(self)
        self.heading.setWordWrap(True)
        self.heading.setTextFormat(Qt.TextFormat.RichText)
        top.addWidget(self.heading, 1)
        self.swap_button = QPushButton('S&wap direction', self)
        self.swap_button.clicked.connect(self.swap)
        self.swap_button.setVisible(source != target)
        self.swap_button.setAutoDefault(False)  # so that Enter does not swap
        top.addWidget(self.swap_button)
        layout.addLayout(top)

        self.bar = QProgressBar(self)
        layout.addWidget(self.bar)

        self.table = QTableWidget(0, 4, self)
        self.table.setHorizontalHeaderLabels(['Result', 'Your highlight', 'In the new copy', 'Chapter'])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.setAccessibleName('Highlights')
        h = self.table.horizontalHeader()
        h.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        h.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        h.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(3, 160)
        self.table.currentCellChanged.connect(self.show_details)
        self.table.itemChanged.connect(self.update_button)
        self.details = QTextBrowser(self)
        self.details.setAccessibleName('Selected highlight, before and after')
        split = QSplitter(Qt.Orientation.Vertical, self)
        split.addWidget(self.table)
        split.addWidget(self.details)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        layout.addWidget(split, 1)

        self.summary = QLabel(self)
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel, self)
        self.save_button = self.buttons.addButton('Save', QDialogButtonBox.ButtonRole.AcceptRole)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        self.table.setFocus(Qt.FocusReason.OtherFocusReason)

        self.progressed.connect(self.on_progress)
        self.finished_plan.connect(self.on_finished)
        self.start()

    def title_of(self, book_id):
        return self.db.field_for('title', book_id) or 'Unknown'

    def describe(self, book_id):
        authors = ' & '.join(self.db.field_for('authors', book_id) or ())
        n = self.counts[book_id]
        return f'<b>{escape(self.title_of(book_id))}</b> by {escape(authors)} ({n} highlight{"" if n == 1 else "s"})'

    # Matching, in a thread {{{
    def start(self):
        if self.source == self.target:
            self.heading.setText(f'Fixing highlights in {self.describe(self.source)}')
        else:
            self.heading.setText(f'From: {self.describe(self.source)}<br>To: {self.describe(self.target)}')
        self.rows = []
        self.table.setRowCount(0)
        self.details.clear()
        self.summary.setText('Looking for your highlights in the new copy…')
        self.save_button.setEnabled(False)
        self.bar.setRange(0, 0)
        self.bar.setVisible(True)
        self.job = job = object()
        Thread(target=self.work, args=(job, self.source, self.target), daemon=True, name='KeepMyHighlights').start()

    def work(self, job, source, target):
        reading = None
        try:
            same = source == target
            highlights = collect_highlights(self.db.all_annotations_for_book(source), FMT)
            existing = collect_highlights(self.db.all_annotations_for_book(target), FMT)
            # Calibre keeps the file from before an EPUB to EPUB conversion
            old_fmt = 'ORIGINAL_' + FMT if same else FMT
            old_path = self.db.format_abspath(source, old_fmt)
            reading = target
            new = load_epub(self.db.format_abspath(target, FMT))
            reading = source
            old = load_epub(old_path) if old_path else None
            reading = None

            def progress(done, total):
                if self.job is not job:
                    return False
                self.progressed.emit(job, done, total)
                return True
            rows = plan(
                old, new, [h for h in highlights.values() if not h.get('removed')], existing, same, progress)
            self.finished_plan.emit(job, rows, None)
        except Exception as e:
            self.finished_plan.emit(job, None, (e, traceback.format_exc(), reading))

    def on_progress(self, job, done, total):
        if job is self.job:
            self.bar.setRange(0, max(1, total))
            self.bar.setValue(done)

    def on_finished(self, job, rows, error):
        if job is not self.job:
            return
        self.bar.setVisible(False)
        if error is not None:
            from calibre.ebooks import DRMError
            self.summary.setText('Could not read these books.')
            if error[2] is None:
                msg = 'Could not compare these books. Click "Show details" for more information.'
            else:
                title = escape(self.title_of(error[2]))
                msg = f'{title} has DRM, so its text cannot be read.' if isinstance(error[0], DRMError) else (
                    f'Could not read the EPUB of {title}. It may be damaged. Click "Show details" for more information.')
            return error_dialog(self, 'Keep My Highlights', msg, det_msg=error[1], show=True)
        self.rows = rows
        self.fill_table()
    # }}}

    def fill_table(self):
        self.table.blockSignals(True)
        self.table.setRowCount(len(self.rows))
        for i, row in enumerate(self.rows):
            status = row.match.status
            first = QTableWidgetItem(LABELS[status])
            first.setToolTip(row.match.reason)
            flags = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
            if row.can_save:
                flags |= Qt.ItemFlag.ItemIsUserCheckable
                first.setCheckState(Qt.CheckState.Checked if status in (SAME, CLOSE) else Qt.CheckState.Unchecked)
            first.setFlags(flags)
            self.table.setItem(i, 0, first)
            for col, text in enumerate((row.highlight.get('highlighted_text') or '', row.new_text, row.chapter), 1):
                item = QTableWidgetItem(shorten(text))
                item.setToolTip(shorten(text, 600))
                self.table.setItem(i, col, item)
        self.table.blockSignals(False)
        counts = {}
        for row in self.rows:
            counts[row.match.status] = counts.get(row.match.status, 0) + 1
        if self.rows:
            text = 'Nothing is saved until you click Save. ' + ', '.join(
                f'{LABELS[s]}: {counts[s]}' for s in LABELS if s in counts)
            if self.source == self.target and (REVIEW in counts or MISSING in counts):
                text += (
                    '\nHighlights that are not found, or that you leave unticked, stay as they are. Calibre may show them'
                    ' on the wrong words, so you may want to delete them in the viewer.')
        else:
            text = 'There are no highlights to move in this direction.'
        self.summary.setText(text)
        self.update_button()
        if self.rows:
            self.table.setCurrentCell(0, 1)

    def chosen(self):
        return [
            row for i, row in enumerate(self.rows)
            if row.can_save and self.table.item(i, 0).checkState() == Qt.CheckState.Checked]

    def update_button(self, *a):
        n = len(self.chosen())
        self.save_button.setText(f'&Save {n} highlight{"" if n == 1 else "s"}')
        self.save_button.setEnabled(n > 0)

    def show_details(self, index, *a):
        if not 0 <= index < len(self.rows):
            return self.details.clear()
        row = self.rows[index]
        # Legible on both light and dark themes
        base = self.palette().base().color()
        mark = QColor('#5c4a00') if base.lightness() < 128 else QColor('#ffe58a')

        def passage(context, text):
            before, after = (' '.join(x.split()) for x in context)
            before += ' ' if context[0][-1:].isspace() else ''
            after = (' ' if context[1][:1].isspace() else '') + after
            body = '<br>'.join(escape(x) for x in text.splitlines())
            return (f'{"…" + escape(before[-160:]) if before else ""}<span style="background-color: {mark.name()}">'
                    f'{body}</span>{escape(after[:160]) + "…" if after else ""}')
        parts = [f'<p><b>{LABELS[row.match.status]}.</b> {escape(row.match.reason)}.</p>']
        parts.append(f'<p><b>Old copy</b><br>{passage(row.old_context, row.highlight.get("highlighted_text") or "")}</p>')
        if row.new_text:
            parts.append(f'<p><b>New copy</b><br>{passage(row.new_context, row.new_text)}</p>')
        if row.highlight.get('notes'):
            parts.append('<p><b>Your note</b><br>' + escape(row.highlight['notes']).replace('\n', '<br>') + '</p>')
        self.details.setHtml(''.join(parts))

    def swap(self):
        self.source, self.target = self.target, self.source
        self.start()

    def accept(self):
        try:
            self.saved = save(self.db, self.target, FMT, self.chosen())
        except Exception as e:
            return error_dialog(
                self, 'Keep My Highlights', f'Could not save your highlights: {escape(str(e))}',
                det_msg=traceback.format_exc(), show=True)
        self.job = None
        super().accept()

    def reject(self):
        self.job = None
        super().reject()
