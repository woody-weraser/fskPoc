import os
import logging
import xml.etree.ElementTree as ET
from .language_detector import detect_script_from_text
import traceback

logger = logging.getLogger(__name__)


def parse_ocr_boxes(merged_xml):
    """merged_xml(document/page/text) → (pages, boxes).
    pages=[{page,width,height}], boxes=[{page,x0,y0,x1,y1,text}].
    엑셀(workbook)은 미리보기 대상이 아니므로 빈 리스트 반환."""
    pages, boxes = [], []
    if not merged_xml:
        return pages, boxes
    try:
        root = ET.fromstring(merged_xml)
    except ET.ParseError:
        return pages, boxes
    if root.tag == "workbook":
        return pages, boxes
    for page in root.findall(".//page"):
        try:
            pn = int(page.get("number", 1))
            pw = float(page.get("width", 0) or 0)
            ph = float(page.get("height", 0) or 0)
        except ValueError:
            continue
        pages.append({"page": pn, "width": pw, "height": ph})
        for t in page.findall(".//text"):
            txt = (t.text or "").strip()
            if not txt:
                continue
            try:
                boxes.append({
                    "page": pn,
                    "x0": float(t.get("x0", 0) or 0), "y0": float(t.get("y0", 0) or 0),
                    "x1": float(t.get("x1", 0) or 0), "y1": float(t.get("y1", 0) or 0),
                    "text": txt,
                })
            except ValueError:
                continue
    return pages, boxes


