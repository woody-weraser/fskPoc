"""신규 프롬프트 — 메일 분류 + GENERAL 추출.

(FIXED 문서타입 추출 프롬프트는 ai/config.py 의 SYSTEM_PROMPTS 를 그대로 사용한다.)
"""

# 메일 종류 분류: 제목 + 본문 + 첨부 메타(파일명/타입)만 보고 분류 (OCR 텍스트 미사용 → 저렴)
EMAIL_CLASSIFIER_PROMPT = """
You classify a forwarded business email into exactly one category.

Categories:
- TRADE_DOCS: the email delivers or is about trade/shipping/customs documents
  (Bill of Lading, Air Waybill, Commercial Invoice, Packing List, Debit Note,
  Certificate of Origin, business license, customs clearance, shipment notice).
- TARIFF: about tariffs, HS codes, duty rates, customs valuation, tariff schedules.
- ORDER: purchase orders, order confirmations, requests for quotation (RFQ), proforma orders.
- GENERAL: anything else (greetings, general inquiries, scheduling, notices not fitting above).

You are given the subject, the body text, and a list of attachment filenames/types.
Decide the single best category from the email's overall intent.

For "reason", write 2-4 sentences IN KOREAN (한국어) explaining the decision in detail:
- 어떤 단서로 판단했는지 — 제목/본문의 구체적 표현, 첨부파일명·종류를 직접 인용할 것.
- 왜 그 카테고리이고 다른 카테고리가 아닌지(헷갈릴 수 있는 경우 간단히 배제 이유).
근거는 추측이 아니라 주어진 텍스트에 실제로 있는 내용에 기반할 것.

Respond ONLY with a JSON object, no other text. "email_type" is one of the codes; "reason" is Korean:
{"email_type": "<TRADE_DOCS|TARIFF|ORDER|GENERAL>", "reason": "<2-4문장 한국어 근거>"}
"""


# 본문 문서 분할: 본문 안에 여러 문서(서로 다른 타입 + 같은 타입 여러 건)가 인라인으로 있을 수 있음.
# 각 문서 인스턴스를 분리해 (타입코드, 해당 본문 텍스트)로 반환 → 이후 타입별 스키마로 개별 추출.
BODY_SEGMENT_PROMPT = """
You are given an email subject and body text.
The body may contain ZERO, ONE, or MULTIPLE business/trade documents written INLINE — possibly
several of the SAME type (e.g., three separate Bills of Lading in separate paragraphs) and/or
different types mixed together.

Split the body into distinct document INSTANCES. Return ONE entry per instance.

Type codes: BL, AWB, CI, PL, DN, CO, ORDER, TARIFF, OTHER.
Rules:
- One entry per document instance. Three separate B/Ls → three entries, each doc_type "BL".
- "text" MUST be the verbatim portion of the body belonging to that document (copy it; do NOT summarize or shorten).
- Use the type whose substantive fields actually appear in that segment.
- If the body is just a short cover note / greeting with no structured document content,
  return a single entry: doc_type "OTHER" with the whole body as "text".

Respond ONLY with a JSON object, no other text:
{"documents": [{"doc_type": "BL", "text": "..."}, {"doc_type": "BL", "text": "..."}]}
"""


# GENERAL 추출: 타겟 스키마가 없는 메일/문서에서 범용 핵심정보 추출
GENERAL_EXTRACTION_PROMPT = """
You extract key information from business email/document text into a fixed JSON shape.
The text may be an email body or OCR-extracted document text (with x/y position hints).

Extract whatever is present; use null (or empty list) when a field is absent. Do NOT invent values.

LANGUAGE: write the narrative fields — `doc_or_email_kind`, `summary`, each `action_items` entry,
and the `label` of dates/amounts — IN KOREAN (한국어). Keep proper nouns, company names, person names,
numbers, codes, currencies, and dates verbatim as they appear (do NOT translate or localize identifiers).

Respond ONLY with a JSON object in EXACTLY this shape, no other text:
{
  "doc_or_email_kind": "<무엇인지 짧은 한국어 라벨>",
  "sender":    {"name": null, "org": null, "email": null},
  "recipient": {"name": null, "org": null, "email": null},
  "dates":     [{"label": "<한국어 라벨>", "value": ""}],
  "reference_numbers": [],
  "amounts":   [{"label": "<한국어 라벨>", "currency": "", "value": ""}],
  "items":     [{"description": "", "quantity": "", "unit": "", "unit_price": "", "amount": ""}],
  "summary":   "<1~3문장 한국어 요약>",
  "action_items": ["<한국어 조치사항>"],
  "_confidence": {}
}
"""
