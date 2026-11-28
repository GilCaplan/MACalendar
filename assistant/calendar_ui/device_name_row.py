"""Settings ▸ Server ▸ "This computer": the name every surface shows for it.

Automatic until someone types one (TASKS item 62): the ComputerName on macOS,
the host name elsewhere. Saving writes `device:` in config.yaml (gitignored),
and "Reset to automatic" empties it again. The API re-reads the block when the
file changes, so the phone and the HUD pick a new name up without a restart.
"""
from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from assistant import config_store, device_identity

#: The platform choices; "" follows what the OS reports.
_PLATFORMS = (("", "Detected"), ("Mac", "Mac"), ("Linux", "Linux"), ("Windows", "Windows"))


class DeviceNameRow(QWidget):
    saved = pyqtSignal(str)

    def __init__(self, parent=None, config_path: str | None = None) -> None:
        super().__init__(parent)
        self._path = config_path or config_store.CONFIG_PATH
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        self.name_edit = QLineEdit()
        self.name_edit.setMaxLength(device_identity.MAX_NAME)
        self.name_edit.setToolTip("The name the phone, the History and \"what it did\" show for "
                                  "this computer. Leave it to the computer's own name, or type one.")
        self.platform_combo = QComboBox()
        for value, text in _PLATFORMS:
            self.platform_combo.addItem(text, value)
        self.save_button = QPushButton("Save name")
        self.reset_button = QPushButton("Reset to automatic")
        row.addWidget(self.name_edit, 1)
        row.addWidget(self.platform_combo)
        row.addWidget(self.save_button)
        row.addWidget(self.reset_button)
        lay.addLayout(row)
        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)   # a name is never markup
        lay.addWidget(self.status)
        self.save_button.clicked.connect(lambda: self._save())
        self.reset_button.clicked.connect(lambda: self._reset())
        self.refresh()

    def refresh(self) -> None:
        me = device_identity.this_device()
        self.name_edit.setText(me["name"])
        block = device_identity._configured()
        at = self.platform_combo.findData(device_identity.clean_name(block.get("platform")))
        self.platform_combo.setCurrentIndex(max(at, 0))
        how = "automatic — this computer's own name" if me["automatic"] else "set by hand"
        self.status.setText(f"{me['name']} · {me['platform']} ({how})")

    def _write(self, name: str, platform: str) -> bool:
        return config_store.set_values({"device": {"name": name, "platform": platform}},
                                       path=self._path)

    def _save(self) -> None:
        name = device_identity.clean_name(self.name_edit.text())
        # Typing the automatic name back is "automatic", not a pinned copy of it.
        if name == device_identity.automatic_name():
            name = ""
        if self._write(name, self.platform_combo.currentData() or ""):
            self.refresh()
            self.saved.emit(device_identity.this_device()["name"])
        else:
            self.status.setText("Could not save: config.yaml was not found.")

    def _reset(self) -> None:
        if self._write("", ""):
            self.refresh()
            self.saved.emit(device_identity.this_device()["name"])
        else:
            self.status.setText("Could not save: config.yaml was not found.")
