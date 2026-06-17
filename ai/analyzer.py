"""ai 패키지 공개 API — 팩토리(build_analyzer) + 오케스트레이터(Analyzer).

흐름:
  ParsedEmail
    → 메일 종류 분류(email_type)
    → 본문 GENERAL 추출(본문이 있으면)
    → 첨부 각각: 타입별 OCR/텍스트추출 → 문서타입 분류 → FIXED|GENERAL 추출
    → 토큰/비용 집계 → EmailResult
"""
import logging

from .ocr.file_io_handler import FileIOHandler
from .ocr.pdf_handler import PDFHandler
from .ocr.xml_handler import XMLHandler
from .ocr.ocr_handler import OCRHandler
from .ocr.document_processor import DocumentProcessor, parse_ocr_boxes
from .extract.llm_handler import (
    LLMHandler, ClaudeLLM, OpenAILLM, GroqLLM, GeminiLLM, OpenRouterLLM,
)
from .extract.extractor import Extractor
from .extract.schemas import fixed_spec
from .classify.email_classifier import EmailClassifier
from .classify.doc_classifier import DocClassifier
from .extract.fsk import FskClassifier, FskExtractor
from .extract.fsk_schemas import FSK_NAME_BY_CODE
from .docx.extractor import extract_docx_text
from .cost.pricing import estimate_cost
from .models import EmailResult, AttachmentResult, ExtractionResult
from .config import OCR_CONFIG

logger = logging.getLogger(__name__)

OCR_FILE_TYPES = {"pdf", "image", "xlsx"}

# 모든 LLM 사용처(분류·본문분할·본문추출·첨부추출)에 쓰는 단일 모델.
# 공식 Gemini API 모델 id (검색 확인). plain gemini-3.1-flash 는 미존재 → flash-lite 사용.
GEMINI_MODEL = "gemini-3.1-flash-lite"


def build_analyzer(config: dict):
    """config 키:
      aws_config: {'aws_access_key_id','aws_secret_access_key','region_name'} (선택)
      google_vision_config: {'enabled': bool, 'credentials_path': str} (선택)
      ocr_config: OCR_CONFIG override (선택)
      claude_api_keys: list[str] (선택)
      openai_api_keys: list[str] (선택)
      gemini_api_key: str (선택)
      groq_api_key: str (선택)
      openrouter_api_keys: list[str] | str (선택)
    """
    file_io = FileIOHandler()
    pdf_handler = PDFHandler(file_io)
    xml_handler = XMLHandler(file_io)

    ocr_handler = None
    aws_config = config.get("aws_config")
    if aws_config:
        try:
            ocr_handler = OCRHandler(
                aws_config, pdf_handler, file_io,
                google_vision_config=config.get("google_vision_config"),
            )
        except Exception as e:
            logger.warning(f"OCRHandler 초기화 실패(첨부 OCR 비활성): {e}")

    doc_processor = None
    if ocr_handler:
        doc_processor = DocumentProcessor(
            pdf_handler, xml_handler, ocr_handler, file_io,
            ocr_config=config.get("ocr_config", OCR_CONFIG),
        )

    # LLM: 모든 사용처를 단일 모델 gemini-3.1-flash-lite 로 통일 (Gemini 단독).
    # (멀티-프로바이더 폴백을 다시 쓰려면 여기서 다른 provider 들을 LLMHandler 에 추가)
    gemini_key = config.get("gemini_api_key")
    gemini = GeminiLLM(gemini_key, model_name=GEMINI_MODEL) if gemini_key else None
    llm_handler = LLMHandler(gemini_llm=gemini)

    # 본문 추출도 동일 모델
    body_llm_handler = LLMHandler(
        gemini_llm=GeminiLLM(gemini_key, model_name=GEMINI_MODEL)
    ) if gemini_key else None

    return Analyzer(
        doc_processor=doc_processor,
        extractor=Extractor(llm_handler, body_llm_handler),
        email_classifier=EmailClassifier(llm_handler),
        doc_classifier=DocClassifier(llm_handler),
        fsk_classifier=FskClassifier(llm_handler),
        fsk_extractor=FskExtractor(llm_handler),
    )


