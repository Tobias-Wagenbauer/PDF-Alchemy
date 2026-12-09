"""Making PDFs smaller: a lossless cleanup and/or recompressing their images.

The **lossless cleanup** rewrites the file with ``pikepdf`` (qpdf): streams
are (re)compressed at the highest Flate level, small objects are packed into
object streams, identical images and forms are stored once, and unused
resources, page thumbnails and earlier revisions (incremental updates) are
dropped. What the pages show doesn't change.

**Image compression** downsamples each image to at most the level's
resolution at the size it is shown on its pages, and stores it as a JPEG of
the level's quality. Bilevel (1-bit), 16-bit, CMYK and JPEG 2000 images,
masks and images whose new version wouldn't be clearly smaller are kept.

Either way the whole file is rewritten, so digital signatures in it are no
longer valid afterwards.
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from enum import Enum
from io import BytesIO

import pikepdf
from pikepdf import Name, ObjectStreamMode, PdfImage
from PIL import Image

#: An image is only recompressed if its new version is smaller than this
#: share of the old one, unless it was downsampled.
_MIN_GAIN = 0.9
#: Images whose stored data is smaller than this (bytes) are kept as they are.
_MIN_IMAGE_BYTES = 2048
#: A downsampling that keeps more than this share of the pixels per side
#: isn't worth the loss.
_MAX_SCALE = 0.95

_IDENTITY = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)

# Malformed PDFs fail in many ways (see also core/info.py).
_PROCESSING_ERRORS = (
    pikepdf.PdfError,
    ValueError,
    TypeError,
    KeyError,
    IndexError,
    AttributeError,
)

type _Matrix = tuple[float, float, float, float, float, float]
type _ObjectId = tuple[int, int]

# pikepdf is only used here, so its (process-wide) setting can be set once.
pikepdf.settings.set_flate_compression_level(9)


class ImageLevel(Enum):
    """How strongly images are compressed: (max. resolution in DPI, JPEG quality)."""

    NONE = (0, 0)
    LOW = (300, 85)
    MEDIUM = (150, 75)
    HIGH = (96, 60)

    @property
    def max_dpi(self) -> int:
        return self.value[0]

    @property
    def jpeg_quality(self) -> int:
        return self.value[1]


class CompressionStep(Enum):
    """What :func:`compress_pdf` is doing, reported to its ``progress`` callback."""

    READING = "reading"
    IMAGES = "images"
    WRITING = "writing"


#: ``progress(step, done, total)``; ``total`` is 0 when unknown. It may raise
#: (e.g. :class:`CompressionCancelled`) to stop the compression.
ProgressCallback = Callable[[CompressionStep, int, int], None]


@dataclass(frozen=True)
class CompressionSettings:
    """The lossless cleanup and/or an image compression level."""

    lossless: bool = True
    image_level: ImageLevel = ImageLevel.MEDIUM

    @property
    def does_anything(self) -> bool:
        return self.lossless or self.image_level is not ImageLevel.NONE


@dataclass(frozen=True)
class CompressionResult:
    """The compressed PDF and the size of the original one."""

    data: bytes
    original_size: int

    @property
    def compressed_size(self) -> int:
        return len(self.data)

    @property
    def is_smaller(self) -> bool:
        return self.compressed_size < self.original_size

    @property
    def saved_fraction(self) -> float:
        """How much smaller the PDF got, e.g. ``0.74`` for 74% (negative if larger)."""
        if self.original_size <= 0:
            return 0.0
        return 1 - self.compressed_size / self.original_size


class CompressionError(Exception):
    """The PDF couldn't be read or written."""


class CompressionCancelled(Exception):
    """Raised by a progress callback to stop the compression."""


def compress_pdf(
    data: bytes,
    settings: CompressionSettings,
    progress: ProgressCallback | None = None,
) -> CompressionResult:
    """Compress the PDF ``data`` as ``settings`` say; the input isn't changed.

    Raises :class:`CompressionError` if the PDF can't be processed, and
    whatever ``progress`` raises.
    """

    def report(step: CompressionStep, done: int = 0, total: int = 0) -> None:
        if progress is not None:
            progress(step, done, total)

    report(CompressionStep.READING)
    try:
        pdf = pikepdf.open(BytesIO(data))
    except _PROCESSING_ERRORS as error:
        raise CompressionError(str(error) or type(error).__name__) from error
    with pdf:
        try:
            if settings.lossless:
                _remove_thumbnails(pdf)
                pdf.remove_unreferenced_resources()
                _merge_duplicate_xobjects(pdf)
            if settings.image_level is not ImageLevel.NONE:
                _compress_images(pdf, settings.image_level, report)
            report(CompressionStep.WRITING)
            output = BytesIO()
            pdf.save(
                output,
                compress_streams=True,
                recompress_flate=settings.lossless,
                object_stream_mode=(
                    ObjectStreamMode.generate
                    if settings.lossless
                    else ObjectStreamMode.preserve
                ),
                # Keep an encrypted PDF encrypted the same way.
                encryption=pdf.is_encrypted,
                progress=lambda percent: report(CompressionStep.WRITING, percent, 100),
            )
        except _PROCESSING_ERRORS as error:
            raise CompressionError(str(error) or type(error).__name__) from error
    return CompressionResult(output.getvalue(), len(data))


