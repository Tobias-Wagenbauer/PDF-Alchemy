"""Read-only facts about a PDF and its file, shown in the sidebar's details.

:func:`read_document_info` reads the document's bytes (including unsaved
edits) and :func:`read_file_status` the file on disk; neither changes
anything. Digital signatures are only *detected*, not cryptographically
verified: each signature's byte range is checked against the file, which
tells whether the signed bytes are still where the signature says (and
whether anything was appended after signing), not whether the signature is
valid or the signer trusted.
"""

from __future__ import annotations

import os
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, timezone
from enum import Enum
from functools import partial
from io import BytesIO
from typing import Any

from asn1crypto import cms
from pypdf import PdfReader
from pypdf.constants import UserAccessPermissions
from pypdf.errors import PyPdfError
from pypdf.generic import ArrayObject, DictionaryObject, IndirectObject

# Malformed PDFs fail in many ways; one broken detail must not hide the rest.
_PARSE_ERRORS = (
    PyPdfError,
    ValueError,
    TypeError,
    KeyError,
    IndexError,
    AttributeError,
)

_POINTS_PER_MM = 72 / 25.4
_SIZE_TOLERANCE_MM = 2.0
#: Named paper sizes (portrait width x height, in mm).
_PAPER_SIZES_MM: tuple[tuple[str, float, float], ...] = (
    ("A0", 841, 1189),
    ("A1", 594, 841),
    ("A2", 420, 594),
    ("A3", 297, 420),
    ("A4", 210, 297),
    ("A5", 148, 210),
    ("A6", 105, 148),
    ("B4", 250, 353),
    ("B5", 176, 250),
    ("Letter", 215.9, 279.4),
    ("Legal", 215.9, 355.6),
    ("Tabloid", 279.4, 431.8),
)

#: What an encrypted PDF's permissions can forbid, in display order. The
#: last ones only exist from security handler revision 3 on.
_PERMISSIONS: tuple[tuple[UserAccessPermissions, str, int], ...] = (
    (UserAccessPermissions.PRINT, "printing", 2),
    (UserAccessPermissions.MODIFY, "editing", 2),
    (UserAccessPermissions.EXTRACT, "copying", 2),
    (UserAccessPermissions.ADD_OR_MODIFY, "commenting", 2),
    (UserAccessPermissions.FILL_FORM_FIELDS, "filling forms", 3),
    (UserAccessPermissions.ASSEMBLE_DOC, "assembling pages", 3),
)

_PDF_DATE = re.compile(
    r"^(?:D:)?(\d{4})(\d{2})?(\d{2})?(\d{2})?(\d{2})?(\d{2})?"
    r"(?:([Zz])|([+-])(\d{2})'?(\d{2})?'?)?"
)
# Content stream operators: begin text, show a string (after its operand),
# and begin inline image.
_BEGIN_TEXT = re.compile(rb"\bBT\b")
_SHOW_TEXT = re.compile(rb"[)>\]]\s*(?:Tj|TJ|'|\")")
_INLINE_IMAGE = re.compile(rb"\bBI\b")


class SignatureState(Enum):
    """Where a signature's signed bytes stand relative to the file."""

    #: The signature covers the whole file.
    COVERS_DOCUMENT = "covers_document"
    #: The signed bytes are intact, but more was appended after signing
    #: (e.g. a later signature or an incremental edit).
    CHANGED_AFTER = "changed_after"
    #: The byte range no longer matches the file: it was rewritten.
    BROKEN = "broken"


@dataclass(frozen=True)
class SignatureInfo:
    """One digital signature (or document timestamp) found in a PDF."""

    field_name: str
    signer: str | None
    signed_at: datetime | None
    is_timestamp: bool
    state: SignatureState


@dataclass(frozen=True)
class EncryptionInfo:
    """How an (openable without password) encrypted PDF is protected."""

    algorithm: str
    #: What the permissions forbid, e.g. ``("printing", "copying")``.
    restrictions: tuple[str, ...]


