"""raw 메일 바이트 → ParsedEmail. 포워딩 언랩 / 중첩 .eml / 첨부 타입 감지를 처리.

stdlib email 만 사용(추가 의존성 없음).
"""
import re
import hashlib
import logging
from email import policy
from email.parser import BytesParser

from ai.models import ParsedEmail, Attachment

logger = logging.getLogger(__name__)

_IMAGE_EXT = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".gif"}
_PDF_EXT = {".pdf"}
_XLSX_EXT = {".xlsx", ".xls"}
_DOCX_EXT = {".docx"}

_FWD_MARKERS = (
    "---------- Forwarded message ---------",
    "----- Forwarded Message -----",
    "Begin forwarded message:",
    "-------- Original Message --------",
    "-------- 원본 메일 --------",
)


def detect_file_type(filename: str, content_type: str = "") -> str:
    name = (filename or "").lower()
    ext = name[name.rfind("."):] if "." in name else ""
    ct = (content_type or "").lower()
    if ext in _PDF_EXT or ct == "application/pdf":
        return "pdf"
    if ext in _IMAGE_EXT or ct.startswith("image/"):
        return "image"
    if ext in _XLSX_EXT or "spreadsheet" in ct or ct == "application/vnd.ms-excel":
        return "xlsx"
    if ext in _DOCX_EXT or "wordprocessingml" in ct or ct == "application/msword":
        return "docx"
    return "other"


def unwrap_forwarded(body: str):
    """포워딩 본문에서 (정리된 본문, 원 발신자 or None) 추출."""
    if not body:
        return body, None
    marker_pos = -1
    for m in _FWD_MARKERS:
        p = body.find(m)
        if p != -1:
            marker_pos = p
            break
    if marker_pos == -1:
        return body, None

    after = body[marker_pos:]
    # 임베드된 From: 추출
    orig_from = None
    fm = re.search(r"^\s*From:\s*(.+)$", after, re.MULTILINE | re.IGNORECASE)
    if fm:
        orig_from = fm.group(1).strip()
    # 헤더 블록(From/To/Subject/Date/Sent/보낸사람...) 이후 본문만 남김
    lines = after.splitlines()
    start = 0
    header_re = re.compile(r"^\s*(From|To|Cc|Subject|Date|Sent|보낸사람|받는사람|제목|날짜)\s*:", re.IGNORECASE)
    seen_header = False
    for i, ln in enumerate(lines):
        if header_re.match(ln) or ln.strip().startswith("--"):
            seen_header = True
            start = i + 1
        elif seen_header and not ln.strip():
            start = i + 1
            break
    cleaned = "\n".join(lines[start:]).strip()
    return (cleaned or body), orig_from


def _leaf_attachment(part):
    filename = part.get_filename() or "attachment"
    content_type = part.get_content_type()
    try:
        data = part.get_payload(decode=True)
    except Exception:
        data = None
    if data is None:
        return None
    return Attachment(
        filename=filename,
        content_type=content_type,
        file_type=detect_file_type(filename, content_type),
        data=data,
        size_bytes=len(data),
    )


def _collect(part, depth, body_parts, html_parts, attachments, nested):
    ctype = part.get_content_type()

    if ctype == "message/rfc822" and depth < 3:
        payload = part.get_payload()
        inner = payload[0] if isinstance(payload, list) and payload else payload
        if hasattr(inner, "get_content_type"):
            nested.append(_parse_message(inner, source="nested", raw_size=0, depth=depth + 1))
        return

    if part.is_multipart():
        for sub in part.iter_parts():
            _collect(sub, depth, body_parts, html_parts, attachments, nested)
        return

    # leaf part
    filename = part.get_filename()
    disp = part.get_content_disposition()
    if filename or disp == "attachment":
        att = _leaf_attachment(part)
        if att:
            attachments.append(att)
        return

    if ctype == "text/plain":
        try:
            body_parts.append(part.get_content())
        except Exception:
            pass
    elif ctype == "text/html":
        try:
            html_parts.append(part.get_content())
        except Exception:
            pass


