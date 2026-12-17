"""Build the independent synthetic demo and its answer key with the container fonts."""
import argparse
import html
import io
import json
from decimal import Decimal
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import pymupdf
from PIL import Image, ImageDraw, ImageFont

LATIN = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
ARABIC = "/usr/share/fonts/truetype/noto/NotoSansArabic-Regular.ttf"
ARABIC_DIR = str(Path(ARABIC).parent)
NAVY = "#20213d"
INDIGO = "#4636a8"
SUBTLE = "#5d6279"
LINE = "#e3e3ed"
PAPER = "#ffffff"
DIGITS = str.maketrans("0123456789.,", "٠١٢٣٤٥٦٧٨٩٫٬")

EN_SUPPLIERS = ["Atlas Office Supplies", "Northstar Stationery", "Cedar Paper Trading",
                "Harbor Equipment", "Juniper Office Goods", "Dune Printing"]
AR_SUPPLIERS = ["شركة النور", "شركة السلام", "مؤسسة الهدى", "شركة الندى", "شركة الأمل"]
EN_LABELS = ["Supplier", "Invoice number", "Invoice date", "Currency", "Subtotal", "VAT", "Total"]
AR_LABELS = ["المورد", "رقم الفاتورة", "تاريخ الفاتورة", "العملة", "المجموع الفرعي", "الضريبة", "الإجمالي"]
KEYS = ["supplier", "invoice_number", "invoice_date", "currency", "subtotal", "tax", "total"]


def sample(index, *, varied=False):
    arabic = index % 3 == 0 or index in (22, 24, 27)
    supplier = (AR_SUPPLIERS[(index - 1) % len(AR_SUPPLIERS)] if arabic
                else EN_SUPPLIERS[(index - 1) % len(EN_SUPPLIERS)])
    number = "0007" if index == 7 else f"INV-{index:04}"
    if index == 6:
        number = "0007"  # Same text identifier, different supplier.
    currency = "SAR" if index % 2 else "AED"
    subtotal = Decimal(100 + index * (13 if varied else 17)) + Decimal("0.25")
    tax = (subtotal * (Decimal("0.15") if currency == "SAR" else Decimal("0.05"))).quantize(Decimal("0.01"))
    total = subtotal + tax
    if index in (26, 27):
        total += Decimal("0.02") if index == 26 else Decimal("-0.04")
    if index == 22:
        supplier = "شركة النور"
    return arabic, dict(zip(KEYS, (
        supplier, number, f"2025-11-{index:02}", currency,
        format(subtotal, ".2f"), format(tax, ".2f"), format(total, ".2f"),
    ), strict=True))


def printable(fields, arabic, *, native_digits):
    values = list(fields.values())
    if arabic:
        values[3] = "ريال سعودي" if fields["currency"] == "SAR" else "درهم إماراتي"
        if native_digits:
            for index in (4, 5, 6):
                values[index] = values[index].translate(DIGITS)
    return values


def rgb(color):
    return tuple(int(color[index:index+2], 16) / 255 for index in (1, 3, 5))


def make_pdf(fields, arabic, varied=False):
    pdf = pymupdf.open()
    page = pdf.new_page(width=620, height=800)
    archive = pymupdf.Archive(ARABIC_DIR)
    css = """@font-face {font-family: FixtureArabic; src: url(NotoSansArabic-Regular.ttf);}
    body { font-family: FixtureArabic; margin:0; }"""

    def put(value, x, y, width, size=16, color=NAVY, align="left"):
        if any("\u0600" <= char <= "\u06ff" for char in value):
            tag = f'<div dir="rtl" style="text-align:{align};font-size:{size}pt;color:{color}">{html.escape(value)}</div>'
            page.insert_htmlbox((x, y-20, x+width, y+30), tag, css=css, archive=archive)
        else:
            offset = pymupdf.get_text_length(value, fontname="helv", fontsize=size)
            page.insert_text((x+width-offset if align == "right" else x, y), value,
                             fontsize=size, color=rgb(color))

    page.draw_rect((42, 48, 49, 103), color=None, fill=rgb(INDIGO))
    put("فاتورة ضريبية" if arabic else "Tax invoice", 62, 82, 498, 29, NAVY, "right" if arabic else "left")
    put("مستند تجريبي" if arabic else "Synthetic invoice", 62, 110, 498, 11, SUBTLE, "right" if arabic else "left")
    labels = (AR_LABELS if arabic else EN_LABELS).copy()
    if varied:
        labels[1] += ":"
        labels[5] = labels[5].lower() + ":"
    values = printable(fields, arabic, native_digits=arabic)
    for index, (label, value) in enumerate(zip(labels, values, strict=True)):
        y = 187 + index * 52
        page.draw_line((58, y+22), (562, y+22), color=rgb(LINE))
        color = INDIGO if index == 6 else NAVY
        if arabic:
            put(label, 330, y, 229, color=color, align="right")
            put(value, 64, y, 230, color=color)
        else:
            put(label, 64, y, 235, color=color)
            put(value, 331, y, 220, color=color)
    put("For demonstration only", 64, 741, 400, 10, SUBTLE)
    result = pdf.tobytes(no_new_id=True, deflate=True)
    pdf.close()
    return result


