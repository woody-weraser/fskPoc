"""docx 첨부 텍스트 추출 (python-docx). 원본 엔진은 PDF/이미지/엑셀만 지원하므로 신규 추가."""
import io
import logging

logger = logging.getLogger(__name__)


def extract_docx_text(data: bytes) -> str:
    """docx 바이트 → 본문 텍스트(문단 + 표 셀). python-docx 미설치 시 빈 문자열."""
    try:
        import docx  # python-docx
    except ImportError:
        logger.warning("python-docx 미설치 — docx 텍스트 추출 불가")
        return ""

    try:
        document = docx.Document(io.BytesIO(data))
        parts = [p.text for p in document.paragraphs if p.text and p.text.strip()]
        for table in document.tables:
            for row in table.rows:
                cells = [c.text.strip() for c in row.cells if c.text and c.text.strip()]
                if cells:
                    parts.append(" | ".join(cells))
        return "\n".join(parts)
    except Exception as e:
        logger.error(f"docx 추출 오류: {e}")
        return ""
