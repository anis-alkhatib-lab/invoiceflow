from html import escape

SENDER = "automation@example.test"
STATUS = {
    "en": {"Pending": "Pending", "Review": "Needs review", "Duplicate": "Duplicate",
           "Approved": "Approved", "Failed": "Failed"},
    "ar": {"Pending": "قيد المعالجة", "Review": "تحتاج إلى مراجعة", "Duplicate": "مكررة",
           "Approved": "معتمدة", "Failed": "فشلت"},
}
ISSUES = {
    "en": {"required": "Missing required value", "invalid_date": "Invalid invoice date",
           "ambiguous_date": "Ambiguous date", "invalid_currency": "Unrecognized currency",
           "invalid_amount": "Invalid amount", "total_mismatch": "Subtotal and tax do not match the total",
           "invalid_text": "Invalid characters", "too_long": "Value is too long",
           "ocr": "Confirm the extracted OCR values against the source",
           "layout": "Layout requires manual verification", "duplicate": "Possible duplicate invoice"},
    "ar": {"required": "قيمة مطلوبة مفقودة", "invalid_date": "تاريخ الفاتورة غير صالح",
           "ambiguous_date": "تاريخ غير واضح", "invalid_currency": "العملة غير معروفة",
           "invalid_amount": "مبلغ غير صالح", "total_mismatch": "المجموع الفرعي والضريبة لا يطابقان الإجمالي",
           "invalid_text": "أحرف غير صالحة", "too_long": "القيمة طويلة جداً",
           "ocr": "تحقق من القيم المستخرجة ضوئياً بمقارنتها مع المستند",
           "layout": "تنسيق الفاتورة يتطلب التحقق اليدوي", "duplicate": "فاتورة مكررة محتملة"},
}
FIELDS = {
    "en": ["Supplier", "Invoice number", "Invoice date", "Currency", "Subtotal", "Tax", "Total"],
    "ar": ["المورد", "رقم الفاتورة", "تاريخ الفاتورة", "العملة", "المجموع الفرعي", "الضريبة", "الإجمالي"],
}
FIELD_KEYS = ("supplier", "invoice_number", "invoice_date", "currency", "subtotal", "tax", "total")


def text(value):
    return escape(str(value if value is not None else "—"), quote=True)


def table(headers, rows, empty):
    style = 'style="padding:9px 11px;border-bottom:1px solid #e2e8f0;text-align:start"'
    headings = "".join(f"<th scope='col' {style}>{text(header)}</th>" for header in headers)
    body = "".join("<tr>" + "".join(f"<td {style}><bdi>{text(value)}</bdi></td>" for value in row) + "</tr>"
                   for row in rows)
    if not body:
        body = f'<tr><td colspan="{len(headers)}" {style}>{text(empty)}</td></tr>'
    return (f'<table style="width:100%;border-collapse:collapse;font-size:14px">'
            f'<thead style="background:#eef2ff"><tr>{headings}</tr></thead><tbody>{body}</tbody></table>')


def shell(subject, content, locale, subtitle):
    return (
        f'<!doctype html><html lang="{locale}" dir="{"rtl" if locale == "ar" else "ltr"}">'
        '<head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"></head>'
        '<body style="margin:0;background:#f1f3fa;color:#17213a;font:16px/1.6 Arial,sans-serif">'
        '<main style="max-width:740px;margin:32px auto;background:#fff;border:1px solid #dfe3f0">'
        '<header style="background:#342777;color:#fff;padding:22px 30px">'
        '<div style="font-weight:bold;font-size:20px">InvoiceFlow</div>'
        f'<div style="color:#e0e7ff;font-size:14px">{text(subtitle)}</div></header>'
        f'<section style="padding:24px 30px 34px"><h1 style="margin:0 0 16px;font-size:26px">{text(subject)}</h1>'
        f'{content}</section></main></body></html>'
    )


