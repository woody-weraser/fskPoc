"""합성 .eml 픽스처 생성 → samples/. 라이브 메일박스 없이 파이프라인을 검증하기 위한 테스트 데이터.

생성:
  01_bl_pdf.eml        무역서류 메일 + PDF(B/L) 첨부
  02_forwarded_ci.eml  포워딩 메일(인라인) + PDF(CI) 첨부
  03_nested.eml        중첩 .eml(원 메일이 message/rfc822 로 첨부)
  04_tariff_body.eml   본문 only (Tariff 문의, 첨부 없음)
  05_order_xlsx.eml    발주 메일 + 엑셀 첨부
  06_misc_docx.eml     일반 메일 + docx 첨부
"""
import io
import os
from email.message import EmailMessage

SAMPLES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "samples")


def _pdf(text: str) -> bytes:
    import fitz
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 90), text, fontsize=11)
    data = doc.tobytes()
    doc.close()
    return data


def _xlsx(rows) -> bytes:
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "Order"
    for r in rows:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _docx(paras) -> bytes:
    import docx
    d = docx.Document()
    for p in paras:
        d.add_paragraph(p)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def _msg(subject, frm, to, body, mid):
    m = EmailMessage()
    m["Subject"] = subject
    m["From"] = frm
    m["To"] = to
    m["Date"] = "Wed, 10 Jun 2026 09:30:00 +0900"
    m["Message-ID"] = mid
    m.set_content(body)
    return m


def write(name, msg):
    os.makedirs(SAMPLES, exist_ok=True)
    path = os.path.join(SAMPLES, name)
    with open(path, "wb") as f:
        f.write(msg.as_bytes())
    print("wrote", path, f"({len(msg.as_bytes())} bytes)")


