"""emails / attachments / results 저장·조회."""
import json
from datetime import datetime, timezone

from .db import get_conn, init_db


def _now():
    return datetime.now(timezone.utc).isoformat()


class Repository:
    def __init__(self, db_path):
        self.db_path = db_path
        init_db(db_path)

    def exists(self, message_id) -> bool:
        conn = get_conn(self.db_path)
        try:
            row = conn.execute("SELECT 1 FROM emails WHERE message_id=?", (message_id,)).fetchone()
            return row is not None
        finally:
            conn.close()

    def save(self, parsed_email, email_result, source, status="ok"):
        """ParsedEmail + EmailResult 저장 → email_id 반환."""
        conn = get_conn(self.db_path)
        try:
            cur = conn.execute(
                """INSERT OR REPLACE INTO emails
                   (message_id, source, from_addr, to_addr, subject, sent_at, received_at,
                    body_text, email_type, email_type_code, email_type_reason, status, classifier_model,
                    total_input_tokens, total_output_tokens, est_cost_usd, created_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    parsed_email.message_id, source, parsed_email.from_addr, parsed_email.to_addr,
                    parsed_email.subject, parsed_email.sent_at, _now(), parsed_email.body_text,
                    email_result.email_type, email_result.email_type_code, email_result.email_type_reason,
                    status, email_result.classifier_model,
                    email_result.total_input_tokens, email_result.total_output_tokens,
                    round(email_result.est_cost_usd, 6), _now(),
                ),
            )
            email_id = cur.lastrowid

            # FSK 타입별 키 추출(메일 단위) — 첨부 아님
            if email_result.fsk_result:
                self._insert_result(conn, email_id, None, email_result.fsk_result)

            # 본문 다중문서 결과(병행) — 첨부 아님
            for body_ex in email_result.body_results:
                self._insert_result(conn, email_id, None, body_ex)

            # 첨부 + 첨부 결과 (원본 바이트는 미리보기용으로 ParsedEmail 에서 인덱스 매칭)
            src_atts = getattr(parsed_email, "attachments", []) or []
            for idx, ar in enumerate(email_result.attachments):
                data = src_atts[idx].data if idx < len(src_atts) else None
                acur = conn.execute(
                    """INSERT INTO attachments
                       (email_id, filename, content_type, file_type, size_bytes, doc_type,
                        ocr_engine, status, error, data, ocr_pages_json, ocr_boxes_json,
                        input_tokens, output_tokens, est_cost_usd, created_at)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        email_id, ar.filename, ar.content_type, ar.file_type, ar.size_bytes,
                        ar.doc_type, ar.ocr_engine, ar.status, ar.error, data,
                        json.dumps(ar.ocr_pages, ensure_ascii=False) if ar.ocr_pages else None,
                        json.dumps(ar.ocr_boxes, ensure_ascii=False) if ar.ocr_boxes else None,
                        ar.input_tokens, ar.output_tokens, round(ar.est_cost_usd, 6), _now(),
                    ),
                )
                attachment_id = acur.lastrowid
                if ar.extraction:
                    self._insert_result(conn, email_id, attachment_id, ar.extraction)

            conn.commit()
            return email_id
        finally:
            conn.close()

    @staticmethod
    def _insert_result(conn, email_id, attachment_id, ex):
        conn.execute(
            """INSERT INTO results
               (email_id, attachment_id, schema_kind, doc_type_or_email_type, extracted_json,
                confidence_json, model_name, input_tokens, output_tokens, est_cost_usd, created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (
                email_id, attachment_id, ex.schema_kind, ex.doc_type_or_email_type,
                json.dumps(ex.extracted_json, ensure_ascii=False),
                json.dumps(ex.confidence, ensure_ascii=False) if ex.confidence else None,
                ex.model_name, ex.input_tokens, ex.output_tokens, round(ex.est_cost_usd, 6), _now(),
            ),
        )

    def list_emails(self):
        conn = get_conn(self.db_path)
        try:
            rows = conn.execute(
                """SELECT e.*, (SELECT COUNT(*) FROM attachments a WHERE a.email_id=e.id) AS attachment_count
                   FROM emails e ORDER BY e.id DESC"""
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def get_email_detail(self, email_id):
        conn = get_conn(self.db_path)
        try:
            email = conn.execute("SELECT * FROM emails WHERE id=?", (email_id,)).fetchone()
            if not email:
                return None
            attachments = [dict(r) for r in conn.execute(
                """SELECT id, email_id, filename, content_type, file_type, size_bytes, doc_type,
                          ocr_engine, status, error, input_tokens, output_tokens, est_cost_usd, created_at,
                          ocr_pages_json, ocr_boxes_json, (data IS NOT NULL) AS has_data
                   FROM attachments WHERE email_id=? ORDER BY id""", (email_id,)
            ).fetchall()]
            for a in attachments:
                a["previewable"] = bool(a.get("has_data")) and a.get("file_type") in ("pdf", "image")
                a["ocr_pages"] = json.loads(a.pop("ocr_pages_json")) if a.get("ocr_pages_json") else []
                a["ocr_boxes"] = json.loads(a.pop("ocr_boxes_json")) if a.get("ocr_boxes_json") else []
            results = [dict(r) for r in conn.execute(
                "SELECT * FROM results WHERE email_id=? ORDER BY id", (email_id,)
            ).fetchall()]
            # results 의 JSON 필드 파싱
            for r in results:
                r["extracted"] = json.loads(r["extracted_json"]) if r["extracted_json"] else None
                r["confidence"] = json.loads(r["confidence_json"]) if r["confidence_json"] else None
            return {"email": dict(email), "attachments": attachments, "results": results}
        finally:
            conn.close()

    def get_attachment_raw(self, attachment_id):
        """(data_bytes, content_type, file_type, filename) 또는 None."""
        conn = get_conn(self.db_path)
        try:
            row = conn.execute(
                "SELECT data, content_type, file_type, filename FROM attachments WHERE id=?",
                (attachment_id,),
            ).fetchone()
            if not row or row["data"] is None:
                return None
            return row["data"], row["content_type"], row["file_type"], row["filename"]
        finally:
            conn.close()
