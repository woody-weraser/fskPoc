"""FSK 메일 분류기 + 타입별 키 추출기. 프롬프트는 fsk_schemas 정의서에서 동적 생성."""
import logging
from .fsk_schemas import FSK_TYPES, FSK_TYPE_CODES, ALLOWED_CODES, OTHER_CODE, keys_for

logger = logging.getLogger(__name__)


def build_classify_prompt():
    lines = [
        "You classify a forwarded FSK L&S (freight/logistics) email into EXACTLY ONE type code.",
        "",
        "Types (code: 한글명 — 분류 단서):",
    ]
    for c, v in FSK_TYPES.items():
        lines.append(f"- {c} ({v['name']}): {v['clue']}")
    lines += [
        "- OTHER (기타·미분류): 위 6개 업무 타입 어디에도 해당하지 않는 메일(사내 공지·뉴스레터·광고·일정 안내·무관한 메일 등).",
        "",
        "You are given the subject, body, and attachment filenames/types.",
        "Pick the single best type by the email's overall business intent.",
        "위 6개 타입에 분명히 맞지 않으면 억지로 끼워맞추지 말고 OTHER 로 분류하라.",
        "For 'reason', write 2-4 sentences IN KOREAN: 제목·본문·첨부의 구체적 단서를 인용하고, 헷갈리는 다른 타입을 왜 배제했는지 밝혀라.",
        'Respond ONLY with JSON, no other text: {"type": "<ONE CODE>", "reason": "<2-4문장 한국어 근거>"}',
    ]
    return "\n".join(lines)


CLASSIFY_PROMPT = build_classify_prompt()


def build_extract_prompt(code):
    v = FSK_TYPES[code]
    lines = [
        f"You extract structured fields from an FSK L&S email classified as '{v['name']}'.",
        "Input is the subject + body + attachment text (OCR / Excel cells).",
        "",
        "Extract these fields. Use null when a field is absent. Do NOT invent values.",
    ]
    for kid, klabel in v["keys"]:
        lines.append(f"- {kid}: {klabel}")
    lines += [
        "",
        "서술형/요약형 값은 한국어로 쓰되, 회사명·인명·번호·코드·날짜·통화·금액은 원문 그대로 두라(번역/현지화 금지).",
        "추가로 '_evidence' 객체를 포함하라: 값이 본문/첨부에 '그대로' 적혀있지 않고 "
        "추론·정규화·여러 곳 종합으로 도출한 필드에 한해, 그 필드ID를 키로 한 문장 한국어 근거를 적어라 "
        "(어떤 단서로 그렇게 판단했는지. 예: \"본문에 '$' 기호가 있어 통화를 USD로 판단\", \"'reefer/해상건' 문구로 운송모드를 해상으로 판단\"). "
        "본문/첨부에 글자 그대로 있는 값은 _evidence 에 넣지 마라.",
        "또한 '_source' 객체를 포함하라: 각 필드 값이 입력(제목/본문/첨부 텍스트)에 '글자 그대로' 등장하면, "
        "그 필드ID를 키로 입력에서 '그대로 복사한 짧은 원문 구절'을 넣어라(하이라이트 위치 찾기용). "
        "여러 곳을 합치거나 정규화한 값은 그 값을 가장 잘 식별하는 핵심 구절 하나만 넣고, 원문에 전혀 없으면 생략하라. "
        "원문을 변형하지 말고 그대로 복사할 것(번역/재배열 금지).",
        "Respond ONLY with a JSON object containing EXACTLY these keys plus _evidence and _source:",
        "{" + ", ".join(f'"{kid}": null' for kid, _ in v["keys"]) + ', "_evidence": {}, "_source": {}}',
    ]
    return "\n".join(lines)


class FskClassifier:
    def __init__(self, llm_handler):
        self.llm = llm_handler

    async def classify(self, subject, body, att_metas):
        """반환: (code, reason, in_tok, out_tok, model)."""
        att = "\n".join(f"- {fn} ({ft})" for fn, ft in att_metas) or "(none)"
        user_prompt = (
            f"Subject: {subject or '(none)'}\n\n"
            f"Body:\n{(body or '(empty)')[:5000]}\n\n"
            f"Attachments:\n{att}"
        )
        result, i, o, _r, model = await self.llm.process_with_multiple_llms(
            user_prompt, CLASSIFY_PROMPT, None, "GENERAL",
            use_memory=True, valid_keys=None, max_tokens=600,
        )
        code, reason = OTHER_CODE, ""
        if isinstance(result, dict):
            t = str(result.get("type", "")).strip().upper()
            if t in ALLOWED_CODES:
                code = t
            else:
                logger.warning(f"FSK 분류 코드 미인식: {result.get('type')} → OTHER")
            reason = str(result.get("reason", ""))[:1000]
        else:
            logger.warning("FSK 분류 응답 파싱 실패 → OTHER")
        return code, reason, i, o, model


class FskExtractor:
    def __init__(self, llm_handler):
        self.llm = llm_handler

    async def extract(self, code, combined_text):
        """타입 키 추출. 반환: (extracted_dict|None, in_tok, out_tok, model)."""
        keys = [kid for kid, _ in keys_for(code)]
        if not keys or not combined_text or not combined_text.strip():
            return None, 0, 0, None
        extracted, i, o, _r, model = await self.llm.process_with_multiple_llms(
            combined_text[:12000], build_extract_prompt(code), None, code,
            use_memory=True, valid_keys=set(keys),
        )
        return extracted, i, o, model
