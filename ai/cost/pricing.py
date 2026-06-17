"""토큰 → USD 비용 추정.

단가는 백만 토큰당 (input, output) USD.
- Claude(claude-haiku-4-5)는 공식 단가($1.00 / $5.00) 사용 — 확정값.
- 비-Claude 모델은 POC 추정치이며 운영 전 확정 필요. 환경변수로 덮어쓸 수 있다.
"""
import os
import logging

logger = logging.getLogger(__name__)

# {model_name: (input_usd_per_1M, output_usd_per_1M)}
PRICING = {
    # ── 현재 사용 모델 ──
    "gemini-3.1-flash-lite": (0.10, 0.40),   # Google (추정 — flash-lite 저가형, 확정 필요)
    # ── 참고/폴백 후보 ──
    "claude-haiku-4-5": (1.00, 5.00),        # Claude (공식 $1.00/$5.00)
    "gpt-4.1": (2.00, 8.00),                 # OpenAI (추정)
    "gemini-3-flash-preview": (0.30, 2.50),  # Google (추정)
    "openai/gpt-oss-120b": (0.15, 0.60),     # Groq (추정)
    "z-ai/glm-5": (0.60, 2.20),              # OpenRouter (추정)
}


def _load_overrides():
    """FSK_PRICING_OVERRIDES='model:in,out;model2:in,out' 형태 env 로 단가 덮어쓰기."""
    raw = os.environ.get("FSK_PRICING_OVERRIDES", "").strip()
    if not raw:
        return
    for part in raw.split(";"):
        part = part.strip()
        if not part or ":" not in part:
            continue
        model, vals = part.split(":", 1)
        try:
            i, o = (float(x) for x in vals.split(","))
            PRICING[model.strip()] = (i, o)
        except ValueError:
            logger.warning(f"단가 override 파싱 실패: {part}")


_load_overrides()


def estimate_cost(model_name, input_tokens, output_tokens):
    """(model_name, in_tok, out_tok) → USD. 미등록 모델은 0.0 + 경고."""
    if not model_name or model_name not in PRICING:
        if model_name:
            logger.warning(f"단가 미등록 모델: {model_name} → 비용 0 처리")
        return 0.0
    in_rate, out_rate = PRICING[model_name]
    return (input_tokens or 0) / 1_000_000 * in_rate + (output_tokens or 0) / 1_000_000 * out_rate