class DocumentProcessor:
    """첨부파일(PDF/이미지/엑셀) → OCR/네이티브텍스트 추출 → LLM 입력 텍스트(user_input).

    원본 remaster_analyzer 의 OCR 라우팅(Textract/Vision/native)을 그대로 이식하되,
    문서타입 분류·LLM 추출 부분은 떼어냈다(ai/classify, ai/extract 가 담당).
    """

    def __init__(self, pdf_handler, xml_handler, ocr_handler, file_io_handler, ocr_config=None):
        self.pdf_handler = pdf_handler
        self.xml_handler = xml_handler
        self.ocr_handler = ocr_handler
        self.file_io_handler = file_io_handler

        # OCR 라우팅 설정
        ocr_config = ocr_config or {}
        self.cjk_threshold = ocr_config.get('cjk_threshold', 0.15)
        self.textract_confidence_threshold = ocr_config.get('textract_confidence_threshold', 70.0)
        self.enable_vision_fallback = ocr_config.get('enable_vision_fallback', True)

    async def _determine_ocr_engine(self, original_xml, file_data, file_type, lang_hint, use_memory):
        """OCR 엔진 결정.

        우선순위:
        1. 호출자의 lang 힌트
        2. Vision 클라이언트 미설정 시 항상 Textract
        3. fitz 추출 텍스트의 유니코드 분석 (PDF)
        4. Textract 1페이지 probe 신뢰도 체크 (스캔 PDF / 이미지)
        """
        # 1. 명시적 언어 힌트
        if lang_hint:
            cjk_langs = {"ko", "ja", "zh", "zh-cn", "zh-tw", "zh-hans", "zh-hant"}
            if lang_hint.lower() in cjk_langs:
                logger.info(f"언어 힌트 '{lang_hint}' → Google Vision 사용")
                return "vision"
            else:
                logger.info(f"언어 힌트 '{lang_hint}' → Textract 사용")
                return "textract"

        # 2. Vision 클라이언트 미설정 또는 폴백 비활성화
        if not self.enable_vision_fallback or not self.ocr_handler.vision_client:
            logger.info("Vision 폴백 비활성화 또는 미설정 → Textract 사용")
            return "textract"

        # 3. fitz 추출 텍스트 유니코드 분석 (PDF 임베디드 텍스트가 있는 경우)
        if original_xml:
            fitz_text = self._extract_plain_text_from_xml(original_xml)
            if len(fitz_text.strip()) >= 10:
                script = detect_script_from_text(fitz_text, self.cjk_threshold)
                if script == "cjk":
                    logger.info("fitz 텍스트에서 CJK 스크립트 감지 → Google Vision 사용")
                    return "vision"
                elif script == "latin":
                    logger.info("fitz 텍스트에서 Latin 스크립트 감지 → Textract 사용")
                    return "textract"
                # "unknown"이면 아래 probe로 넘어감

        # 4. Textract 1페이지 probe (스캔 PDF, 이미지, 또는 fitz 텍스트 부족)
        logger.info("fitz 텍스트 부족. Textract 1페이지 probe로 신뢰도 확인 중...")
        try:
            if file_type == 'image':
                if use_memory:
                    probe_data = file_data
                else:
                    probe_data = await self.file_io_handler.read_file(file_data, 'rb')
            else:
                images = await self.ocr_handler.pdf_handler.convert_pdf_to_images(file_data)
                probe_data = images[0] if images else None

            if probe_data:
                avg_confidence = await self.ocr_handler.probe_textract_confidence(probe_data)
                if avg_confidence < self.textract_confidence_threshold:
                    logger.info(
                        f"Textract 신뢰도 낮음 ({avg_confidence:.1f}% < {self.textract_confidence_threshold}%) → Google Vision 사용"
                    )
                    return "vision"
                else:
                    logger.info(f"Textract 신뢰도 양호 ({avg_confidence:.1f}%) → Textract 사용")
                    return "textract"
        except Exception as e:
            logger.warning(f"Textract probe 실패: {e}. Textract로 폴백합니다.")

        return "textract"

    def _extract_plain_text_from_xml(self, xml_string: str) -> str:
        """XML에서 텍스트만 추출하여 언어 감지에 사용."""
        try:
            root = ET.fromstring(xml_string)
            texts = [elem.text for elem in root.findall('.//text') if elem.text]
            return " ".join(texts)
        except ET.ParseError:
            return ""

    async def _run_ocr(self, ocr_engine, processed_file_data, file_type, use_memory):
        """선택된 OCR 엔진으로 실행. Vision 실패 시 Textract로 폴백."""
        if ocr_engine == "vision":
            try:
                return await self.ocr_handler.process_document_with_vision(
                    processed_file_data, file_type, use_memory
                )
            except Exception as e:
                logger.warning(f"Google Vision OCR 실패: {e}. Textract로 폴백합니다.")
                return await self.ocr_handler.process_document_with_textract(
                    processed_file_data, file_type, use_memory
                )
        else:
            return await self.ocr_handler.process_document_with_textract(
                processed_file_data, file_type, use_memory
            )

    async def ocr_to_user_input(self, file_data, file_name, file_type, use_memory=True, lang=None):
        """파일 바이트 → (merged_xml, user_input, extracted_text, ocr_engine).

        file_type: 'pdf' | 'image' | 'xlsx'
        반환되는 user_input 은 LLM 분류·추출의 입력으로 쓰인다.
        """
        ocr_engine = None

        if file_type == 'pdf':
            logger.info("Extracting text from original PDF (fitz)...")
            original_xml = await self.pdf_handler.extract_text_and_create_xml(file_data, use_memory)

            logger.info("Masking embedded text before OCR...")
            processed_file_data = await self.pdf_handler.remove_text(file_data, None, use_memory)

            ocr_engine = await self._determine_ocr_engine(
                original_xml, processed_file_data, file_type, lang, use_memory
            )
            logger.info(f"Running OCR (engine: {ocr_engine})...")
            ocr_xml = await self._run_ocr(ocr_engine, processed_file_data, file_type, use_memory)

        elif file_type == 'image':
            original_xml = None
            processed_file_data = file_data
            ocr_engine = await self._determine_ocr_engine(
                original_xml, processed_file_data, file_type, lang, use_memory
            )
            logger.info(f"Running OCR (engine: {ocr_engine})...")
            ocr_xml = await self._run_ocr(ocr_engine, processed_file_data, file_type, use_memory)

        elif file_type == 'xlsx':
            logger.info("Extracting content from Excel file (openpyxl)...")
            original_xml = await self.file_io_handler.extract_xlsx_to_xml(file_data, use_memory=True)
            ocr_xml = None
            ocr_engine = "none"
        else:
            raise ValueError(f"Unsupported file type: {file_type}")

        # XML 병합
        if file_type != 'xlsx':
            merged_xml_content, extracted_text = await self.xml_handler.merge_xmls(
                original_xml, ocr_xml, None, file_name, use_memory=True
            )
        else:
            merged_xml_content = original_xml
            extracted_text = ""

        # LLM 입력 텍스트 생성
        user_input = await self.file_io_handler.create_user_input_for_llm(
            merged_xml_content, None, file_name, use_memory=True
        )

        return merged_xml_content, user_input, extracted_text, ocr_engine
