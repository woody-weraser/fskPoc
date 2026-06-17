# FSK Mail Analyzer (POC)

FSK가 특정 메일을 우리 메일박스로 포워딩하면 → 제목·본문·첨부를 읽어 **메일 종류를 분류**하고,
첨부를 **OCR 파싱**해 **구조화 JSON**으로 만들어 **웹 화면에서 확인**하는 POC.

OCR/추출 코어는 사내 `remaster_analyzer`(v1)에서 핵심만 이식했고, 그 앞단(메일 수신·파싱·분류)과
뒷단(저장·조회 UI)을 새로 붙였다.

## 구조 (ai / be / fe)

```
fskMailAnalyzer/
├── ai/      분석 코어 (importable)
│   ├── ocr/        Textract/Vision OCR + PDF/엑셀/XML (remaster 이식)
│   ├── classify/   email_classifier(신규) + doc_classifier
│   ├── extract/    llm_handler(멀티프로바이더) + schemas(FIXED/GENERAL) + prompts
│   ├── docx/        docx 텍스트 추출
│   ├── cost/        토큰→USD
│   └── analyzer.py  공개 API: build_analyzer(cfg) / Analyzer.analyze(email)
├── be/      FastAPI 백엔드
│   ├── ingestion/  email_parser + 수신 어댑터 3종(eml / imap / gmail)
│   ├── storage/    SQLite (emails / attachments / results)
│   ├── pipeline.py  파싱→분석→저장
│   ├── app.py       REST API + 정적 FE 서빙
│   └── poller.py    독립 폴러 루프
├── fe/      정적 UI (무빌드 HTML+JS) — 수동 테스트 / 처리 내역 2페이지
├── samples/ 합성 .eml 픽스처 (테스트용)
└── tests/   make_samples / test_parser / test_e2e
```

## 동작 흐름

```
메일(.eml / IMAP / Gmail)
  → 파싱(포워딩 언랩 · 중첩 .eml · 첨부 타입 감지)
  → ① 메일 종류 분류  (TRADE_DOCS / TARIFF / ORDER / GENERAL)
  → ② 본문 GENERAL 추출
  → ③ 첨부별: OCR(Textract/Vision) → 문서타입 분류 → FIXED(BL/AWB/CIPL/DN) | GENERAL 추출
  → 토큰·비용 집계 → SQLite 저장 → 화면 확인
```
- 타겟 무역서류는 **고정 스키마**(remaster의 EXPECTED_KEYS/SYSTEM_PROMPTS), 그 외는 **범용 스키마**.
- 어떤 경로도 reject하지 않음(원본의 UnknownDocumentTypeError → GENERAL 라우팅).

## 설치 & 실행

```bash
cd fskMailAnalyzer
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # 값 채우기 (AWS / LLM 키 등)

# 서버 실행
uvicorn be.app:app --reload --port 8000
# → http://localhost:8000/ui/  (수동 테스트)
# → http://localhost:8000/ui/history.html  (처리 내역)
```

키를 채우지 않아도 서버는 뜨고 화면도 동작하지만, OCR/LLM 추출은 비활성(키 필요).

## 메일 수신

- **테스트**: `samples/*.eml` 인제스트 — 화면의 "폴링 실행(.eml)" 또는 `python -m be.poller eml --once`.
- **라이브(IMAP)**: `.env`에 `IMAP_*` 채우고 `python -m be.poller imap` (상시 폴링).
- **라이브(Gmail)**: `.env`에 `GMAIL_*` 채우고 `python -m be.poller gmail` (`pip install google-api-python-client google-auth-oauthlib` 필요).

세 어댑터 모두 기능은 완성 — 접속정보(env)만 채우면 동일 파이프라인으로 동작.

## 검증

```bash
python tests/make_samples.py   # 합성 .eml 6종 생성
python tests/test_parser.py    # 파서(포워딩/중첩/타입/본문only) 검증
python tests/test_e2e.py       # 폴링→저장→API→정적서빙 E2E (키 없이 플러밍 검증)
```

> **키가 있어야 검증되는 것**: 실제 OCR(Textract/Vision)·LLM 추출 품질. `.env`에 AWS+LLM 키를 채운 뒤
> `/ui/`에서 샘플 PDF를 첨부해 분석하거나 `python -m be.poller eml --once`로 확인.

## 보안 주의

- 원본 `remaster_analyzer/config.py`에 하드코딩돼 있던 키(AWS·LLM 19개)와 GCP json은 **이식하지 않았고**,
  전부 `.env`/마운트로 외부화했다. 해당 키들은 노출된 상태이므로 **로테이션 권고**.
- FSK 실제 메일/문서는 커밋 금지(`samples/`의 .eml은 합성 픽스처라 예외).
