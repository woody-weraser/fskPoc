"""`.msg`(Outlook) 파일/디렉터리 인제스트. FSK 실제 샘플이 .msg 라서 필요."""
import os
import glob
import logging
from .base import MailSource

logger = logging.getLogger(__name__)


class MsgSource(MailSource):
    name = "msg"

    def __init__(self, path, recursive=True):
        self.path = path
        self.recursive = recursive

    def _paths(self):
        if os.path.isdir(self.path):
            pat = os.path.join(self.path, "**", "*.msg") if self.recursive else os.path.join(self.path, "*.msg")
            return sorted(glob.glob(pat, recursive=self.recursive))
        return [self.path]

    def fetch(self):
        for p in self._paths():
            try:
                with open(p, "rb") as f:
                    yield f.read()
            except OSError as e:
                logger.error(f".msg 읽기 실패 {p}: {e}")