@dataclass(frozen=True)
class DocumentInfo:
    """Characteristics of a PDF read from its bytes."""

    pdf_version: str | None
    page_count: int
    #: Page size labels (see :func:`page_size_label`) with how many pages
    #: have them, in order of first appearance.
    page_sizes: tuple[tuple[str, int], ...]
    #: Pages that draw text, which can be searched and copied.
    text_pages: int
    #: Pages with images but no text, typically scanned.
    image_only_pages: int
    title: str | None
    author: str | None
    subject: str | None
    keywords: str | None
    creator: str | None
    producer: str | None
    created: datetime | None
    modified: datetime | None
    encryption: EncryptionInfo | None
    signatures: tuple[SignatureInfo, ...]


@dataclass(frozen=True)
class FileStatus:
    """The file on disk: size and modification time (``None`` if it's gone)."""

    size: int | None
    modified: datetime | None
    read_only: bool

    @property
    def exists(self) -> bool:
        return self.size is not None


def read_file_status(file_path: str) -> FileStatus:
    """Size, modification time and read-only flag of the file at ``file_path``."""
    try:
        stat = os.stat(file_path)
    except OSError:
        return FileStatus(None, None, False)
    return FileStatus(
        stat.st_size,
        datetime.fromtimestamp(stat.st_mtime),
        not os.access(file_path, os.W_OK),
    )


def read_document_info(data: bytes) -> DocumentInfo:
    """Read the details of the PDF ``data``.

    Raises :class:`pypdf.errors.PyPdfError` (or :class:`ValueError`) if the
    data can't be parsed at all; details that can't be read individually
    are left empty instead.
    """
    reader = PdfReader(BytesIO(data))
    page_count = len(reader.pages)
    info = _attempt(lambda: _info_dict(reader), {})
    sizes = _attempt(lambda: _page_sizes(reader), ())
    text_pages, image_only_pages = _attempt(lambda: _text_layer(reader), (0, 0))
    return DocumentInfo(
        pdf_version=_attempt(lambda: _pdf_version(reader), None),
        page_count=page_count,
        page_sizes=sizes,
        text_pages=text_pages,
        image_only_pages=image_only_pages,
        title=info.get("title"),
        author=info.get("author"),
        subject=info.get("subject"),
        keywords=info.get("keywords"),
        creator=info.get("creator"),
        producer=info.get("producer"),
        created=info.get("created"),
        modified=info.get("modified"),
        encryption=_attempt(lambda: _encryption(reader), None),
        signatures=_attempt(lambda: _signatures(reader, data), ()),
    )


def read_signatures(data: bytes) -> tuple[SignatureInfo, ...]:
    """Only the digital signatures of the PDF ``data`` (none if it can't be read).

    Much quicker than :func:`read_document_info` for long documents.
    """
    try:
        reader = PdfReader(BytesIO(data))
    except _PARSE_ERRORS:
        return ()
    return _attempt(lambda: _signatures(reader, data), ())


def page_size_label(width_pt: float, height_pt: float) -> str:
    """``"A4 portrait"``, ``"Letter landscape"`` or ``"200 × 300 mm"``."""
    width, height = width_pt / _POINTS_PER_MM, height_pt / _POINTS_PER_MM
    short, long = sorted((width, height))
    for name, paper_short, paper_long in _PAPER_SIZES_MM:
        if (
            abs(short - paper_short) <= _SIZE_TOLERANCE_MM
            and abs(long - paper_long) <= _SIZE_TOLERANCE_MM
        ):
            return f"{name} {'portrait' if height >= width else 'landscape'}"
    return f"{round(width)} \u00d7 {round(height)} mm"


def format_size(size: int) -> str:
    """``"512 bytes"``, ``"1.2 MB"``, ``"34 KB"`` (1 KB = 1024 bytes, like Explorer)."""
    if size < 1024:
        return "1 byte" if size == 1 else f"{size} bytes"
    value = float(size)
    for unit in ("KB", "MB", "GB", "TB"):
        value /= 1024
        if value < 1024 or unit == "TB":
            return f"{value:.1f} {unit}" if value < 10 else f"{value:.0f} {unit}"
    raise AssertionError("unreachable")


