"""Update-available dialog and install flow."""

from __future__ import annotations

import subprocess
import sys

from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtWidgets import QApplication, QMessageBox

from jot import __version__
from jot.core.updater import GIT_INSTALL_URL, ReleaseInfo, install_release


class InstallWorker(QThread):
    finished_install = pyqtSignal(bool, str)

    def __init__(self, tag: str) -> None:
        super().__init__()
        self._tag = tag

    def run(self) -> None:
        ok, message = install_release(self._tag)
        self.finished_install.emit(ok, message)


def show_update_dialog(release: ReleaseInfo, on_skip_version) -> None:
    """Show Sparkle-style update prompt on the main thread."""
    app = QApplication.instance()
    parent = app.activeWindow() if app else None

    notes = release.notes[:400] + "…" if len(release.notes) > 400 else release.notes
    detail = f"A new version of Jot is available.\n\n"
    detail += f"Installed: {__version__}\n"
    detail += f"Latest: {release.version}\n"
    if notes:
        detail += f"\n{notes}\n"
    detail += f"\n{release.url}"

    box = QMessageBox(parent)
    box.setWindowTitle("Update Available")
    box.setText(f"Jot {release.version} is available")
    box.setInformativeText(detail)
    box.setStandardButtons(
        QMessageBox.StandardButton.Yes
        | QMessageBox.StandardButton.No
        | QMessageBox.StandardButton.Ignore
    )
    box.button(QMessageBox.StandardButton.Yes).setText("Update now")
    box.button(QMessageBox.StandardButton.No).setText("Later")
    box.button(QMessageBox.StandardButton.Ignore).setText("Skip this version")

    result = box.exec()
    if result == QMessageBox.StandardButton.Ignore:
        on_skip_version(release.version)
        return
    if result != QMessageBox.StandardButton.Yes:
        return

    progress = QMessageBox(parent)
    progress.setWindowTitle("Updating Jot")
    progress.setText("Downloading and installing the update…")
    progress.setStandardButtons(QMessageBox.StandardButton.NoButton)
    progress.show()
    QApplication.processEvents()

    worker = InstallWorker(release.tag)

    def done(ok: bool, message: str) -> None:
        progress.close()
        result_box = QMessageBox(parent)
        if ok:
            result_box.setIcon(QMessageBox.Icon.Information)
            result_box.setWindowTitle("Update complete")
            result_box.setText(message)
            result_box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            result_box.button(QMessageBox.StandardButton.Yes).setText("Restart now")
            result_box.button(QMessageBox.StandardButton.No).setText("Restart later")
            if result_box.exec() == QMessageBox.StandardButton.Yes:
                subprocess.Popen([sys.executable, "-m", "jot"])
                QApplication.instance().quit()
        else:
            result_box.setIcon(QMessageBox.Icon.Warning)
            result_box.setWindowTitle("Update failed")
            result_box.setText(f"Could not install the update.\n\n{message}")
            result_box.setInformativeText(
                f"You can update manually:\n"
                f'pip install --upgrade "{GIT_INSTALL_URL}@{release.tag}"'
            )
            result_box.addButton("Open release page", QMessageBox.ButtonRole.ActionRole)
            result_box.addButton(QMessageBox.StandardButton.Ok)
            clicked = result_box.exec()
            if result_box.clickedButton() and result_box.clickedButton().text() == "Open release page":
                import webbrowser
                webbrowser.open(release.url)

    worker.finished_install.connect(done)
    worker.start()


def show_no_update(parent=None) -> None:
    QMessageBox.information(parent, "No updates", "You're on the latest version of Jot.")


def show_check_failed(parent=None) -> None:
    QMessageBox.warning(
        parent,
        "Update check failed",
        "Could not reach GitHub to check for updates. Try again later.",
    )