# -- Lossless cleanup ----------------------------------------------------------


def _remove_thumbnails(pdf: pikepdf.Pdf) -> None:
    for page in pdf.pages:
        if Name.Thumb in page.obj:
            del page.obj[Name.Thumb]


def _merge_duplicate_xobjects(pdf: pikepdf.Pdf) -> None:
    """Point all uses of identical images/forms to one of them.

    The copies are no longer referenced then, and aren't written.
    """
    first_of: dict[tuple[bytes, bytes], pikepdf.Object] = {}
    for xobjects in _xobject_dicts(pdf):
        for name in list(xobjects.keys()):
            xobject = xobjects[name]
            if not isinstance(xobject, pikepdf.Stream):
                continue
            key = (
                xobject.stream_dict.unparse(),
                hashlib.sha256(xobject.read_raw_bytes()).digest(),
            )
            first = first_of.setdefault(key, xobject)
            if first.objgen != xobject.objgen:
                xobjects[name] = first


def _xobject_dicts(pdf: pikepdf.Pdf) -> Iterator[pikepdf.Dictionary]:
    """The /XObject resource dictionaries of all pages and the forms they use."""
    seen: set[_ObjectId] = set()
    pending = [_page_resources(page.obj) for page in pdf.pages]
    while pending:
        resources = pending.pop()
        if not isinstance(resources, pikepdf.Dictionary):
            continue
        if resources.is_indirect:
            if resources.objgen in seen:
                continue
            seen.add(resources.objgen)
        xobjects = resources.get(Name.XObject)
        if not isinstance(xobjects, pikepdf.Dictionary):
            continue
        yield xobjects
        for xobject in xobjects.values():
            if (
                isinstance(xobject, pikepdf.Stream)
                and xobject.get(Name.Subtype) == Name.Form
            ):
                pending.append(xobject.get(Name.Resources))


def _page_resources(page: pikepdf.Dictionary) -> pikepdf.Object | None:
    """The page's resources, which it can inherit from its page tree nodes."""
    node: pikepdf.Object | None = page
    for _depth in range(64):
        if not isinstance(node, pikepdf.Dictionary):
            return None
        if Name.Resources in node:
            return node[Name.Resources]
        node = node.get(Name.Parent)
    return None


# -- Images --------------------------------------------------------------------


def _compress_images(
    pdf: pikepdf.Pdf,
    level: ImageLevel,
    report: Callable[[CompressionStep, int, int], None],
) -> None:
    images, shown_sizes = _placed_images(pdf)
    total = len(images)
    for done, (object_id, image) in enumerate(images.items()):
        report(CompressionStep.IMAGES, done, total)
        _recompress_image(image, shown_sizes[object_id], level)
    report(CompressionStep.IMAGES, total, total)


def _placed_images(
    pdf: pikepdf.Pdf,
) -> tuple[dict[_ObjectId, pikepdf.Stream], dict[_ObjectId, tuple[float, float]]]:
    """The images drawn on the pages, with their largest shown size (points)."""
    images: dict[_ObjectId, pikepdf.Stream] = {}
    sizes: dict[_ObjectId, tuple[float, float]] = {}
    for page in pdf.pages:
        _collect_placements(
            page.obj, _page_resources(page.obj), _IDENTITY, images, sizes, ()
        )
    return images, sizes


def _collect_placements(
    content: pikepdf.Object,
    resources: pikepdf.Object | None,
    matrix: _Matrix,
    images: dict[_ObjectId, pikepdf.Stream],
    sizes: dict[_ObjectId, tuple[float, float]],
    forms: tuple[_ObjectId, ...],
) -> None:
    """Follow the drawing operators of a page or form, noting where images go."""
    xobjects = (
        resources.get(Name.XObject)
        if isinstance(resources, pikepdf.Dictionary)
        else None
    )
    try:
        instructions = pikepdf.parse_content_stream(content)
    except pikepdf.PdfError:
        return
    stack: list[_Matrix] = []
    for instruction in instructions:
        operator = str(instruction.operator)
        operands = instruction.operands
        if operator == "q":
            stack.append(matrix)
        elif operator == "Q":
            if stack:
                matrix = stack.pop()
        elif operator == "cm" and len(operands) == 6:
            matrix = _multiply(_as_matrix(operands), matrix)
        elif operator == "Do" and isinstance(xobjects, pikepdf.Dictionary):
            xobject = xobjects.get(operands[0]) if operands else None
            if not isinstance(xobject, pikepdf.Stream):
                continue
            subtype = xobject.get(Name.Subtype)
            if subtype == Name.Image:
                _note_placement(xobject, matrix, images, sizes)
            elif subtype == Name.Form and xobject.objgen not in forms:
                form_matrix = xobject.get(Name.Matrix)
                if isinstance(form_matrix, pikepdf.Array) and len(form_matrix) == 6:
                    inner = _multiply(_as_matrix(form_matrix), matrix)
                else:
                    inner = matrix
                _collect_placements(
                    xobject,
                    xobject.get(Name.Resources, resources),
                    inner,
                    images,
                    sizes,
                    (*forms, xobject.objgen),
                )


