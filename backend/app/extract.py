import csv
import io
import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from statistics import median
from time import monotonic

import pymupdf
from PIL import Image, ImageOps

from .rules import FIELDS, clean, identify_label

MAX_BYTES = 5 * 1024 * 1024
MAX_PIXELS = 16_000_000
IMAGE_FORMATS = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG"}
EXTENSIONS = {".pdf", *IMAGE_FORMATS}


class DocumentError(Exception):
    pass


@dataclass
class Token:
    x: float
    y: float
    width: float
    height: float
    text: str


@dataclass
class Extraction:
    method: str
    layout: str | None
    raw_text: str
    values: dict[str, str]


def languages():
    result = subprocess.run(["tesseract", "--list-langs"], capture_output=True,
                            text=True, timeout=5, check=True)
    return set(result.stdout.splitlines()[1:])


def validate_dimensions(width, height):
    if width < 1 or height < 1 or width * height > MAX_PIXELS or max(width, height) > 8000:
        raise DocumentError("pixel_limit")


def pdf_preview(source, preview):
    if not source.read_bytes().startswith(b"%PDF-"):
        raise DocumentError("unreadable")
    with pymupdf.open(source, filetype="pdf") as pdf:
        if pdf.is_encrypted:
            raise DocumentError("unreadable")
        if len(pdf) != 1:
            raise DocumentError("one_page")
        page = pdf[0]
        scale = 200 / 72
        width, height = round(page.rect.width * scale), round(page.rect.height * scale)
        validate_dimensions(width, height)
        images = page.get_images(full=True)
        for image in images:
            validate_dimensions(image[2], image[3])
        pixmap = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), colorspace=pymupdf.csRGB)
        pixmap.save(preview)
        data = page.get_text("rawdict", flags=pymupdf.TEXTFLAGS_RAWDICT & ~pymupdf.TEXT_PRESERVE_IMAGES)
        tokens = []
        for block in data["blocks"]:
            for line in block.get("lines", []):
                for span in line["spans"]:
                    left, top, right, bottom = span["bbox"]
                    chars = span["chars"]
                    value = "".join(char["c"] for char in chars)
                    if re.fullmatch(r"[٠-٩۰-۹٫٬\s]+", value):
                        # Some embedded RTL fonts return numeric glyphs in descending x order.
                        value = "".join(char["c"] for char in sorted(chars, key=lambda char: char["origin"][0]))
                    if value.strip():
                        tokens.append(Token(left, top, right-left, bottom-top, value))
        return tokens, page.rect.width, page.get_text(), bool(images)


def image_preview(source, preview, extension):
    with Image.open(source) as image:
        if image.format != IMAGE_FORMATS[extension]:
            raise DocumentError("unreadable")
        validate_dimensions(*image.size)
        if getattr(image, "n_frames", 1) != 1:
            raise DocumentError("one_page")
        oriented = ImageOps.exif_transpose(image).convert("RGBA")
        background = Image.new("RGB", oriented.size, "white")
        background.paste(oriented, mask=oriented.getchannel("A"))
        background.save(preview)


def ocr(preview):
    env = dict(os.environ, OMP_THREAD_LIMIT="1")
    try:
        result = subprocess.run(
            ["tesseract", str(preview), "stdout", "-l", "ara+eng", "--psm", "6", "tsv"],
            capture_output=True, timeout=35, check=True, env=env,
        )
    except subprocess.TimeoutExpired as exc:
        raise DocumentError("ocr_timeout") from exc
    except (OSError, subprocess.CalledProcessError) as exc:
        raise DocumentError("ocr_failed") from exc
    words = csv.DictReader(io.StringIO(result.stdout.decode("utf-8")), delimiter="\t", quoting=csv.QUOTE_NONE)
    return [
        Token(int(row["left"]), int(row["top"]), int(row["width"]), int(row["height"]), row["text"])
        for row in words if row["text"] and row["text"].strip()
    ]


