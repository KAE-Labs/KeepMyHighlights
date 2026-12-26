# Security

## Reporting a vulnerability

Please don't open a public issue or post it on the forum. Report it privately with GitHub's
[Report a vulnerability](https://github.com/KAE-Labs/KeepMyHighlights/security/advisories/new) form. Only you and the
maintainers can see the report. You need a GitHub account to use it.

It helps to include:

- your versions of the plugin, calibre and your operating system
- what happens and how to reproduce it
- a small test EPUB, if a book file triggers the problem (please don't send copyrighted books)

If a highlight just ends up in the wrong place, that's a normal bug, so please open an
[issue](https://github.com/KAE-Labs/KeepMyHighlights/issues) instead.

## Supported versions

Security fixes go into the [latest release](https://github.com/KAE-Labs/KeepMyHighlights/releases/latest). Older versions
don't get separate fixes.

## What the plugin can access

- **Reads** the EPUB files, titles, authors and highlights of the books you select.
- **Writes** highlights to your calibre library, and only after you click **Save**. It uses calibre's own function for
  saving highlights and does not change your book files.
- **No network access.** The plugin does not connect to the internet, collect usage data, or use accounts or passwords.

## Untrusted books

EPUB files can come from anywhere, so the plugin treats their contents as untrusted. It uses calibre's own EPUB code to
open them, never runs scripts from a book, and escapes text from books and notes before showing it as formatted text.

A problem in calibre itself should be reported to the [calibre project](https://calibre-ebook.com/bugs).

## Downloads

Get the plugin from the [releases page](https://github.com/KAE-Labs/KeepMyHighlights/releases) or its MobileRead thread.
calibre warns you before installing any plugin because plugins can run code on your computer, so avoid copies from
anywhere else.
