"""인제스트 파이프라인: raw/구성된 메일 → ai 분석 → SQLite 저장."""
import logging
from dataclasses import asdict

from ai.models import ParsedEmail, Attachment
from .ingestion.email_parser import parse_any, detect_file_type

logger = logging.getLogger(__name__)


class Pipeline:
    def __init__(self, analyzer, repository):
        self.analyzer = analyzer
        self.repository = repository

    async def process_parsed(self, parsed: ParsedEmail, persist=True):
        result = await self.analyzer.analyze(parsed)
        email_id = None
        if persist:
            email_id = self.repository.save(parsed, result, parsed.source)
        return email_id, result

    async def process_raw(self, raw: bytes, source: str, skip_seen=True, persist=True):
        parsed = parse_any(raw, source=source)
        if skip_seen and persist and self.repository.exists(parsed.message_id):
            logger.info(f"이미 처리된 메일 skip: {parsed.message_id}")
            return None, None, parsed
        email_id, result = await self.process_parsed(parsed, persist=persist)
        return email_id, result, parsed

    async def poll(self, source, persist=True):
        """MailSource 를 폴링하여 미처리 메일을 처리. 처리 건수 반환."""
        processed = 0
        for raw in source.fetch():
            try:
                email_id, result, parsed = await self.process_raw(raw, source.name, persist=persist)
                if email_id is not None:
                    processed += 1
            except Exception as e:
                logger.error(f"메일 처리 실패: {e}")
        return processed

    @staticmethod
    def build_manual_email(subject, body, attachment_filename=None, attachment_bytes=None):
        attachments = []
        if attachment_filename and attachment_bytes:
            ft = detect_file_type(attachment_filename, "")
            attachments.append(Attachment(
                filename=attachment_filename, content_type="", file_type=ft,
                data=attachment_bytes, size_bytes=len(attachment_bytes),
            ))
        import hashlib
        mid = "manual-" + hashlib.md5((subject + body + (attachment_filename or "")).encode("utf-8", "ignore")).hexdigest()[:16]
        return ParsedEmail(
            message_id=mid, from_addr="(manual)", to_addr="(manual)",
            subject=subject, sent_at=None, body_text=body,
            attachments=attachments, source="manual",
        )


def result_to_dict(parsed: ParsedEmail, result):
    """ParsedEmail + EmailResult → JSON 직렬화 가능 dict (API 응답용; raw bytes 제외)."""
    return {
        "email": {
            "message_id": parsed.message_id,
            "from": parsed.from_addr,
            "to": parsed.to_addr,
            "subject": parsed.subject,
            "sent_at": parsed.sent_at,
            "source": parsed.source,
            "body_text": parsed.body_text,
        },
        "result": asdict(result),
    }