def make_scan(fields, arabic, extension, varied=False, native_digits=False):
    image = Image.new("RGB", (1240, 1590), PAPER)
    draw = ImageDraw.Draw(image)

    def put(value, x, y, size=34, color=NAVY, *, right=False):
        rtl = any("\u0600" <= char <= "\u06ff" for char in value)
        font = ImageFont.truetype(ARABIC if rtl else LATIN, size)
        draw.text((x, y), value, font=font, fill=color, anchor="rm" if right else "lm",
                  direction="rtl" if rtl else "ltr", language="ar" if rtl else "en")

    draw.rounded_rectangle((101, 110, 115, 214), radius=5, fill=INDIGO)
    put("فاتورة ضريبية" if arabic else "Tax invoice", 1100 if arabic else 141, 147, 63, right=arabic)
    put("مستند تجريبي" if arabic else "Synthetic invoice", 1100 if arabic else 143,
        226, 28, SUBTLE, right=arabic)

    labels = (AR_LABELS if arabic else EN_LABELS).copy()
    if varied:
        labels[1] += ":"
        labels[5] = labels[5].lower() + ":"
    values = printable(fields, arabic, native_digits=native_digits)
    for index, (label, value) in enumerate(zip(labels, values, strict=True)):
        y = 353 + index * 108
        draw.line((120, y+54, 1120, y+54), fill=LINE, width=2)
        color = INDIGO if index == 6 else NAVY
        if arabic:
            put(label, 1100, y, color=color, right=True)
            put(value, 151, y, color=color)
        else:
            put(label, 150, y, color=color)
            put(value, 681, y, color=color)
    put("For demonstration only", 150, 1430, 24, SUBTLE)
    output = io.BytesIO()
    if extension == "pdf":
        image.save(output, "PNG")
        with pymupdf.open() as pdf:
            page = pdf.new_page(width=620, height=795)
            page.insert_image(page.rect, stream=output.getvalue())
            return pdf.tobytes(no_new_id=True, deflate=True)
    image.save(output, "JPEG" if extension == "jpg" else "PNG", quality=89)
    return output.getvalue()


def build(path, *, varied=False):
    path.mkdir(parents=True, exist_ok=True)
    files = []
    answers = {}
    for index in range(1, 28):
        arabic, fields = sample(index, varied=varied)
        scanned = 21 <= index <= 25
        extension = {21: "png", 22: "png", 23: "pdf", 24: "jpg", 25: "jpg"}.get(index, "pdf")
        filename = f"{index:02}-{'ar' if arabic else 'en'}-{'scan' if scanned else 'text'}.{extension}"
        if scanned:
            payload = make_scan(fields, arabic, extension, varied, native_digits=index == 22)
        else:
            payload = make_pdf(fields, arabic, varied)
        files.append((filename, payload))
        answers[filename] = {"fields": fields, "method": "ocr" if scanned else "text",
                             "initial_status": "Review" if scanned or index >= 26 else "Approved"}
    files.extend([("28-copy.pdf", files[1][1]), ("29-copy.pdf", files[6][1]),
                  ("30-damaged.pdf", b"%PDF-1.6\nsynthetic damaged file\n")])
    answers.update({"28-copy.pdf": {"initial_status": "Duplicate"},
                    "29-copy.pdf": {"initial_status": "Duplicate"},
                    "30-damaged.pdf": {"initial_status": "Failed"}})
    with ZipFile(path / "demo.zip", "w") as archive:
        for name, payload in files:
            archive.writestr(ZipInfo(name), payload, compress_type=ZIP_DEFLATED)
    (path / "answer-key.json").write_text(json.dumps(answers, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    correction = dict(zip(KEYS, (
        "Maple Office Services", "QA-0001", "2025-11-28", "SAR", "100.00", "15.00", "115.02",
    ), strict=True))
    (path / "correction.pdf").write_bytes(make_pdf(correction, False))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("output", type=Path)
    cli.add_argument("--varied", action="store_true")
    args = cli.parse_args()
    build(args.output, varied=args.varied)
