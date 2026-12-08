"""In-memory PDF document: the bytes being viewed and edited, and where they are saved.

The whole file is read into memory when opened, so the file on disk is not
kept open — on Windows an open file can't be overwritten, which would make
Save fail. Viewers render :attr:`PdfDocument.data` rather than the file.

Edits go through :meth:`PdfDocument.apply`, which runs a function on a
``pypdf`` writer cloned from the current bytes and keeps the result only if
it succeeds. Saving always rewrites the whole file (no incremental update),
so an existing digital signature is invalidated by saving an edited
document.
"""

from __future__ import annotations

import contextlib
import errno
import os
import shutil
import tempfile
from collections.abc import Callable
from io import BytesIO
from pathlib import Path

from pypdf import PdfReader, PdfWriter


class PdfDocument:
    """A PDF held in memory, with its file path and unsaved-changes state."""

    def __init__(self, data: bytes, file_path: str | None = None) -> None:
        self._data = data
        self._file_path = file_path
        self._modified = False

    @classmethod
    def open(cls, file_path: str) -> PdfDocument:
        """Read the PDF at ``file_path`` into memory.

        Raises :class:`OSError` if the file can't be read. The content is not
        parsed here; the viewer reports files that aren't valid PDFs.
        """
        return cls(Path(file_path).read_bytes(), file_path)

    @property
    def data(self) -> bytes:
        """The document's current content (including unsaved edits)."""
        return self._data

    @property
    def file_path(self) -> str | None:
        """Where the document is saved, or ``None`` if it was never saved."""
        return self._file_path

    @property
    def is_modified(self) -> bool:
        """Whether there are edits that haven't been saved yet."""
        return self._modified

    def apply(self, edit: Callable[[PdfWriter], None]) -> None:
        """Run ``edit`` on a writer holding the current content and keep the result.

        If ``edit`` raises, the document is left unchanged.
        """
        writer = PdfWriter(clone_from=PdfReader(BytesIO(self._data)))
        edit(writer)
        output = BytesIO()
        writer.write(output)
        self._data = output.getvalue()
        self._modified = True

    def save(self, file_path: str | None = None) -> None:
        """Write the document to ``file_path`` (default: its current path).

        Afterwards the document belongs to ``file_path`` and has no unsaved
        changes. Raises :class:`OSError` on failure (the target is then left
        untouched) and :class:`ValueError` if the document has no path yet
        and none is given.
        """
        target = file_path or self._file_path
        if target is None:
            raise ValueError("The document has no file path yet; pass one to save().")
        write_file_atomically(target, self._data)
        self._file_path = target
        self._modified = False

    def save_copy(self, file_path: str) -> None:
        """Write the current content to ``file_path`` without changing this document.

        The document keeps its path and unsaved-changes state. Raises
        :class:`OSError` on failure.
        """
        write_file_atomically(file_path, self._data)


def write_file_atomically(file_path: str, data: bytes) -> None:
    """Replace the file at ``file_path`` with ``data``, all or nothing.

    The data is written to a temporary file in the same folder first and then
    moved over the target, so a failure (disk full, crash, file locked by
    another program) never leaves a half-written file behind. A read-only
    target is refused with :class:`PermissionError`.
    """
    target = Path(file_path)
    if target.exists() and not os.access(target, os.W_OK):
        raise PermissionError(errno.EACCES, "The file is read-only", str(target))

    fd, temp_name = tempfile.mkstemp(
        dir=target.parent, prefix=f".{target.name}.", suffix=".tmp"
    )
    try:
        with os.fdopen(fd, "wb") as temp_file:
            temp_file.write(data)
            temp_file.flush()
            os.fsync(temp_file.fileno())
        if target.exists():
            shutil.copymode(target, temp_name)
        os.replace(temp_name, target)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(temp_name)
        raise
