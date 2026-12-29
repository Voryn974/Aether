"""Aether uses Widgets and one WebEngine view. It never loads QML documents.

Keep linked Qt libraries and skip the unused QML plugin catalog.
"""

from PyInstaller.utils.hooks.qt import add_qt6_dependencies

hiddenimports, binaries, datas = add_qt6_dependencies(__file__)
