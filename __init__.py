__license__ = 'GPL v3'
__copyright__ = '2026, KAE Labs LLC'

from calibre.customize import InterfaceActionBase


class KeepMyHighlightsPlugin(InterfaceActionBase):
    name = 'Keep My Highlights'
    description = 'Move your highlights and notes to a new edition or copy of a book. New copy, same notes.'
    supported_platforms = ['windows', 'osx', 'linux']
    author = 'KAE Labs'
    version = (0, 1, 2)
    # Tested on 9.9. Older releases may work but have not been tried.
    minimum_calibre_version = (9, 0, 0)

    actual_plugin = 'calibre_plugins.keep_my_highlights.ui:KeepMyHighlightsAction'
