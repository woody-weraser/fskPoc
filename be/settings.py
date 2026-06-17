"""환경변수 기반 설정 (pydantic-settings). 시크릿·접속정보는 전부 여기서 .env 로 주입.

접속정보(메일박스/키)는 코드에 두지 않고 env 로만 받는다 → 운영 시 .env 만 채우면 동작.
"""
from typing import Optional
from pydantic_settings import BaseSettings, SettingsConfigDict


def _split(s: Optional[str]):
    if not s:
        return []
    return [x.strip() for x in s.split(",") if x.strip()]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # ── AWS Textract ──
    aws_access_key_id: Optional[str] = None
    aws_secret_access_key: Optional[str] = None
    aws_region: str = "us-east-1"

    # ── Google Vision (선택) ──
    google_application_credentials: Optional[str] = None  # 서비스계정 json 경로
    enable_vision: bool = True

    # ── LLM 키 (콤마구분 다중키 지원) ──
    anthropic_api_keys: Optional[str] = None
    openai_api_keys: Optional[str] = None
    gemini_api_key: Optional[str] = None
    groq_api_key: Optional[str] = None
    openrouter_api_keys: Optional[str] = None

    # ── IMAP 폴링 ──
    imap_host: Optional[str] = None
    imap_port: int = 993
    imap_user: Optional[str] = None
    imap_password: Optional[str] = None
    imap_mailbox: str = "INBOX"
    imap_use_ssl: bool = True

    # ── Gmail API ──
    gmail_credentials_path: Optional[str] = None   # OAuth client 또는 서비스계정 json
    gmail_token_path: Optional[str] = None          # OAuth 토큰 캐시 경로
    gmail_user: str = "me"
    gmail_query: str = "is:unread"

    # ── 저장/기타 ──
    db_path: str = "fsk.db"
    samples_dir: str = "samples"
    poll_interval_sec: int = 60

    def ai_config(self) -> dict:
        cfg: dict = {}
        if self.aws_access_key_id and self.aws_secret_access_key:
            cfg["aws_config"] = {
                "aws_access_key_id": self.aws_access_key_id,
                "aws_secret_access_key": self.aws_secret_access_key,
                "region_name": self.aws_region,
            }
        if self.enable_vision and self.google_application_credentials:
            cfg["google_vision_config"] = {
                "enabled": True,
                "credentials_path": self.google_application_credentials,
            }
        if self.anthropic_api_keys:
            cfg["claude_api_keys"] = _split(self.anthropic_api_keys)
        if self.openai_api_keys:
            cfg["openai_api_keys"] = _split(self.openai_api_keys)
        if self.gemini_api_key:
            cfg["gemini_api_key"] = self.gemini_api_key
        if self.groq_api_key:
            cfg["groq_api_key"] = self.groq_api_key
        if self.openrouter_api_keys:
            cfg["openrouter_api_keys"] = _split(self.openrouter_api_keys)
        return cfg


settings = Settings()
