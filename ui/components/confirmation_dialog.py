"""Confirmation dialogs; destructive actions can require typing a phrase."""
from __future__ import annotations

from PySide6.QtWidgets import QWidget
from qfluentwidgets import BodyLabel, LineEdit, MessageBoxBase, SubtitleLabel


class ConfirmDialog(MessageBoxBase):
    def __init__(self, title: str, text: str, phrase: str | None, parent: QWidget | None) -> None:
        super().__init__(parent)
        self._phrase = phrase
        self.titleLabel = SubtitleLabel(title, self)
        body = BodyLabel(text, self)
        body.setWordWrap(True)
        self.viewLayout.addWidget(self.titleLabel)
        self.viewLayout.addWidget(body)
        self.edit: LineEdit | None = None
        if phrase:
            self.edit = LineEdit(self)
            self.edit.setPlaceholderText(f"Type {phrase} to continue")
            self.viewLayout.addWidget(self.edit)
        self.yesButton.setText("Confirm")
        self.cancelButton.setText("Cancel")
        self.widget.setMinimumWidth(460)

    def validate(self) -> bool:
        return self._phrase is None or (self.edit is not None and self.edit.text().strip() == self._phrase)


def confirm(parent: QWidget | None, title: str, text: str, phrase: str | None = None) -> bool:
    """Show a modal confirmation. Returns True only if the user explicitly confirmed."""
    return bool(ConfirmDialog(title, text, phrase, parent.window() if parent else None).exec())
