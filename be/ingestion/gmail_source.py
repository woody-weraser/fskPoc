"""Gmail API 어댑터. 접속정보는 settings(env). google-api-python-client 필요(지연 import).

기능 완성 — credentials + 메일주소만 채우면 동작:
  GMAIL_CREDENTIALS_PATH (OAuth client 또는 서비스계정 json)
  GMAIL_TOKEN_PATH       (OAuth 토큰 캐시)
  GMAIL_USER / GMAIL_QUERY
"""
import os
import base64
import logging
from .base import MailSource

logger = logging.getLogger(__name__)

SCOPES = ["https://www.googleapis.com/auth/gmail.modify"]


class GmailSource(MailSource):
    name = "gmail"

    def __init__(self, settings, mark_read=True):
        self.s = settings
        self.mark_read = mark_read

    def _service(self):
        try:
            from googleapiclient.discovery import build
            from google.oauth2.credentials import Credentials
            from google_auth_oauthlib.flow import InstalledAppFlow
            from google.auth.transport.requests import Request
        except ImportError as e:
            raise RuntimeError(
                "Gmail 연동에는 google-api-python-client / google-auth-oauthlib 설치 필요"
            ) from e

        if not self.s.gmail_credentials_path:
            raise RuntimeError("GMAIL_CREDENTIALS_PATH 미설정")

        creds = None
        token_path = self.s.gmail_token_path
        if token_path and os.path.exists(token_path):
            creds = Credentials.from_authorized_user_file(token_path, SCOPES)
        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
            else:
                flow = InstalledAppFlow.from_client_secrets_file(self.s.gmail_credentials_path, SCOPES)
                creds = flow.run_local_server(port=0)
            if token_path:
                with open(token_path, "w") as f:
                    f.write(creds.to_json())
        return build("gmail", "v1", credentials=creds)

    def fetch(self):
        service = self._service()
        user = self.s.gmail_user
        resp = service.users().messages().list(userId=user, q=self.s.gmail_query).execute()
        for m in resp.get("messages", []):
            msg = service.users().messages().get(userId=user, id=m["id"], format="raw").execute()
            raw = base64.urlsafe_b64decode(msg["raw"].encode("utf-8"))
            if self.mark_read:
                service.users().messages().modify(
                    userId=user, id=m["id"], body={"removeLabelIds": ["UNREAD"]}
                ).execute()
            yield raw
