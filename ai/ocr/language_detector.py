import logging

logger = logging.getLogger(__name__)


def detect_script_from_text(text: str, cjk_threshold: float = 0.15) -> str:
    """
    텍스트의 유니코드 범위를 분석하여 스크립트 종류를 판별합니다.

    Args:
        text: 분석할 텍스트
        cjk_threshold: CJK 문자 비율 임계값 (기본 15%)

    Returns:
        "cjk" - CJK 문자가 임계값 이상일 때 (한국어, 중국어, 일본어)
        "latin" - 라틴 문자 위주일 때
        "unknown" - 판별 불가 (텍스트 부족)
    """
    if not text or len(text.strip()) < 10:
        return "unknown"

    cjk_count = 0
    latin_count = 0

    for ch in text:
        cp = ord(ch)
        if (0xAC00 <= cp <= 0xD7AF or     # Hangul Syllables (가-힣)
            0x1100 <= cp <= 0x11FF or      # Hangul Jamo
            0x3130 <= cp <= 0x318F or      # Hangul Compatibility Jamo
            0xA960 <= cp <= 0xA97F or      # Hangul Jamo Extended-A
            0xD7B0 <= cp <= 0xD7FF or      # Hangul Jamo Extended-B
            0x4E00 <= cp <= 0x9FFF or      # CJK Unified Ideographs
            0x3400 <= cp <= 0x4DBF or      # CJK Unified Ideographs Extension A
            0x3040 <= cp <= 0x309F or      # Hiragana
            0x30A0 <= cp <= 0x30FF or      # Katakana
            0xFF66 <= cp <= 0xFF9F):       # Halfwidth Katakana
            cjk_count += 1
        elif ch.isalpha():
            latin_count += 1

    total = cjk_count + latin_count
    if total == 0:
        return "unknown"

    ratio = cjk_count / total
    logger.info(f"언어 감지: CJK={cjk_count}, Latin={latin_count}, CJK 비율={ratio:.2%}")

    if ratio >= cjk_threshold:
        return "cjk"
    return "latin"
