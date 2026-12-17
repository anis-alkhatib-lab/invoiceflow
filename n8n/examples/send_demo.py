"""Send the bundled synthetic InvoiceFlow demo via SMTP."""
import argparse
import os
import smtplib
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from pathlib import Path
from zipfile import ZipFile

FIXTURES = Path(os.environ.get("INVOICEFLOW_DEMO") or Path(__file__).resolve().parents[2] / "fixtures/demo.zip")
SAMPLES = (
    ("English and Arabic tax invoices", ("07-en-text.pdf", "06-ar-text.pdf")),
    ("Arabic scan for review", ("21-ar-scan.png", "25-en-scan.jpg")),
    ("Calculation exception and invalid attachment", ("26-en-text.pdf", "notes.txt", "30-damaged.pdf")),
    ("Second delivery of an invoice", ("29-copy.pdf",)),
    ("Supplier email without an attachment", ()),
)
MIME = {".pdf": ("application", "pdf"), ".png": ("image", "png"), ".jpg": ("image", "jpeg"),
        ".txt": ("text", "plain")}


def message(subject, to, attachments, message_id=None):
    mail = EmailMessage()
    mail["Subject"] = f"InvoiceFlow demo · {subject}"
    mail["From"] = "Synthetic Supplier <supplier@example.test>"
    mail["To"] = to
    mail["Date"] = formatdate(usegmt=True)
    mail["Message-ID"] = message_id or make_msgid(domain="example.test")
    mail.set_content("Synthetic InvoiceFlow demonstration. All invoice details are fictional.")
    for name, payload in attachments:
        major, minor = MIME.get(Path(name).suffix.lower(), ("application", "octet-stream"))
        mail.add_attachment(payload, maintype=major, subtype=minor, filename=name)
    return mail


def send_demo(host, port, to, replay=False):
    with ZipFile(FIXTURES) as archive, smtplib.SMTP(host, port, timeout=15) as smtp:
        for index, (subject, names) in enumerate(SAMPLES):
            attachments = [(name, archive.read(name) if name != "notes.txt" else b"Synthetic text attachment.")
                           for name in names]
            mail = message(subject, to, attachments)
            smtp.send_message(mail)
            if replay and index == 0:
                smtp.send_message(mail)
    return len(SAMPLES) + int(replay)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=int(os.environ.get("MAILPIT_SMTP_PORT", "1026")))
    parser.add_argument("--to", default=os.environ.get("INVOICEFLOW_INBOX", "invoices@example.test"))
    parser.add_argument("--replay", action="store_true", help="Send the first message twice with the same Message-ID")
    args = parser.parse_args()
    print(f"Sent {send_demo(args.host, args.port, args.to, args.replay)} synthetic emails via SMTP")


if __name__ == "__main__":
    main()
