"""첨부 문서타입 분류 — 원본 determine_doc_type(키워드 우선 + LLM 폴백) 래퍼.

unknown 은 raise 하지 않고 "GENERAL" 을 돌려준다(llm_handler 에서 이미 처리).
"""
import logging

logger = logging.getLogger(__name__)


class DocClassifier:
    def __init__(self, llm_handler):
        self.llm = llm_handler

    async def classify(self, merged_xml, user_input):
        """반환: doc_type (BL/AWB/CI/PL/DN/CO/BC/GENERAL)."""
        try:
            return await self.llm.determine_doc_type(merged_xml, user_input)
        except Exception as e:
            logger.warning(f"문서타입 분류 실패: {e} → GENERAL")
            return "GENERAL"