def parse_pdf_date(text: str | None) -> datetime | None:
    """Parse a PDF date string (``D:YYYYMMDDHHmmSS+HH'mm'``); ``None`` if invalid.

    Dates without a time zone are returned naive (as local time).
    """
    if not text:
        return None
    match = _PDF_DATE.match(text.strip())
    if match is None:
        return None
    year, month, day, hour, minute, second, utc, sign, tz_hour, tz_minute = (
        match.groups()
    )
    tz: timezone | None = None
    if utc:
        tz = UTC
    elif sign:
        offset = timedelta(hours=int(tz_hour), minutes=int(tz_minute or 0))
        tz = timezone(-offset if sign == "-" else offset)
    try:
        return datetime(
            int(year),
            int(month or 1),
            int(day or 1),
            int(hour or 0),
            int(minute or 0),
            int(second or 0),
            tzinfo=tz,
        )
    except ValueError:
        return None


# -- Internal ----------------------------------------------------------------


def _attempt[T](read: Callable[[], T], default: T) -> T:
    try:
        return read()
    except _PARSE_ERRORS:
        return default


def _resolve(value: Any) -> Any:
    return value.get_object() if isinstance(value, IndirectObject) else value


def _text(value: Any) -> str | None:
    value = _resolve(value)
    if value is None:
        return None
    if isinstance(value, bytes):
        value = value.decode("latin-1")
    text = str(value).strip()
    return text or None


def _pdf_version(reader: PdfReader) -> str | None:
    versions = []
    if match := re.match(r"%PDF-(\d+\.\d+)", reader.pdf_header):
        versions.append(match.group(1))
    # A newer version in the catalog overrides the header (PDF 1.4+).
    catalog_version = _text(reader.trailer["/Root"].get("/Version"))
    if catalog_version and re.fullmatch(r"/?\d+\.\d+", catalog_version):
        versions.append(catalog_version.lstrip("/"))
    if not versions:
        return None
    return max(versions, key=lambda v: tuple(int(part) for part in v.split(".")))


def _info_dict(reader: PdfReader) -> dict[str, Any]:
    """Title, author, ... from the Info dictionary, falling back to XMP."""
    info: dict[str, Any] = {}
    metadata = reader.metadata
    if metadata is not None:
        for key, name in (
            ("title", "/Title"),
            ("author", "/Author"),
            ("subject", "/Subject"),
            ("keywords", "/Keywords"),
            ("creator", "/Creator"),
            ("producer", "/Producer"),
        ):
            info[key] = _text(metadata.get(name))
        info["created"] = parse_pdf_date(_text(metadata.get("/CreationDate")))
        info["modified"] = parse_pdf_date(_text(metadata.get("/ModDate")))
    if not all(info.get(key) for key in ("title", "author", "created")):
        _attempt(lambda: _merge_xmp(reader, info), None)
    return info


def _merge_xmp(reader: PdfReader, info: dict[str, Any]) -> None:
    xmp = reader.xmp_metadata
    if xmp is None:
        return

    def language_text(values: Any) -> str | None:
        if not values:
            return None
        return _text(values.get("x-default") or next(iter(values.values())))

    fallbacks: dict[str, Callable[[], Any]] = {
        "title": lambda: language_text(xmp.dc_title),
        "author": lambda: _text(", ".join(xmp.dc_creator or [])),
        "subject": lambda: language_text(xmp.dc_description),
        "keywords": lambda: _text(xmp.pdf_keywords),
        "creator": lambda: _text(xmp.xmp_creator_tool),
        "producer": lambda: _text(xmp.pdf_producer),
        "created": lambda: xmp.xmp_create_date,
        "modified": lambda: xmp.xmp_modify_date,
    }
    for key, read in fallbacks.items():
        if not info.get(key):
            info[key] = _attempt(read, None)


def _page_sizes(reader: PdfReader) -> tuple[tuple[str, int], ...]:
    counts: dict[str, int] = {}
    for page in reader.pages:
        box = page.cropbox
        width, height = float(box.width), float(box.height)
        if page.rotation % 180 == 90:
            width, height = height, width
        label = page_size_label(abs(width), abs(height))
        counts[label] = counts.get(label, 0) + 1
    return tuple(counts.items())


