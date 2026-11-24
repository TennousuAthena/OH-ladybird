#!/usr/bin/env python3
"""Exercise Qt's public clipboard and dialog contract without a desktop clipboard."""
import secrets
import tempfile
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QSettings, QUrl
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog


def main():
    with tempfile.TemporaryDirectory() as directory:
        for fmt in (QSettings.NativeFormat, QSettings.IniFormat):
            QSettings.setPath(fmt, QSettings.UserScope, directory)
        QSettings.setDefaultFormat(QSettings.IniFormat)
        app = QApplication(['0049-test', '-platform', 'offscreen'])
        if app.platformName() != 'offscreen':
            raise RuntimeError('requires the in-memory offscreen clipboard')
        QCoreApplication.setOrganizationName('0049-test')
        token = secrets.token_hex(16)
        board = app.clipboard()
        board.setText(token)
        assert board.text() == token
        sample = Path(directory) / ('选择 #% ' + token + '.txt')
        sample.write_text(token)
        dialog = QFileDialog(None, 'isolated', directory)
        dialog.setOption(QFileDialog.DontUseNativeDialog)
        dialog.setFileMode(QFileDialog.ExistingFile)
        results = []
        dialog.finished.connect(lambda result: results.append(dialog.selectedUrls() if result == QDialog.Accepted else []))
        dialog.open()
        dialog.reject()
        dialog.open()
        dialog.selectFile(str(sample))
        dialog.accept()
        assert results == [[], [QUrl.fromLocalFile(str(sample))]]
        assert Path(results[1][0].toLocalFile()).read_text() == token
        destination = Path(directory) / ('另存为 ' + token + '.txt')
        dialog.setAcceptMode(QFileDialog.AcceptSave)
        dialog.setFileMode(QFileDialog.AnyFile)
        dialog.open()
        dialog.selectFile(str(destination))
        dialog.accept()
        assert results[-1] == [QUrl.fromLocalFile(str(destination))]
        print('PASS: offscreen clipboard, picker cancel/accept, save URL')


if __name__ == '__main__':
    main()