def ocr_line(image, box, language, timeout=5):
    buffer = io.BytesIO()
    crop = ImageOps.autocontrast(image.crop(box).convert("L"))
    crop.save(buffer, format="PNG")
    try:
        result = subprocess.run(
            ["tesseract", "stdin", "stdout", "-l", language, "--psm", "7"],
            input=buffer.getvalue(), capture_output=True, timeout=timeout, check=True,
            env=dict(os.environ, OMP_THREAD_LIMIT="1"),
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return result.stdout.decode("utf-8").strip()


def refine_arabic_labels(preview, tokens, width, values):
    if all(field in values for field in FIELDS):
        return
    recovered = {}
    deadline = monotonic() + 5
    with Image.open(preview) as image:
        for row in rows_for(tokens):
            remaining = deadline - monotonic()
            if remaining <= 0:
                break
            left = [token for token in row if token.x + token.width / 2 < width * 0.50]
            right = [token for token in row if token.x + token.width / 2 >= width * 0.50]
            if not left or not right or identify_label(line_text(right), "ar"):
                continue
            y0 = max(0, round(min(token.y - token.height * 0.55 for token in row)))
            y1 = min(image.height, round(max(token.y + token.height * 1.55 for token in row)))
            reading = ocr_line(image, (width // 2, y0, width, y1), "ara", timeout=remaining)
            field = identify_label(reading, "ar")
            if field and field not in values:
                value = line_text(left)
                recovered[field] = value if recovered.get(field, value) == value else ""
    values.update(recovered)


def refine_date(preview, tokens, width, values):
    if "invoice_date" not in values:
        return
    for row in rows_for(tokens):
        labels = [token for token in row if token.x + token.width / 2 >= width * 0.50]
        if identify_label(line_text(labels), "ar") != "invoice_date":
            continue
        candidates = [token for token in row if token.x + token.width / 2 < width * 0.50]
        if not candidates or not re.search(r"[0-9]-[0-9]$", clean(values["invoice_date"])):
            return
        y0 = max(0, round(min(token.y - token.height for token in candidates)))
        y1 = round(max(token.y + token.height * 2 for token in candidates))
        with Image.open(preview) as image:
            candidate = ocr_line(image, (0, y0, width // 2, min(y1, image.height)), "eng")
        if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", candidate):
            values["invoice_date"] = candidate
        return


def rows_for(tokens):
    if not tokens:
        return []
    tolerance = max(3, median(token.height for token in tokens) * 0.65)
    rows = []
    anchor = None
    for token in sorted(tokens, key=lambda token: token.y + token.height / 2):
        center = token.y + token.height / 2
        if anchor is None or center - anchor > tolerance:
            rows.append([])
            anchor = center
        rows[-1].append(token)
    return rows


def line_text(tokens):
    rtl = any("\u0600" <= char <= "\u06ff" and char.isalpha()
              for token in tokens for char in token.text)
    return " ".join(token.text.strip() for token in sorted(tokens, key=lambda token: token.x, reverse=rtl))


def parse_rows(tokens, width):
    candidates = {"en": {}, "ar": {}}
    raw_lines = []
    for row in rows_for(tokens):
        left = [token for token in row if token.x + token.width / 2 < width * 0.50]
        right = [token for token in row if token.x + token.width / 2 >= width * 0.50]
        left_text, right_text = line_text(left), line_text(right)
        raw_lines.append("    ".join(filter(None, (left_text, right_text))))
        for layout, label, value in (("en", left_text, right_text), ("ar", right_text, left_text)):
            field = identify_label(label, layout)
            if field:
                previous = candidates[layout].get(field)
                candidates[layout][field] = value if previous in (None, value) else ""
    layout = max(candidates, key=lambda lang: len(candidates[lang]))
    if len(candidates[layout]) < 4:
        return None, {}, "\n".join(raw_lines)
    return layout, candidates[layout], "\n".join(raw_lines)


def extract(source: Path, preview: Path, extension: str):
    try:
        embedded = None
        if extension == ".pdf":
            tokens, width, raw, has_images = pdf_preview(source, preview)
            usable = sum(char.isalnum() for char in raw) >= 24 and raw.count("\ufffd") < 4
            if usable:
                layout, values, _ = parse_rows(tokens, width)
                embedded = Extraction("text", layout, raw, values)
                if not has_images or all(values.get(field) for field in FIELDS):
                    return embedded
        else:
            image_preview(source, preview, extension)

        with Image.open(preview) as image:
            width = image.width
        try:
            tokens = ocr(preview)
        except DocumentError:
            if embedded is not None:
                return embedded
            raise
        layout, values, raw = parse_rows(tokens, width)
        if embedded is not None and sum(map(bool, embedded.values.values())) >= sum(map(bool, values.values())):
            return embedded
        if layout == "ar":
            refine_arabic_labels(preview, tokens, width, values)
            refine_date(preview, tokens, width, values)
        return Extraction("ocr", layout, raw, values)
    except Image.DecompressionBombError as exc:
        raise DocumentError("pixel_limit") from exc
    except (OSError, ValueError, RuntimeError) as exc:
        raise DocumentError("unreadable") from exc
