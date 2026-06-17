"""`.eml` 파일/디렉터리 인제스트 (테스트 주경로). 라이브 메일박스 없이 파이프라인 검증용."""
import os
import glob
import logging
from .base import MailSource

logger = logging.getLogger(__name__)


class EmlSource(MailSource):
    name = "eml"

    def __init__(self, path):
        """path: .eml 파일 경로, 또는 .eml 들이 들어있는 디렉터리."""
        self.path = path

    def _paths(self):
        if os.path.isdir(self.path):
            return sorted(glob.glob(os.path.join(self.path, "*.eml")))
        return [self.path]

    def fetch(self):
        for p in self._paths():
            try:
                with open(p, "rb") as f:
                    yield f.read()
            except OSError as e:
                logger.error(f".eml 읽기 실패 {p}: {e}")