def _text_layer(reader: PdfReader) -> tuple[int, int]:
    """Pages that draw text, and pages with images but no text."""
    cache: dict[int, tuple[bool, bool]] = {}
    text_pages = image_only_pages = 0
    for page in reader.pages:
        contents = page.get_contents()
        has_text, has_image = _content_kinds(
            contents.get_data() if contents is not None else b"",
            page.get("/Resources"),
            cache,
        )
        if has_text:
            text_pages += 1
        elif has_image:
            image_only_pages += 1
    return text_pages, image_only_pages


def _content_kinds(
    content: bytes, resources: Any, cache: dict[int, tuple[bool, bool]]
) -> tuple[bool, bool]:
    """Whether a content stream (incl. the forms it may use) draws text / images.

    Fonts in the resources don't tell: some writers list them on every page.
    Invisible OCR text counts as text, which is what makes it searchable.
    """
    has_text = bool(_BEGIN_TEXT.search(content) and _SHOW_TEXT.search(content))
    has_image = bool(_INLINE_IMAGE.search(content))
    resources = _resolve(resources)
    xobjects = (
        _resolve(resources.get("/XObject"))
        if isinstance(resources, DictionaryObject)
        else None
    )
    if not isinstance(xobjects, DictionaryObject):
        return has_text, has_image
    for reference in xobjects.values():
        if has_text and has_image:
            break
        key = reference.idnum if isinstance(reference, IndirectObject) else None
        if key is not None and key in cache:
            text, image = cache[key]
        else:
            if key is not None:
                cache[key] = (False, False)  # guards against cycles
            text, image = _xobject_kinds(_resolve(reference), cache)
            if key is not None:
                cache[key] = (text, image)
        has_text = has_text or text
        has_image = has_image or image
    return has_text, has_image


def _xobject_kinds(
    xobject: Any, cache: dict[int, tuple[bool, bool]]
) -> tuple[bool, bool]:
    if not isinstance(xobject, DictionaryObject):
        return False, False
    subtype = xobject.get("/Subtype")
    if subtype == "/Image":
        return False, True
    if subtype == "/Form" and hasattr(xobject, "get_data"):
        return _content_kinds(xobject.get_data(), xobject.get("/Resources"), cache)
    return False, False


def _encryption(reader: PdfReader) -> EncryptionInfo | None:
    if not reader.is_encrypted:
        return None
    encrypt = _resolve(reader.trailer["/Encrypt"])
    revision = int(encrypt.get("/R", 2))
    permissions = reader.user_access_permissions
    restrictions = tuple(
        name
        for flag, name, min_revision in _PERMISSIONS
        if permissions is not None
        and revision >= min_revision
        and not permissions & flag
    )
    return EncryptionInfo(_encryption_algorithm(encrypt), restrictions)


def _encryption_algorithm(encrypt: DictionaryObject) -> str:
    handler = _text(encrypt.get("/Filter")) or ""
    if handler != "/Standard":
        return handler.lstrip("/") or "Unknown"
    version = int(encrypt.get("/V", 0))
    length = int(encrypt.get("/Length", 40))
    if version >= 5:
        return "AES-256"
    if version == 4:
        filters = _resolve(encrypt.get("/CF")) or {}
        crypt_filter = _resolve(filters.get(encrypt.get("/StmF"))) or {}
        method = crypt_filter.get("/CFM")
        if method == "/AESV2":
            return "AES-128"
        if method == "/AESV3":
            return "AES-256"
        return f"RC4 {length}-bit"
    return f"RC4 {length if version >= 2 else 40}-bit"


def _signatures(reader: PdfReader, data: bytes) -> tuple[SignatureInfo, ...]:
    acroform = _resolve(reader.trailer["/Root"].get("/AcroForm"))
    if not isinstance(acroform, DictionaryObject):
        return ()
    signatures: list[SignatureInfo] = []
    fields = _resolve(acroform.get("/Fields"))
    if isinstance(fields, ArrayObject):
        _collect_signatures(fields, "", None, data, signatures, set())
    return tuple(signatures)


