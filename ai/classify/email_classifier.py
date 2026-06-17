"""메일 종류 분류 (신규) — 제목 + 본문 + 첨부 메타로 email_type 판별."""
import logging
from ..extract.prompts import EMAIL_CLASSIFIER_PROMPT, BODY_SEGMENT_PROMPT
from ..extract.schemas import EMAIL_TYPES

logger = logging.getLogger(__name__)

_BODY_DOC_CODES = {"BL", "AWB", "CI", "PL", "DN", "CO", "ORDER", "TARIFF", "OTHER"}


class EmailClassifier:
    def __init__(self, llm_handler):
        self.llm = llm_handler

    async def classify(self, subject, body_text, attachment_metas):
        """attachment_metas: list[(filename, file_type)].
        반환: (email_type, reason, in_tok, out_tok, model)."""
        att_lines = "\n".join(f"- {fn} ({ft})" for fn, ft in attachment_metas) or "(none)"
        user_prompt = (
            f"Subject: {subject or '(none)'}\n\n"
            f"Body:\n{(body_text or '(empty)')[:4000]}\n\n"
            f"Attachments:\n{att_lines}"
        )

        result, in_tok, out_tok, _r, model = await self.llm.process_with_multiple_llms(
            user_prompt, EMAIL_CLASSIFIER_PROMPT, None, "GENERAL",
            use_memory=True, valid_keys=None, max_tokens=500,
        )

        email_type = "GENERAL"
        reason = ""
        if isinstance(result, dict):
            et = str(result.get("email_type", "")).strip().upper()
            if et in EMAIL_TYPES:
                email_type = et
            reason = str(result.get("reason", ""))[:1000]
        else:
            logger.warning("메일 분류 응답 파싱 실패 → GENERAL")

        return email_type, reason, in_tok, out_tok, model

    async def segment_body_documents(self, subject, body_text):
        """본문을 문서 인스턴스 단위로 분할.
        반환: (segments, in_tok, out_tok, model)  — segments = [(doc_type, text), ...].
        분할 실패/없음이면 빈 리스트(호출측에서 본문 전체를 GENERAL 처리)."""
        if not body_text or not body_text.strip():
            return [], 0, 0, None
        user_prompt = f"Subject: {subject or '(none)'}\n\nBody:\n{body_text[:12000]}"
        result, in_tok, out_tok, _r, model = await self.llm.process_with_multiple_llms(
            user_prompt, BODY_SEGMENT_PROMPT, None, "GENERAL",
            use_memory=True, valid_keys=None, max_tokens=8192,
        )
        segments = []
        if isinstance(result, dict) and isinstance(result.get("documents"), list):
            for d in result["documents"]:
                if not isinstance(d, dict):
                    continue
                dt = str(d.get("doc_type", "")).strip().upper()
                txt = d.get("text") or ""
                if dt in _BODY_DOC_CODES and isinstance(txt, str) and txt.strip():
                    segments.append((dt, txt))
        else:
            logger.warning("본문 분할 응답 파싱 실패 → 본문 전체 GENERAL 처리로 폴백")
        return segments, in_tok, out_tok, model
