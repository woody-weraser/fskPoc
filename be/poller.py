"""독립 폴러 루프. 사용: python -m be.poller [eml|imap|gmail]

메일박스가 준비되면 env 채우고 `python -m be.poller imap` 로 상시 폴링.
(메일박스 없을 땐 eml 로 samples 디렉터리 인제스트 테스트)
"""
import sys
import asyncio
import logging

from ai.analyzer import build_analyzer
from .settings import settings
from .storage.repository import Repository
from .pipeline import Pipeline
from .ingestion.eml_source import EmlSource
from .ingestion.msg_source import MsgSource
from .ingestion.imap_source import ImapSource
from .ingestion.gmail_source import GmailSource

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def _make_source(name):
    if name == "eml":
        return EmlSource(settings.samples_dir)
    if name == "msg":
        return MsgSource(settings.samples_dir)
    if name == "imap":
        return ImapSource(settings)
    if name == "gmail":
        return GmailSource(settings)
    raise SystemExit(f"알 수 없는 source: {name} (eml|imap|gmail)")


async def main():
    source_name = sys.argv[1] if len(sys.argv) > 1 else "eml"
    once = "--once" in sys.argv
    pipeline = Pipeline(build_analyzer(settings.ai_config()), Repository(settings.db_path))

    while True:
        src = _make_source(source_name)
        try:
            count = await pipeline.poll(src, persist=True)
            logger.info(f"[{source_name}] {count}건 처리")
        except Exception as e:
            logger.error(f"폴링 오류: {e}")
        if once:
            break
        await asyncio.sleep(settings.poll_interval_sec)


if __name__ == "__main__":
    asyncio.run(main())
