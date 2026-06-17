"""고수준 추출기 — FIXED(타입별 고정 스키마) / GENERAL(범용) 추출을 LLMHandler 로 수행."""
import logging
from .schemas import fixed_spec
from .prompts import GENERAL_EXTRACTION_PROMPT

logger = logging.getLogger(__name__)


class Extractor:
    def __init__(self, llm_handler, body_llm_handler=None):
        self.llm = llm_handler
        # 본문 추출 전용 핸들러(없으면 공용 사용). 본문은 더 강한 모델로 추출.
        self.body_llm = body_llm_handler or llm_handler

    async def extract_fixed(self, user_input, doc_type, for_body=False):
        """고정 스키마 추출. for_body=True 면 본문 전용 핸들러(강한 모델) 사용.
        반환: (schema_kind, norm_type, extracted, confidence, in_tok, out_tok, model)."""
        spec = fixed_spec(doc_type)
        if spec is None:
            # 고정 스키마가 없으면 GENERAL 로 위임 (라벨은 원래 doc_type 유지)
            kind, norm, extracted, conf, i, o, m = await self.extract_general(user_input, for_body=for_body)
            label = doc_type if doc_type and doc_type != "OTHER" else "GENERAL"
            return "GENERAL", label, extracted, conf, i, o, m

        norm, valid_keys, system_prompt = spec
        handler = self.body_llm if for_body else self.llm
        extracted, in_tok, out_tok, _result, model = await handler.process_with_multiple_llms(
            user_input, system_prompt, None, norm, use_memory=True, valid_keys=valid_keys
        )
        confidence = None
        if isinstance(extracted, dict):
            confidence = extracted.pop("_confidence", None)
        return "FIXED", norm, extracted, confidence, in_tok, out_tok, model

    async def extract_general(self, text, for_body=False):
        """범용 스키마 추출. for_body=True 면 본문 전용 핸들러(강한 모델) 사용.
        반환: (schema_kind, kind, extracted, confidence, in_tok, out_tok, model)."""
        if not text or not text.strip():
            return "GENERAL", "GENERAL", None, None, 0, 0, None
        handler = self.body_llm if for_body else self.llm
        extracted, in_tok, out_tok, _result, model = await handler.process_with_multiple_llms(
            text, GENERAL_EXTRACTION_PROMPT, None, "GENERAL", use_memory=True, valid_keys=None
        )
        confidence = None
        if isinstance(extracted, dict):
            confidence = extracted.pop("_confidence", None)
        return "GENERAL", "GENERAL", extracted, confidence, in_tok, out_tok, model
