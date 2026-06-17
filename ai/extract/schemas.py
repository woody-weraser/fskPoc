"""스키마 정의 — FIXED(타입별 고정) + GENERAL(범용) + 메일 분류 택소노미.

FIXED 스키마/프롬프트는 원본 remaster_analyzer 의 EXPECTED_KEYS / SYSTEM_PROMPTS 를 재사용한다.
"""
from ..config import EXPECTED_KEYS, SYSTEM_PROMPTS

# determine_doc_type 가 낼 수 있는 라벨: BL/AWB/CI/PL/DN/CO/BC/GENERAL
# 이 중 고정 스키마(EXPECTED_KEYS + SYSTEM_PROMPTS)가 있는 타입만 FIXED 로 처리.
# CI/PL 은 CIPL 로 합쳐진다. CO/BC 는 POC 에선 스키마가 없으므로 GENERAL 로 라우팅.

FIXED_DOC_TYPES = set(EXPECTED_KEYS.keys())   # {"BL", "AWB", "CIPL", "DN"}


def normalize_doc_type(doc_type: str) -> str:
    if doc_type in ("CI", "PL"):
        return "CIPL"
    return doc_type


def fixed_spec(doc_type: str):
    """주어진 doc_type 에 대한 (normalized_type, valid_keys, system_prompt) 반환.
    고정 스키마가 없으면(GENERAL/CO/BC 등) None 반환."""
    norm = normalize_doc_type(doc_type or "")
    if norm in FIXED_DOC_TYPES and norm in SYSTEM_PROMPTS:
        return norm, set(EXPECTED_KEYS[norm]), SYSTEM_PROMPTS[norm]
    return None


# ── 메일 분류 택소노미 ──
EMAIL_TYPES = ["TRADE_DOCS", "TARIFF", "ORDER", "GENERAL"]

# ── GENERAL 추출 스키마 필드(프롬프트/UI 참고용; 추출은 스키마 비고정으로 동작) ──
GENERAL_SCHEMA_FIELDS = [
    "doc_or_email_kind",
    "sender",            # {name, org, email}
    "recipient",         # {name, org, email}
    "dates",             # [{label, value}]
    "reference_numbers", # [str]
    "amounts",           # [{label, currency, value}]
    "items",             # [{description, quantity, unit, unit_price, amount}]
    "summary",
    "action_items",      # [str]
]