def _collect_signatures(
    fields: ArrayObject,
    parent_name: str,
    parent_type: Any,
    data: bytes,
    signatures: list[SignatureInfo],
    seen: set[int],
) -> None:
    for reference in fields:
        if isinstance(reference, IndirectObject):
            if reference.idnum in seen:
                continue
            seen.add(reference.idnum)
        field = _resolve(reference)
        if not isinstance(field, DictionaryObject):
            continue
        partial_name = _text(field.get("/T"))
        name = ".".join(filter(None, (parent_name, partial_name)))
        field_type = field.get("/FT", parent_type)
        value = _resolve(field.get("/V"))
        if field_type == "/Sig" and isinstance(value, DictionaryObject):
            signature = _attempt(partial(_signature, name, value, data), None)
            if signature is not None:
                signatures.append(signature)
        kids = _resolve(field.get("/Kids"))
        if isinstance(kids, ArrayObject):
            _collect_signatures(kids, name, field_type, data, signatures, seen)


def _signature(name: str, value: DictionaryObject, data: bytes) -> SignatureInfo:
    is_timestamp = (
        value.get("/Type") == "/DocTimeStamp"
        or value.get("/SubFilter") == "/ETSI.RFC3161"
    )
    contents = _resolve(value.get("/Contents"))
    contents = bytes(contents) if isinstance(contents, bytes) else b""
    cms_signer, cms_time = _attempt(lambda: _cms_details(contents), (None, None))
    return SignatureInfo(
        field_name=name,
        signer=_text(value.get("/Name")) or cms_signer,
        signed_at=cms_time or parse_pdf_date(_text(value.get("/M"))),
        is_timestamp=is_timestamp,
        state=_signature_state(value.get("/ByteRange"), contents, data),
    )


def _signature_state(byte_range: Any, contents: bytes, data: bytes) -> SignatureState:
    """Check the signed byte range against the file (no cryptography)."""
    try:
        start, first_length, second_start, second_length = (
            int(_resolve(number)) for number in _resolve(byte_range)
        )
    except _PARSE_ERRORS:
        return SignatureState.BROKEN
    end = second_start + second_length
    if not (
        start == 0
        and 0 < first_length < second_start
        and end <= len(data)
        and data[first_length : first_length + 1] == b"<"
        and data[second_start - 1 : second_start] == b">"
    ):
        return SignatureState.BROKEN
    try:
        signed_contents = bytes.fromhex(
            data[first_length + 1 : second_start - 1].decode("ascii")
        )
    except ValueError:
        return SignatureState.BROKEN
    if signed_contents.rstrip(b"\0") != contents.rstrip(b"\0"):
        return SignatureState.BROKEN
    if data[end:].strip():
        return SignatureState.CHANGED_AFTER
    return SignatureState.COVERS_DOCUMENT


def _cms_details(contents: bytes) -> tuple[str | None, datetime | None]:
    """Signer name and signing time from a signature's CMS data (not verified)."""
    # The contents are zero-padded to their reserved size.
    signed_data = cms.ContentInfo.load(contents, strict=False)["content"]
    signer_info = signed_data["signer_infos"][0]
    signed_at: datetime | None = None
    if signed_data["encap_content_info"]["content_type"].native == "tst_info":
        # A document timestamp: the time comes from the timestamp token.
        signed_at = (
            signed_data["encap_content_info"]["content"].parsed["gen_time"].native
        )
    else:
        for attribute in signer_info["signed_attrs"] or []:
            if attribute["type"].native == "signing_time":
                signed_at = attribute["values"][0].native
    certificate = _signer_certificate(signed_data, signer_info["sid"])
    signer = None
    if certificate is not None:
        subject = certificate.subject.native
        signer = subject.get("common_name") or certificate.subject.human_friendly
    return _text(signer), signed_at


def _signer_certificate(signed_data: Any, sid: Any) -> Any:
    certificates = [
        choice.chosen
        for choice in signed_data["certificates"] or []
        if choice.name == "certificate"
    ]
    for certificate in certificates:
        if sid.name == "issuer_and_serial_number":
            if (
                certificate.issuer == sid.chosen["issuer"]
                and certificate.serial_number == sid.chosen["serial_number"].native
            ):
                return certificate
        elif certificate.key_identifier == sid.chosen.native:
            return certificate
    return certificates[0] if certificates else None