def _note_placement(
    image: pikepdf.Stream,
    matrix: _Matrix,
    images: dict[_ObjectId, pikepdf.Stream],
    sizes: dict[_ObjectId, tuple[float, float]],
) -> None:
    # An image fills the unit square, so the matrix scales it to its size.
    a, b, c, d, _e, _f = matrix
    width, height = math.hypot(a, b), math.hypot(c, d)
    images[image.objgen] = image
    previous = sizes.get(image.objgen)
    if previous is None or width * height > previous[0] * previous[1]:
        sizes[image.objgen] = (width, height)


def _as_matrix(values: pikepdf.Array | list[pikepdf.Object]) -> _Matrix:
    a, b, c, d, e, f = (float(value) for value in values)
    return (a, b, c, d, e, f)


def _multiply(first: _Matrix, second: _Matrix) -> _Matrix:
    """``first`` × ``second`` (PDF matrices: ``first`` is applied first)."""
    a1, b1, c1, d1, e1, f1 = first
    a2, b2, c2, d2, e2, f2 = second
    return (
        a1 * a2 + b1 * c2,
        a1 * b2 + b1 * d2,
        c1 * a2 + d1 * c2,
        c1 * b2 + d1 * d2,
        e1 * a2 + f1 * c2 + e2,
        e1 * b2 + f1 * d2 + f2,
    )


def _recompress_image(
    image: pikepdf.Stream, shown_size: tuple[float, float], level: ImageLevel
) -> bool:
    """Downsample and/or re-encode ``image`` as JPEG; ``False`` if it was kept."""
    if not _can_recompress(image):
        return False
    original = image.read_raw_bytes()
    if len(original) < _MIN_IMAGE_BYTES:
        return False
    try:
        picture = PdfImage(image).as_pil_image(apply_mask=False)
    except Exception:  # noqa: BLE001 - undecodable images are just kept
        return False
    color_space = _jpeg_color_space(image.get(Name.ColorSpace), picture.mode)
    if color_space is None:
        return False
    if picture.mode == "P":
        picture = picture.convert("RGB")

    width, height = picture.size
    shown_width, shown_height = (side / 72 for side in shown_size)
    scale = 1.0
    if shown_width > 0 and shown_height > 0:
        scale = min(
            1.0,
            level.max_dpi * shown_width / width,
            level.max_dpi * shown_height / height,
        )
    downsampled = scale < _MAX_SCALE
    if downsampled:
        picture = picture.resize(
            (max(1, round(width * scale)), max(1, round(height * scale))),
            Image.Resampling.LANCZOS,
        )

    buffer = BytesIO()
    picture.save(buffer, "JPEG", quality=level.jpeg_quality, optimize=True)
    encoded = buffer.getvalue()
    limit = len(original) if downsampled else len(original) * _MIN_GAIN
    if len(encoded) >= limit:
        return False

    image.write(encoded, filter=Name.DCTDecode)
    image.Width, image.Height = picture.size
    image.BitsPerComponent = 8
    image.ColorSpace = color_space
    # The pixels were decoded with these, and JPEG has no decode parameters.
    for key in (Name.Decode, Name.DecodeParms):
        if key in image:
            del image[key]
    return True


def _can_recompress(image: pikepdf.Stream) -> bool:
    if image.get(Name.ImageMask, False):
        return False
    if image.get(Name.BitsPerComponent) != 8:
        return False
    # A colour key mask selects exact colours, which JPEG doesn't keep.
    if isinstance(image.get(Name.Mask), pikepdf.Array):
        return False
    filters = image.get(Name.Filter)
    names = list(filters) if isinstance(filters, pikepdf.Array) else [filters]
    return Name.JPXDecode not in names


def _jpeg_color_space(
    color_space: pikepdf.Object | None, mode: str
) -> pikepdf.Object | None:
    """The colour space for the JPEG version of an image (``None``: keep the image)."""
    if mode == "P":
        return Name.DeviceRGB
    components = {"L": 1, "RGB": 3}.get(mode)
    if components is None:
        return None
    device = Name.DeviceGray if components == 1 else Name.DeviceRGB
    if color_space == device:
        return color_space
    # An ICC profile with the same number of components still applies.
    if (
        isinstance(color_space, pikepdf.Array)
        and len(color_space) == 2
        and color_space[0] == Name.ICCBased
        and color_space[1].get(Name.N) == components
    ):
        return color_space
    return None
