"""IMAP 폴링 어댑터. 접속정보는 settings(env)에서. 미처리(UNSEEN) 메일만 가져온다.

기능 완성 — IMAP 메일박스만 주어지면 동작. (env: IMAP_HOST/PORT/USER/PASSWORD/MAILBOX)
"""
import imaplib
import logging
from .base import MailSource

logger = logging.getLogger(__name__)


class ImapSource(MailSource):
    name = "imap"

    def __init__(self, settings, search="UNSEEN", mark_seen=True):
        self.s = settings
        self.search = search
        self.mark_seen = mark_seen

    def fetch(self):
        if not (self.s.imap_host and self.s.imap_user and self.s.imap_password):
            raise RuntimeError("IMAP 접속정보 미설정 (IMAP_HOST/USER/PASSWORD 환경변수 필요)")

        cls = imaplib.IMAP4_SSL if self.s.imap_use_ssl else imaplib.IMAP4
        conn = cls(self.s.imap_host, self.s.imap_port)
        try:
            conn.login(self.s.imap_user, self.s.imap_password)
            conn.select(self.s.imap_mailbox)
            typ, data = conn.search(None, self.search)
            if typ != "OK":
                logger.warning(f"IMAP search 실패: {typ}")
                return
            for num in data[0].split():
                typ, msg_data = conn.fetch(num, "(RFC822)")
                if typ != "OK" or not msg_data or not msg_data[0]:
                    continue
                raw = msg_data[0][1]
                if self.mark_seen:
                    conn.store(num, "+FLAGS", "\\Seen")
                yield raw
        finally:
            try:
                conn.close()
            except Exception:
                pass
            try:
                conn.logout()
            except Exception:
                pass
