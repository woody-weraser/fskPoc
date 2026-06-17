"""파서 검증 — samples/*.eml 를 parse_email_bytes 로 파싱해 기대값 확인."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from be.ingestion.email_parser import parse_email_bytes

SAMPLES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "samples")


def load(name):
    with open(os.path.join(SAMPLES, name), "rb") as f:
        return parse_email_bytes(f.read(), source="eml")


def check(cond, msg):
    print(("  OK  " if cond else " FAIL ") + msg)
    return cond


def main():
    ok = True

    p = load("01_bl_pdf.eml")
    ok &= check("B/L" in p.subject or "SEAU" in p.subject, f"01 subject: {p.subject}")
    ok &= check(len(p.attachments) == 1 and p.attachments[0].file_type == "pdf",
                f"01 attachment pdf: {[(a.filename, a.file_type) for a in p.attachments]}")

    p = load("02_forwarded_ci.eml")
    ok &= check("jane@acme.com" in p.from_addr, f"02 forward unwrap → orig sender: {p.from_addr}")
    ok &= check("Forwarded message" not in p.body_text, "02 body has forward marker stripped")
    ok &= check(len(p.attachments) == 1 and p.attachments[0].file_type == "pdf",
                f"02 attachment pdf: {[(a.filename, a.file_type) for a in p.attachments]}")

    p = load("03_nested.eml")
    ok &= check(len(p.attachments) == 1 and p.attachments[0].filename == "certificate_of_origin.pdf",
                f"03 nested attachment flattened: {[(a.filename, a.file_type) for a in p.attachments]}")
    ok &= check("customs.example" in p.from_addr, f"03 nested orig sender: {p.from_addr}")

    p = load("04_tariff_body.eml")
    ok &= check(len(p.attachments) == 0, "04 body-only (no attachments)")
    ok &= check("HS code 7306.30" in p.body_text, "04 body text present")

    p = load("05_order_xlsx.eml")
    ok &= check(len(p.attachments) == 1 and p.attachments[0].file_type == "xlsx",
                f"05 xlsx: {[(a.filename, a.file_type) for a in p.attachments]}")

    p = load("06_misc_docx.eml")
    ok &= check(len(p.attachments) == 1 and p.attachments[0].file_type == "docx",
                f"06 docx: {[(a.filename, a.file_type) for a in p.attachments]}")

    print("\n=== ALL PASS ===" if ok else "\n=== SOME FAILED ===")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
