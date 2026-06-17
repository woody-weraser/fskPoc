"""FastAPI 백엔드 — REST API + 정적 FE 서빙.

라우트:
  GET  /                      → /ui/ 로 리다이렉트
  GET  /ui/                   → 수동 테스트 페이지 (정적)
  GET  /ui/history.html       → 처리 내역 페이지 (정적)
  GET  /api/config            → 구성 상태(프로바이더/OCR/소스)
  POST /api/analyze           → 제목+본문+첨부 분석 (multipart)
  POST /api/poll              → 메일 소스 폴링 처리 (eml|imap|gmail)
  GET  /api/emails            → 처리 내역 목록
  GET  /api/emails/{id}       → 상세
"""
import os
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.responses import RedirectResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from ai.analyzer import build_analyzer
from .settings import settings
from .storage.repository import Repository
from .pipeline import Pipeline, result_to_dict
from .ingestion.eml_source import EmlSource
from .ingestion.msg_source import MsgSource
from .ingestion.imap_source import ImapSource
from .ingestion.gmail_source import GmailSource

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FE_DIR = os.path.join(PROJECT_ROOT, "fe")

state = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    cfg = settings.ai_config()
    state["analyzer"] = build_analyzer(cfg)
    state["repository"] = Repository(settings.db_path)
    state["pipeline"] = Pipeline(state["analyzer"], state["repository"])
    state["config_summary"] = {
        "ocr_enabled": "aws_config" in cfg,
        "vision_enabled": "google_vision_config" in cfg,
        "llm_providers": [n for n, _ in state["analyzer"].extractor.llm.providers],
        "samples_dir": settings.samples_dir,
        "db_path": settings.db_path,
    }
    logger.info(f"구성: {state['config_summary']}")
    yield


app = FastAPI(title="FSK Mail Analyzer (POC)", lifespan=lifespan)


@app.get("/")
async def root():
    return RedirectResponse(url="/ui/")


@app.get("/api/config")
async def api_config():
    return state.get("config_summary", {})


@app.post("/api/analyze")
async def api_analyze(
    subject: str = Form(""),
    body: str = Form(""),
    persist: bool = Form(False),
    file: UploadFile = File(None),
):
    pipeline: Pipeline = state["pipeline"]
    fname, fbytes = None, None
    if file is not None:
        fname = file.filename
        fbytes = await file.read()

    parsed = pipeline.build_manual_email(subject, body, fname, fbytes)
    email_id, result = await pipeline.process_parsed(parsed, persist=persist)
    payload = result_to_dict(parsed, result)
    payload["email_id"] = email_id
    return JSONResponse(payload)


@app.post("/api/poll")
async def api_poll(source: str = Form("eml"), path: str = Form(None)):
    pipeline: Pipeline = state["pipeline"]
    if source == "eml":
        src = EmlSource(path or settings.samples_dir)
    elif source == "msg":
        src = MsgSource(path or settings.samples_dir)
    elif source == "imap":
        src = ImapSource(settings)
    elif source == "gmail":
        src = GmailSource(settings)
    else:
        raise HTTPException(400, f"알 수 없는 source: {source}")
    try:
        count = await pipeline.poll(src, persist=True)
    except Exception as e:
        raise HTTPException(500, f"폴링 실패: {e}")
    return {"source": source, "processed": count}


@app.get("/api/emails")
async def api_emails():
    return state["repository"].list_emails()


@app.get("/api/emails/{email_id}")
async def api_email_detail(email_id: int):
    detail = state["repository"].get_email_detail(email_id)
    if not detail:
        raise HTTPException(404, "not found")
    return detail


_EXT_MEDIA = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
              ".tif": "image/tiff", ".tiff": "image/tiff", ".gif": "image/gif", ".bmp": "image/bmp"}


@app.get("/api/attachments/{attachment_id}/raw")
async def api_attachment_raw(attachment_id: int):
    row = state["repository"].get_attachment_raw(attachment_id)
    if not row:
        raise HTTPException(404, "attachment data 없음")
    data, content_type, file_type, filename = row
    # 인라인 미리보기용 media_type 결정
    if file_type == "pdf":
        media = "application/pdf"
    elif file_type == "image":
        media = content_type if (content_type or "").startswith("image/") else None
        if not media:
            name = (filename or "").lower()
            ext = name[name.rfind("."):] if "." in name else ""
            media = _EXT_MEDIA.get(ext, "application/octet-stream")
    else:
        media = content_type or "application/octet-stream"
    return Response(content=data, media_type=media,
                    headers={"Content-Disposition": f'inline; filename="{filename or "attachment"}"'})


@app.get("/api/attachments/{attachment_id}/page/{page_no}")
async def api_attachment_page(attachment_id: int, page_no: int):
    """PDF 첨부의 page_no(0-base) 페이지를 PNG로 렌더 (오버레이용)."""
    row = state["repository"].get_attachment_raw(attachment_id)
    if not row:
        raise HTTPException(404, "attachment data 없음")
    data, _ct, file_type, _fn = row
    if file_type != "pdf":
        raise HTTPException(400, "PDF 첨부만 페이지 렌더 지원")
    import fitz
    try:
        doc = fitz.open(stream=data, filetype="pdf")
        if page_no < 0 or page_no >= len(doc):
            raise HTTPException(404, "page 범위 초과")
        pix = doc[page_no].get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
        png = pix.tobytes("png")
        doc.close()
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(500, f"페이지 렌더 실패: {e}")
    return Response(content=png, media_type="image/png",
                    headers={"Cache-Control": "max-age=3600"})


# 정적 FE (있을 때만 마운트; index.html 자동 서빙)
if os.path.isdir(FE_DIR):
    app.mount("/ui", StaticFiles(directory=FE_DIR, html=True), name="ui")
