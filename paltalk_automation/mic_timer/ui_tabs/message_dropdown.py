"""Editable message picker with removable saved entries."""

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtWidgets import QComboBox, QMenu


class MessageDropdown(QComboBox):
    messages_changed = Signal()
    textChanged = Signal(str)

    def __init__(self, placeholder):
        super().__init__()
        self.setEditable(True)
        self.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.lineEdit().setPlaceholderText(placeholder)
        self.lineEdit().textChanged.connect(self.textChanged)
        self.lineEdit().returnPressed.connect(self.save_current_message)
        self.view().installEventFilter(self)
        self.view().setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.view().customContextMenuRequested.connect(self.show_message_menu)
        self.setToolTip('Press Enter to save a message. In the list, press Delete or right-click to remove one.')

    def text(self):
        return self.currentText()

    def setText(self, text):
        self.setEditText(text)

    def messages(self):
        return [self.itemText(index) for index in range(self.count())]

    def save_current_message(self):
        message = self.currentText().strip()
        if message and self.findText(message, Qt.MatchFlag.MatchExactly) < 0:
            self.addItem(message)
            self.setEditText(message)
            self.messages_changed.emit()

    def delete_message(self, index):
        if 0 <= index < self.count():
            current_text = self.currentText()
            removed = self.itemText(index)
            self.removeItem(index)
            self.setEditText('' if current_text == removed else current_text)
            self.messages_changed.emit()

    def eventFilter(self, watched, event):
        if watched is self.view() and event.type() == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Delete:
            self.delete_message(self.view().currentIndex().row())
            return True
        return super().eventFilter(watched, event)

    def show_message_menu(self, position):
        index = self.view().indexAt(position)
        if index.isValid():
            menu = QMenu(self)
            delete = menu.addAction('Delete saved message')
            if menu.exec(self.view().viewport().mapToGlobal(position)) == delete:
                self.delete_message(index.row())
