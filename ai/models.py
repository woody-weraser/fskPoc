"""ai 와 be 가 공유하는 데이터 모델."""
from dataclasses import dataclass, field, asdict
from typing import Optional


@dataclass
class Attachment:
    filename: str
    content_type: str
    file_type: str          # pdf | image | xlsx | docx | other
    data: bytes
    size_bytes: int


@dataclass
class ParsedEmail:
    message_id: str
    from_addr: str
    to_addr: str
    subject: str
    sent_at: Optional[str]          # ISO8601 또는 원본 Date 헤더
    body_text: str
    attachments: list               # list[Attachment]
    source: str                     # eml | imap | gmail
    raw_size: int = 0


@dataclass
class ExtractionResult:
    schema_kind: str                # FIXED | GENERAL
    doc_type_or_email_type: Optional[str]
    extracted_json: dict
    confidence: Optional[dict] = None
    llm_provider: Optional[str] = None
    model_name: Optional[str] = None
    input_tokens: int = 0
    output_tokens: int = 0
    est_cost_usd: float = 0.0

    def to_dict(self):
        return asdict(self)


@dataclass
class AttachmentResult:
    filename: str
    content_type: str
    file_type: str
    size_bytes: int
    status: str                     # ok | unsupported | error
    doc_type: Optional[str] = None
    ocr_engine: Optional[str] = None
    extraction: Optional[ExtractionResult] = None
    error: Optional[str] = None
    input_tokens: int = 0
    output_tokens: int = 0
    est_cost_usd: float = 0.0
    ocr_pages: list = field(default_factory=list)   # [{page,width,height}]
    ocr_boxes: list = field(default_factory=list)   # [{page,x0,y0,x1,y1,text}]


@dataclass
class EmailResult:
    email_type: str                                    # FSK 타입 한글명
    email_type_code: Optional[str] = None              # FSK 타입 코드
    email_type_reason: Optional[str] = None
    fsk_result: Optional[ExtractionResult] = None      # FSK 타입별 키 추출(메일 단위)
    body_results: list = field(default_factory=list)   # list[ExtractionResult] — 본문 다중문서(병행)
    attachments: list = field(default_factory=list)   # list[AttachmentResult]
    total_input_tokens: int = 0
    total_output_tokens: int = 0
    est_cost_usd: float = 0.0
    classifier_model: Optional[str] = None