def _html_to_text(html: str) -> str:
    text = re.sub(r"(?is)<(script|style).*?</\1>", "", html)
    text = re.sub(r"(?i)<br\s*/?>", "\n", text)
    text = re.sub(r"(?i)</p>", "\n", text)
    text = re.sub(r"<[^>]+>", "", text)
    text = re.sub(r"&nbsp;", " ", text)
    text = re.sub(r"&amp;", "&", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _parse_message(msg, source, raw_size, depth=0) -> ParsedEmail:
    subject = str(msg["subject"] or "")
    from_addr = str(msg["from"] or "")
    to_addr = str(msg["to"] or "")
    sent_at = str(msg["date"]) if msg["date"] else None
    message_id = str(msg["message-id"] or "").strip()

    body_parts, html_parts, attachments, nested = [], [], [], []
    _collect(msg, depth, body_parts, html_parts, attachments, nested)

    body_text = "\n".join(p for p in body_parts if p).strip()
    if not body_text and html_parts:
        body_text = _html_to_text("\n".join(html_parts))

    # 포워딩 언랩 — 원 발신자 보존
    cleaned, orig_from = unwrap_forwarded(body_text)
    body_text = cleaned

    # 중첩 .eml 평탄화: 내부 첨부를 끌어올리고, 본문/발신자는 내부 우선
    for ne in nested:
        attachments.extend(ne.attachments)
        if ne.body_text and len(ne.body_text.strip()) > len(body_text.strip()):
            body_text = ne.body_text
        if ne.from_addr and not orig_from:
            orig_from = ne.from_addr

    if orig_from:
        from_addr = orig_from  # 실제 거래 상대(포워더가 아니라)

    if not message_id:
        message_id = "synth-" + hashlib.md5(
            (subject + from_addr + (sent_at or "") + str(raw_size)).encode("utf-8", "ignore")
        ).hexdigest()[:20]

    return ParsedEmail(
        message_id=message_id, from_addr=from_addr, to_addr=to_addr,
        subject=subject, sent_at=sent_at, body_text=body_text,
        attachments=attachments, source=source, raw_size=raw_size,
    )


def parse_email_bytes(raw: bytes, source: str = "eml") -> ParsedEmail:
    msg = BytesParser(policy=policy.default).parsebytes(raw)
    return _parse_message(msg, source=source, raw_size=len(raw))


# ── .msg (Outlook OLE) 파싱 ──
_OLE_SIG = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"


def _parse_extract_msg(m, source, raw_size, depth=0) -> ParsedEmail:
    subject = m.subject or ""
    from_addr = (m.sender or "").replace("\t", " ").strip()
    to_addr = (m.to or "") if getattr(m, "to", None) else ""
    sent_at = str(m.date) if getattr(m, "date", None) else None
    message_id = (getattr(m, "messageId", None) or "").strip()

    # 본문: plain → (실패/없으면) html. RTF 압축 오류 등으로 m.body 가 예외를 던질 수 있어 방어.
    body_text = ""
    try:
        body_text = m.body or ""
    except Exception as e:
        logger.warning(f".msg body 추출 실패(plain): {e}")
    if not body_text:
        try:
            hb = getattr(m, "htmlBody", None)
            if hb:
                if isinstance(hb, (bytes, bytearray)):
                    hb = hb.decode("utf-8", "ignore")
                body_text = _html_to_text(hb)
        except Exception as e:
            logger.warning(f".msg body 추출 실패(html): {e}")

    attachments = []
    for a in (m.attachments or []):
        data = getattr(a, "data", None)
        fname = getattr(a, "longFilename", None) or getattr(a, "shortFilename", None) or "attachment"
        ft = detect_file_type(fname, "")
        is_inline = bool(getattr(a, "cid", None) or getattr(a, "contentId", None))
        # 인라인 "이미지"(서명 로고 등)만 제외. PDF/엑셀/docx 는 cid 있어도 실제 첨부이므로 유지.
        if is_inline and ft == "image":
            continue
        if isinstance(data, (bytes, bytearray)):
            data = bytes(data)
            attachments.append(Attachment(
                filename=fname, content_type="", file_type=ft,
                data=data, size_bytes=len(data),
            ))
        elif hasattr(data, "attachments") and depth < 3:  # 중첩 .msg
            inner = _parse_extract_msg(data, source, 0, depth + 1)
            attachments.extend(inner.attachments)
            if inner.body_text and len(inner.body_text.strip()) > len(body_text.strip()):
                body_text = inner.body_text

    body_text, _orig = unwrap_forwarded(body_text)

    if not message_id:
        message_id = "msg-" + hashlib.md5(
            (subject + from_addr + (sent_at or "") + str(raw_size)).encode("utf-8", "ignore")
        ).hexdigest()[:20]

    return ParsedEmail(
        message_id=message_id, from_addr=from_addr, to_addr=to_addr,
        subject=subject, sent_at=sent_at, body_text=body_text,
        attachments=attachments, source=source, raw_size=raw_size,
    )


def parse_msg_bytes(raw: bytes, source: str = "msg") -> ParsedEmail:
    import extract_msg
    m = extract_msg.Message(raw)
    try:
        return _parse_extract_msg(m, source=source, raw_size=len(raw))
    finally:
        try:
            m.close()
        except Exception:
            pass


def parse_any(raw: bytes, source: str = "eml") -> ParsedEmail:
    """OLE 시그니처면 .msg, 아니면 .eml 로 파싱."""
    if raw[:8] == _OLE_SIG:
        return parse_msg_bytes(raw, source=source if source != "eml" else "msg")
    return parse_email_bytes(raw, source=source)