def main():
    # 01 — B/L PDF
    bl = _pdf("BILL OF LADING\nB/L No: SEAU1234567\nShipper: ACME EXPORT CO LTD\n"
              "Consignee: FSK TRADING INC\nPort of Loading: BUSAN\nPort of Discharge: LOS ANGELES\n"
              "Vessel: EVER GIVEN  Voyage: 099E\nContainer: 1 X 40HC")
    m1 = _msg("B/L for shipment SEAU1234567", "exporter@acme.com", "fsk-inbox@weraser.com",
              "Dear FSK,\n\nPlease find attached the Bill of Lading for your shipment.\n\nBest regards,\nACME Export",
              "<bl-001@acme.com>")
    m1.add_attachment(bl, maintype="application", subtype="pdf", filename="bill_of_lading.pdf")
    write("01_bl_pdf.eml", m1)

    # 02 — 포워딩(인라인) + CI PDF
    ci = _pdf("COMMERCIAL INVOICE\nInvoice No: CI-2026-0042\nSeller: ACME EXPORT CO LTD\n"
              "Buyer: FSK TRADING INC\nItem: Steel Pipes  Qty: 500  Unit Price: USD 12.50\n"
              "Total Amount: USD 6,250.00")
    fwd_body = ("FYI - please process.\n\n"
                "---------- Forwarded message ---------\n"
                "From: Jane Seller <jane@acme.com>\n"
                "Date: Tue, 9 Jun 2026 17:00:00 +0900\n"
                "Subject: Commercial Invoice CI-2026-0042\n"
                "To: Buyer FSK <po@fsk.com>\n\n"
                "Hi, attached is the commercial invoice for PO-2026-001. Please remit payment per terms.\n")
    m2 = _msg("Fwd: Commercial Invoice CI-2026-0042", "po@fsk.com", "fsk-inbox@weraser.com",
              fwd_body, "<fwd-002@fsk.com>")
    m2.add_attachment(ci, maintype="application", subtype="pdf", filename="commercial_invoice.pdf")
    write("02_forwarded_ci.eml", m2)

    # 03 — 중첩 .eml
    inner = _msg("Customs clearance documents", "broker@customs.example",
                 "fsk-logistics@fsk.com",
                 "Attached: certificate of origin and packing details for entry MRN26KR123.",
                 "<inner-003@customs.example>")
    inner.add_attachment(_pdf("CERTIFICATE OF ORIGIN\nExporter: ACME\nCountry of Origin: KOREA\n"
                              "Consignee: FSK TRADING INC"),
                         maintype="application", subtype="pdf", filename="certificate_of_origin.pdf")
    m3 = _msg("Fwd: Customs clearance documents", "fsk-logistics@fsk.com", "fsk-inbox@weraser.com",
              "Forwarding the customs docs received from our broker.", "<outer-003@fsk.com>")
    m3.add_attachment(inner, subtype="rfc822", filename="original.eml")
    write("03_nested.eml", m3)

    # 04 — 본문 only (Tariff)
    m4 = _msg("Tariff inquiry — HS code 7306.30 duty rate", "trade@fsk.com", "fsk-inbox@weraser.com",
              "Hello,\n\nCould you advise the current import tariff/duty rate for HS code 7306.30 "
              "(welded steel pipes) into the United States? We plan a shipment next month and need to "
              "estimate landed cost. Also, are there any anti-dumping duties applicable?\n\nThanks,\nTrade Team",
              "<tariff-004@fsk.com>")
    write("04_tariff_body.eml", m4)

    # 05 — 발주 + 엑셀
    xlsx = _xlsx([
        ["PO Number", "Item", "Qty", "Unit Price (USD)", "Amount (USD)"],
        ["PO-2026-001", "Steel Pipe 4inch", 500, 12.50, 6250.00],
        ["PO-2026-001", "Steel Flange", 200, 3.20, 640.00],
    ])
    m5 = _msg("Purchase Order PO-2026-001", "purchasing@fsk.com", "fsk-inbox@weraser.com",
              "Please confirm the attached purchase order PO-2026-001.", "<order-005@fsk.com>")
    m5.add_attachment(xlsx, maintype="application",
                      subtype="vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                      filename="purchase_order.xlsx")
    write("05_order_xlsx.eml", m5)

    # 06 — 일반 + docx
    docx_bytes = _docx([
        "Meeting Notes — FSK / ACME logistics sync",
        "Date: 2026-06-09",
        "1. Q3 shipment volume forecast reviewed.",
        "2. New incoterms (FOB Busan) agreed for next contract.",
        "3. Action: FSK to send updated PO by 2026-06-15.",
    ])
    m6 = _msg("Meeting notes from today's sync", "manager@fsk.com", "fsk-inbox@weraser.com",
              "Hi team, attached are the meeting notes from today.", "<misc-006@fsk.com>")
    m6.add_attachment(docx_bytes, maintype="application",
                      subtype="vnd.openxmlformats-officedocument.wordprocessingml.document",
                      filename="meeting_notes.docx")
    write("06_misc_docx.eml", m6)

    # 07 — 본문에 여러 문서 인라인 (BL 2건 + CI 1건, 첨부 없음)
    body7 = (
        "안녕하세요 FSK 담당자님,\n\n"
        "아래 선적 건들 정보 정리해 드립니다. 첨부 없이 본문으로 공유드립니다.\n\n"
        "[Bill of Lading #1]\n"
        "B/L No: MAEU111111\nShipper: ACME EXPORT CO LTD\nConsignee: FSK TRADING INC\n"
        "Port of Loading: BUSAN\nPort of Discharge: LOS ANGELES\nVessel: MAERSK SELANGOR  Voyage: 045E\n"
        "Container: 2 X 40HC\n\n"
        "[Bill of Lading #2]\n"
        "B/L No: MAEU222222\nShipper: ACME EXPORT CO LTD\nConsignee: FSK TRADING INC\n"
        "Port of Loading: BUSAN\nPort of Discharge: NEW YORK\nVessel: MSC ISABELLA  Voyage: 312W\n"
        "Container: 1 X 20GP\n\n"
        "[Commercial Invoice]\n"
        "Invoice No: CI-2026-0099\nSeller: ACME EXPORT CO LTD\nBuyer: FSK TRADING INC\n"
        "Item: Steel Pipes  Qty: 800  Unit Price: USD 12.50  Total: USD 10,000.00\n\n"
        "확인 부탁드립니다. 감사합니다.\n"
    )
    m7 = _msg("Shipment details (2 B/L + invoice) — inline", "exporter@acme.com",
              "fsk-inbox@weraser.com", body7, "<multi-007@acme.com>")
    write("07_body_multi_docs.eml", m7)


if __name__ == "__main__":
    main()
