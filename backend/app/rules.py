import re
import unicodedata
from datetime import date
from decimal import Decimal
from difflib import SequenceMatcher

FIELDS = ("supplier", "invoice_number", "invoice_date", "currency", "subtotal", "tax", "total")
AMOUNTS = ("subtotal", "tax", "total")
LABELS = {
    "en": dict(zip(FIELDS, ("Supplier", "Invoice number", "Invoice date", "Currency",
                             "Subtotal", "VAT", "Total"), strict=True)),
    "ar": dict(zip(FIELDS, ("المورد", "رقم الفاتورة", "تاريخ الفاتورة", "العملة",
                             "المجموع الفرعي", "الضريبة", "الإجمالي"), strict=True)),
}
DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫٬", "01234567890123456789.,")
INVALID_SHEET_TEXT = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")
CURRENCIES = {
    "SAR": "SAR", "AED": "AED", "ر.س": "SAR", "د.إ": "AED",
    "ريال سعودي": "SAR", "درهم إماراتي": "AED",
}


def clean(value):
    value = unicodedata.normalize("NFKC", value).translate(DIGITS)
    return " ".join("".join(c for c in value if unicodedata.category(c) != "Cf").split())


def label_key(value):
    return "".join(c for c in clean(value).casefold() if c.isalpha()).translate(
        str.maketrans("أإآى", "اااي")
    )


def identify_label(value, layout):
    key = label_key(value)
    scores = sorted(
        ((SequenceMatcher(None, key, label_key(label)).ratio(), field)
         for field, label in LABELS[layout].items()), reverse=True
    )
    if scores[0][0] == 1 or (scores[0][0] >= 0.85 and scores[0][0] - scores[1][0] >= 0.12):
        return scores[0][1]
    return None


def issue(code, field=None):
    return {"code": code, "field": field}


def parse_date(value):
    parts = re.fullmatch(r"(\d{1,4})[-/.](\d{1,2})[-/.](\d{1,4})", value, re.ASCII)
    if not parts:
        return None, "invalid_date"
    a, b, c = parts.groups()
    if len(a) == 4 and len(c) <= 2:
        year, month, day = int(a), int(b), int(c)
    elif len(c) == 4 and len(a) <= 2:
        year, month, day = int(c), int(b), int(a)
        if day <= 12 and month <= 12 and day != month:
            return None, "ambiguous_date"
        if month > 12:
            month, day = day, month
    else:
        return None, "ambiguous_date"
    try:
        return date(year, month, day).isoformat(), None
    except ValueError:
        return None, "invalid_date"


def validate(inputs):
    fields = dict.fromkeys(FIELDS)
    errors = []
    for field in FIELDS:
        value = clean(inputs.get(field) or "")
        if not value:
            errors.append(issue("required", field))
        elif INVALID_SHEET_TEXT.search(value):
            errors.append(issue("invalid_text", field))
        elif field == "invoice_date":
            fields[field], error = parse_date(value)
            if error:
                errors.append(issue(error, field))
        elif field == "currency":
            fields[field] = CURRENCIES.get(value.upper().strip("."))
            if not fields[field]:
                errors.append(issue("invalid_currency", field))
        elif field in AMOUNTS:
            if re.fullmatch(r"(?:[0-9]{1,12}|[0-9]{1,3}(?:,[0-9]{3}){1,3})(?:\.[0-9]{1,2})?", value):
                fields[field] = format(Decimal(value.replace(",", "")), ".2f")
            else:
                errors.append(issue("invalid_amount", field))
        elif len(value) > (160 if field == "supplier" else 80):
            errors.append(issue("too_long", field))
        else:
            fields[field] = value
    if all(fields[field] is not None for field in AMOUNTS):
        subtotal, tax, total = (Decimal(fields[field]) for field in AMOUNTS)
        if abs(subtotal + tax - total) > Decimal("0.01"):
            errors.append(issue("total_mismatch", "total"))
    return fields, errors


def duplicate_key(fields):
    supplier, number = fields.get("supplier"), fields.get("invoice_number")
    if supplier and number:
        return clean(supplier).casefold(), clean(number).casefold()
    return None
