"""Compressing through ``MainWindow``: Edit → Compress (current tab) and the tab menu."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QMessageBox
from reportlab.pdfgen import canvas

from pdfalchemy.core.compress import CompressionResult, CompressionSettings, ImageLevel
from pdfalchemy.ui import main_window
from pdfalchemy.ui.compress_dialog import (
    CompressAnswer,
    CompressChoice,
    CompressDialog,
)
from pdfalchemy.ui.main_window import MainWindow

Button = QMessageBox.StandardButton
STRONG = CompressionSettings(False, ImageLevel.HIGH)


def _uncompressed_pdf(name: str) -> bytes:
    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pageCompression=0)
    for page in range(3):
        for line in range(30):
            pdf.drawString(60, 760 - line * 20, f"{name} page {page + 1} line {line}")
        pdf.showPage()
    pdf.save()
    return buffer.getvalue()


@pytest.fixture
def pdf_paths(tmp_path):
    paths = []
    for name in ("alpha.pdf", "beta.pdf", "gamma.pdf"):
        path = tmp_path / name
        path.write_bytes(_uncompressed_pdf(name))
        paths.append(str(path))
    return paths


@pytest.fixture
def window(qtbot):
    win = MainWindow()
    win.summaries = []
    win._show_compression_summary = win.summaries.append
    # Closing the window must not wait for the (modal) unsaved-changes prompt.
    win._ask_save_changes = lambda _content: Button.Discard
    qtbot.addWidget(win)
    win.resize(1100, 700)
    win.show()
    qtbot.waitExposed(win)
    return win


@pytest.fixture
def dialog(monkeypatch):
    """Scripted settings dialogs: ``answers`` (default: compress as prefilled)."""
    scripted = SimpleNamespace(answers=[], calls=[])

    def ask(_parent, name, settings, *, position, count, signed, apply_to_remaining):
        scripted.calls.append((name, position, count, signed, settings))
        if scripted.answers:
            return scripted.answers.pop(0)
        return CompressAnswer(CompressChoice.COMPRESS, settings, apply_to_remaining)

    monkeypatch.setattr(main_window, "ask_compression_settings", ask)
    return scripted


@pytest.fixture
def save_prompt(monkeypatch):
    """Save dialogs that accept the suggested path, recording the suggestions."""
    suggestions = []

    def prompt(_parent, _title, suggested):
        suggestions.append(suggested)
        return suggested

    monkeypatch.setattr(main_window, "prompt_save_pdf_path", prompt)
    return suggestions


def _compressed(path: str) -> Path:
    source = Path(path)
    return source.with_name(f"{source.stem}_compressed.pdf")


def _select_all_tabs(qtbot, bar):
    for index, modifier in (
        (0, Qt.KeyboardModifier.NoModifier),
        (bar.count() - 1, Qt.KeyboardModifier.ShiftModifier),
    ):
        rect = bar.tabRect(index)
        qtbot.mouseClick(
            bar,
            Qt.MouseButton.LeftButton,
            modifier,
            QPoint(rect.left() + 8, rect.center().y()),
        )


def test_edit_compress_saves_a_smaller_copy_next_to_the_document_and_opens_it(
    window, pdf_paths, dialog, save_prompt
):
    assert not window.compress_action.isEnabled()
    window.open_path(pdf_paths[0])
    window.open_path(pdf_paths[1])
    assert window.compress_action.isEnabled()

    window.compress_action.trigger()

    target = _compressed(pdf_paths[1])
    assert dialog.calls == [("beta.pdf", 1, 1, False, CompressionSettings())]
    assert save_prompt == [str(target)]
    assert target.stat().st_size < Path(pdf_paths[1]).stat().st_size
    assert window._tabs.count() == 3
    assert window._tabs.current_viewer().file_path == str(target)
    [[outcome]] = window.summaries
    assert outcome.startswith("beta.pdf: ")
    assert "(−" in outcome
    assert outcome.endswith("saved as beta_compressed.pdf")


def test_tab_menu_compresses_all_selected_documents_and_remembers_the_settings(
    qtbot, window, pdf_paths, dialog, save_prompt
):
    for path in pdf_paths:
        window.open_path(path)
    bar = window._tabs.tab_bar
    _select_all_tabs(qtbot, bar)
    dialog.answers.append(
        CompressAnswer(CompressChoice.COMPRESS, STRONG, apply_to_remaining=True)
    )

    menu = bar.context_menu_for(2)
    assert menu.compress_action.text() == "Compress 3 documents..."
    menu.compress_action.trigger()

    # Asked once, for the first document; the rest used the same settings.
    assert dialog.calls == [("alpha.pdf", 1, 3, False, CompressionSettings())]
    assert all(_compressed(path).exists() for path in pdf_paths)
    assert len(window.summaries[0]) == 3

    dialog.answers.append(CompressAnswer(CompressChoice.CANCEL, STRONG))
    window.compress_action.trigger()
    assert dialog.calls[-1][4] == STRONG


def test_skip_leaves_out_one_document_and_cancel_the_rest(
    qtbot, window, pdf_paths, dialog, save_prompt
):
    for path in pdf_paths:
        window.open_path(path)
    _select_all_tabs(qtbot, window._tabs.tab_bar)
    dialog.answers += [
        CompressAnswer(CompressChoice.COMPRESS, STRONG),
        CompressAnswer(CompressChoice.SKIP, STRONG),
        CompressAnswer(CompressChoice.CANCEL, STRONG),
    ]

    window._tabs.tab_bar.context_menu_for(0).compress_action.trigger()

    assert [call[:2] for call in dialog.calls] == [
        ("alpha.pdf", 1),
        ("beta.pdf", 2),
        ("gamma.pdf", 3),
    ]
    # Each dialog starts with the settings chosen in the one before.
    assert dialog.calls[1][4] == STRONG
    assert [_compressed(path).exists() for path in pdf_paths] == [True, False, False]
    assert len(window.summaries[0]) == 1


def test_a_signed_document_is_asked_about_even_after_apply_to_all(
    qtbot, window, pdf_paths, dialog, save_prompt, sign_pdf
):
    signed = Path(pdf_paths[1])
    signed.write_bytes(sign_pdf(signed.read_bytes()))
    for path in pdf_paths:
        window.open_path(path)
    _select_all_tabs(qtbot, window._tabs.tab_bar)
    dialog.answers.append(
        CompressAnswer(CompressChoice.COMPRESS, STRONG, apply_to_remaining=True)
    )

    window._tabs.tab_bar.context_menu_for(0).compress_action.trigger()

    assert [(call[0], call[3]) for call in dialog.calls] == [
        ("alpha.pdf", False),
        ("beta.pdf", True),
    ]
    assert all(_compressed(path).exists() for path in pdf_paths)


def test_a_copy_that_isnt_smaller_is_not_saved(
    monkeypatch, window, pdf_paths, dialog, save_prompt
):
    monkeypatch.setattr(
        main_window,
        "run_compression",
        lambda _parent, _title, data, _settings: CompressionResult(
            data + b"\n", len(data)
        ),
    )
    window.open_path(pdf_paths[0])

    window.compress_action.trigger()

    assert save_prompt == []
    assert window._tabs.count() == 1
    [[outcome]] = window.summaries
    assert outcome.endswith("couldn't be made smaller, not saved")


def test_unsaved_edits_are_saved_first_or_the_saved_version_is_compressed(
    monkeypatch, window, pdf_paths, dialog, save_prompt
):
    compressed = []

    def run(_parent, _title, data, _settings):
        compressed.append(data)
        return CompressionResult(data, len(data))

    monkeypatch.setattr(main_window, "run_compression", run)
    window.open_path(pdf_paths[0])
    viewer = window._tabs.current_viewer()
    viewer.apply_edit(lambda writer: writer.pages[0].rotate(90))
    answers = [Button.Cancel, Button.Discard, Button.Save]
    window._ask_save_before_compressing = lambda _viewer: answers.pop(0)
    on_disk = Path(pdf_paths[0]).read_bytes()

    window.compress_action.trigger()
    assert dialog.calls == []
    assert compressed == []

    window.compress_action.trigger()
    assert compressed == [on_disk]
    assert viewer.is_modified

    window.compress_action.trigger()
    assert not viewer.is_modified
    assert compressed[-1] == Path(pdf_paths[0]).read_bytes() != on_disk


def test_compress_dialog_offers_skip_apply_to_all_and_warns_about_signatures(qtbot):
    batch = CompressDialog(
        "a.pdf", CompressionSettings(), position=1, count=3, signed=True
    )
    qtbot.addWidget(batch)
    assert batch.signature_warning is not None
    assert batch.skip_button is not None
    assert batch.apply_all_check is not None

    batch.lossless_check.setChecked(False)
    batch.level_buttons[ImageLevel.NONE].setChecked(True)
    assert not batch.compress_button.isEnabled()
    batch.level_buttons[ImageLevel.LOW].setChecked(True)
    assert batch.compress_button.isEnabled()
    batch.apply_all_check.setChecked(True)
    batch.compress_button.click()
    assert batch.answer() == CompressAnswer(
        CompressChoice.COMPRESS, CompressionSettings(False, ImageLevel.LOW), True
    )

    last = CompressDialog("c.pdf", CompressionSettings(), position=3, count=3)
    single = CompressDialog("a.pdf", CompressionSettings())
    for dialog in (last, single):
        qtbot.addWidget(dialog)
        assert dialog.signature_warning is None
        assert dialog.apply_all_check is None
    assert single.skip_button is None


def test_compress_is_only_offered_for_documents(window, pdf_paths):
    window.open_path(pdf_paths[0])
    window.open_path(pdf_paths[1])
    window._tabs.open_merge([0, 1])

    assert not window.compress_action.isEnabled()