def review_email(row, kind, public_url, locale):
    ar = locale == "ar"
    label = "عرض الفاتورة" if ar else "Open invoice"
    link = f"{public_url}/{locale}?batch={row.batch_id}&invoice={row.id}"
    status = STATUS[locale][row.status]
    if kind == "technical":
        title = "تعذرت معالجة فاتورة" if ar else "Invoice processing failed"
        explanation = ("لم تكتمل معالجة الملف. تحقق من سلامة المستند وأعد إرساله في رسالة جديدة."
                       if ar else "Extraction could not finish. Check the source file and send a corrected copy in a new email.")
        content = f"<p>{text(explanation)}</p><p><bdi>#{row.id}</bdi> · {text(status)}</p>"
    else:
        title = ("تذكير بمراجعة فاتورة" if ar else "Invoice review reminder") if kind == "reminder" else (
            "فاتورة تحتاج إلى مراجعة" if ar else "Invoice ready for review")
        info = [(FIELDS[locale][FIELD_KEYS.index(key)], row.fields.get(key))
                for key in ("invoice_number", "supplier", "invoice_date", "currency", "total")]
        info.append(("الحالة" if ar else "Status", status))
        reasons = []
        for issue in row.errors:
            field = issue.get("field")
            label_text = ISSUES[locale].get(issue["code"], issue["code"])
            if field in FIELD_KEYS:
                label_text += f" · {FIELDS[locale][FIELD_KEYS.index(field)]}"
            reasons.append(label_text)
        reasons.extend(ISSUES[locale][key] for key, active in (
            ("ocr", row.method == "ocr" and not row.confirmed),
            ("layout", not row.layout),
            ("duplicate", row.status == "Duplicate"),
        ) if active)
        content = (f"<p>{'السجل' if ar else 'Invoice record'} <bdi>#{row.id}</bdi></p>"
                   + table(("البيان", "القيمة") if ar else ("Field", "Value"), info, "")
                   + f"<h2>{'أسباب المراجعة' if ar else 'Review reasons'}</h2><ul>"
                   + "".join(f"<li>{text(reason)}</li>" for reason in reasons) + "</ul>")
    content += (f'<p><a style="display:inline-block;background:#4938a3;color:white;padding:10px 18px;'
                f'border-radius:6px;text-decoration:none" href="{text(link)}">{label}</a></p>')
    return f"{title} · #{row.id}", shell(title, content, locale, "مراجعة الفواتير" if ar else "Review workspace")


def report_email(metrics, locale, regenerated):
    ar = locale == "ar"
    title = "التقرير المالي للفواتير" if ar else "Invoice financial report"
    period = f"{metrics['start']} → {metrics['end_exclusive']}"
    empty = "لا توجد فواتير معتمدة خلال الفترة." if ar else "There were no approvals in this period."
    outstanding = sum(metrics["outstanding"].values())
    received, approved = metrics["received"], metrics["approved_in_period"]
    subtitle = ("التقارير الإدارية" if ar else "Management reporting")
    if regenerated:
        subtitle += " · " + ("إعادة إنشاء يدوية" if ar else "Manual regeneration")
    executive = (f"استُلمت {received} فاتورة خلال الفترة، واعتمدت {approved} فاتورة. "
                 f"يوجد حالياً {outstanding} سجل يحتاج إلى مراجعة."
                 if ar else f"{received} invoices were received and {approved} were approved during the period. "
                 f"{outstanding} records currently need review or duplicate resolution.")
    rate = metrics["approval_rate"]
    duration = metrics["average_processing_ms"]
    indicators = [
        ("المستلمة" if ar else "Received", received),
        ("تم استخراجها" if ar else "Successfully extracted", metrics["processed"]),
        ("المعتمدة خلال الفترة" if ar else "Approved during period", approved),
        ("نسبة الاعتماد للمستلمة" if ar else "Approval rate of received invoices", f"{rate}%" if rate else None),
        ("متوسط مدة المعالجة" if ar else "Average processing duration", f"{duration:,} ms" if duration is not None else None),
    ]
    content = (f'<p><bdi>{text(period)}</bdi> · <bdi>{text(metrics["timezone"])}</bdi> '
               f'· {"تاريخ النهاية غير مشمول" if ar else "end date excluded"}</p><p>{text(executive)}</p>'
               + table(("المؤشر", "القيمة") if ar else ("Indicator", "Value"), indicators, ""))
    sections = [
        ("حالة الفواتير المستلمة" if ar else "Received invoices by current status",
         ("الحالة", "العدد") if ar else ("Status", "Count"),
         [(STATUS[locale][status], count) for status, count in metrics["counts"].items()]),
        ("المراجعات الحالية" if ar else "Current review inventory",
         ("الحالة", "العدد") if ar else ("Status", "Count"),
         [(STATUS[locale][status], count) for status, count in metrics["outstanding"].items()]),
        ("المعتمدة حسب العملة" if ar else "Approved values by currency",
         ("العملة", "العدد", "الإجمالي", "الضريبة") if ar else ("Currency", "Count", "Total", "Tax"),
         [(row["currency"], row["count"], row["total"], row["tax"]) for row in metrics["currencies"]]),
        ("المعتمدة حسب المورد" if ar else "Approved values by supplier",
         ("المورد", "العملة", "العدد", "الإجمالي") if ar else ("Supplier", "Currency", "Count", "Total"),
         [(row["supplier"], row["currency"], row["count"], row["total"]) for row in metrics["suppliers"]]),
    ]
    for heading, headers, rows in sections:
        content += f"<h2>{text(heading)}</h2>" + table(headers, rows, empty)
    content += ("<p>يتضمن ملف Excel المرفق الفواتير المعتمدة والفريدة خلال الفترة.</p>" if ar
                else "<p>The attached Excel workbook contains the unique invoices approved during the period.</p>")
    return f"{title} · {metrics['start']}", shell(title, content, locale, subtitle)