class Analyzer:
    def __init__(self, doc_processor, extractor, email_classifier, doc_classifier,
                 fsk_classifier=None, fsk_extractor=None):
        self.doc_processor = doc_processor
        self.extractor = extractor
        self.email_classifier = email_classifier
        self.doc_classifier = doc_classifier
        self.fsk_classifier = fsk_classifier
        self.fsk_extractor = fsk_extractor

    async def analyze(self, parsed_email) -> EmailResult:
        result = EmailResult(email_type="미분류")
        att_metas = [(a.filename, a.file_type) for a in parsed_email.attachments]

        # 1) 첨부 처리(OCR/무역서류 추출) — 동시에 OCR 텍스트 수집(FSK 키 추출 입력용)
        att_texts = []
        for att in parsed_email.attachments:
            ar, atext = await self._process_attachment(att, result)
            result.attachments.append(ar)
            if atext and atext.strip():
                att_texts.append(f"[첨부: {att.filename}]\n{atext}")

        # 2) FSK 타입 분류 (6타입)
        if self.fsk_classifier:
            try:
                code, reason, ci, co, cmodel = await self.fsk_classifier.classify(
                    parsed_email.subject, parsed_email.body_text, att_metas
                )
                result.email_type_code = code
                result.email_type = FSK_NAME_BY_CODE.get(code, code)
                result.email_type_reason = reason
                result.classifier_model = cmodel
                self._add_tokens(result, cmodel, ci, co)
            except Exception as e:
                logger.warning(f"FSK 분류 실패: {e}")

        # 3) 키 추출 (제목 + 본문 + 첨부 텍스트 종합)
        #    6타입 → 타입별 키, OTHER(기타) → 범용 추출(발신/수신/날짜/요약/조치)
        code = result.email_type_code
        if code:
            try:
                combined = (f"제목: {parsed_email.subject}\n\n본문:\n{parsed_email.body_text}\n\n"
                            + "\n\n".join(att_texts))
                if code == "OTHER":
                    _k1, _k2, extracted, conf, i, o, model = await self.extractor.extract_general(
                        combined, for_body=True
                    )
                    schema = "GENERAL"
                else:
                    extracted, i, o, model = await self.fsk_extractor.extract(code, combined)
                    conf, schema = None, "FSK"
                if extracted is not None:
                    cost = estimate_cost(model, i, o)
                    result.fsk_result = ExtractionResult(
                        schema_kind=schema, doc_type_or_email_type=code,
                        extracted_json=extracted, confidence=conf, model_name=model,
                        input_tokens=i, output_tokens=o, est_cost_usd=cost,
                    )
                    self._add_tokens(result, model, i, o)
            except Exception as e:
                logger.warning(f"키 추출 실패({code}): {e}")

        # 4) 본문 다중 문서 분할 → 문서별 추출 (무역서류 BL×N 등, 병행 기능)
        if parsed_email.body_text and parsed_email.body_text.strip():
            try:
                segments, di, do, dmodel = await self.email_classifier.segment_body_documents(
                    parsed_email.subject, parsed_email.body_text
                )
                self._add_tokens(result, dmodel, di, do)
                for doc_type, text in segments[:8]:
                    # 본문 분할은 무역서류(BL/CI 등) 인라인 케이스 전용 — OTHER/GENERAL 은 FSK 추출과 중복이라 생략
                    if not fixed_spec(doc_type):
                        continue
                    try:
                        kind, label, extracted, conf, i, o, model = await self.extractor.extract_fixed(
                            text, doc_type, for_body=True
                        )
                        if extracted is not None:
                            cost = estimate_cost(model, i, o)
                            result.body_results.append(ExtractionResult(
                                schema_kind=kind, doc_type_or_email_type=label,
                                extracted_json=extracted, confidence=conf, model_name=model,
                                input_tokens=i, output_tokens=o, est_cost_usd=cost,
                            ))
                            self._add_tokens(result, model, i, o)
                    except Exception as e:
                        logger.warning(f"본문 문서 추출 실패({doc_type}): {e}")
            except Exception as e:
                logger.warning(f"본문 분할 실패: {e}")

        return result

    async def _process_attachment(self, att, email_result):
        """반환: (AttachmentResult, 추출에 쓸 텍스트). 텍스트는 FSK 키 추출 입력으로 합쳐짐."""
        ar = AttachmentResult(
            filename=att.filename, content_type=att.content_type,
            file_type=att.file_type, size_bytes=att.size_bytes, status="ok",
        )
        att_text = ""
        try:
            if att.file_type in OCR_FILE_TYPES:
                if not self.doc_processor:
                    ar.status = "error"
                    ar.error = "OCR 미구성(AWS 자격증명 없음)"
                    return ar, ""
                merged_xml, user_input, _text, engine = await self.doc_processor.ocr_to_user_input(
                    att.data, att.filename, att.file_type, use_memory=True
                )
                att_text = user_input or ""
                ar.ocr_engine = engine
                ar.ocr_pages, ar.ocr_boxes = parse_ocr_boxes(merged_xml)
                doc_type = await self.doc_classifier.classify(merged_xml, user_input)
                ar.doc_type = doc_type
                kind, norm, extracted, conf, i, o, model = await self.extractor.extract_fixed(
                    user_input, doc_type
                )

            elif att.file_type == "docx":
                att_text = extract_docx_text(att.data)
                if not att_text.strip():
                    ar.status = "error"
                    ar.error = "docx 텍스트 추출 결과 없음"
                    return ar, ""
                ar.doc_type = "GENERAL"
                kind, norm, extracted, conf, i, o, model = await self.extractor.extract_general(att_text)

            else:
                ar.status = "unsupported"
                return ar, ""

            if extracted is None:
                ar.status = "error"
                ar.error = "LLM 추출 실패"
                return ar, att_text

            cost = estimate_cost(model, i, o)
            ar.extraction = ExtractionResult(
                schema_kind=kind, doc_type_or_email_type=ar.doc_type,
                extracted_json=extracted, confidence=conf, model_name=model,
                input_tokens=i, output_tokens=o, est_cost_usd=cost,
            )
            ar.input_tokens, ar.output_tokens, ar.est_cost_usd = i, o, cost
            self._add_tokens(email_result, model, i, o)
        except Exception as e:
            logger.error(f"첨부 처리 오류({att.filename}): {e}")
            ar.status = "error"
            ar.error = str(e)[:300]
        return ar, att_text

    @staticmethod
    def _add_tokens(email_result, model, in_tok, out_tok):
        email_result.total_input_tokens += in_tok or 0
        email_result.total_output_tokens += out_tok or 0
        email_result.est_cost_usd += estimate_cost(model, in_tok, out_tok)
