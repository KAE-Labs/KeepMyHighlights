<p align="center">
  <img src="docs/banner.png" alt="Keep My Highlights: New copy, same notes." width="640">
</p>

# Keep My Highlights

**New copy, same notes.** A calibre plugin that moves your highlights and notes to a new edition or copy of a book.

calibre stores highlights separately for each book, so a new edition starts with none. This plugin finds each
highlighted passage in the new copy, even if the wording has changed a little, and shows you the result before it saves
anything.

## Install

1. Download `KeepMyHighlights.zip` from the [latest release](https://github.com/KAE-Labs/KeepMyHighlights/releases/latest), or build it with `python build.py` (it is written to `dist/`).
2. In calibre, go to **Preferences → Plugins → Load plugin from file** and choose the zip.
3. Click **OK** when calibre asks where to put the button, then restart calibre.

If you don't see the button, click the **⋮** at the right end of the toolbar, since a full toolbar hides extra buttons
there. You can also change where it appears under **Preferences → Toolbars & menus**.

## Use

- **Two copies of a book:** select both and click **Keep My Highlights**. If both have highlights,
  the one you added to calibre first is treated as the old copy. Use **Swap direction** if that is wrong.
- **You replaced the file inside one book:** select just that book. Its highlights are matched to the new file.

| Result | Meaning | Ticked for you |
|---|---|---|
| Same text | Found word for word | Yes |
| Text changed | Found with small differences | Yes |
| Please check | The best guess, for example a short phrase that appears many times, or a highlight you deleted from the new copy | No |
| Not found | Nothing similar enough | Can't be saved |
| Already there | Nothing to do | Not needed |

Select a row to see the passage in both copies. When you copy between two books, the old one is not changed.

## Limits

- EPUB only, and only highlights made in the calibre viewer on books opened from your library.
- Bookmarks and reading position are not moved.
- Books with DRM can't be read.
- Japanese highlights that include furigana may not be matched.
- When you replace a file inside one book, the old text is usually gone, so repeated phrases need checking by hand.
  Highlights that are not found, or that you leave unticked, stay as they are, and calibre may show them on the wrong
  words.

calibre 9.21 and later can already re-anchor highlights after small edits within the same file. This plugin is for the
cases that doesn't cover: different editions, separate copies, and changed wording.

## Development

Needs calibre 9 or later. Tested on calibre 9.9 on Windows.

```
calibre-debug tests/run.py
python build.py
```

## License

GPL v3. Made by [KAE Labs](https://kaelabs.dev).
