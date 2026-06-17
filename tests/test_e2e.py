"""구조적 E2E — FastAPI TestClient 로 폴링→저장→조회→정적서빙 플러밍 검증.

LLM/OCR 자격증명 없이 실행되므로 추출 결과는 비지만, 파싱·저장·API·집계 전 구간이 동작함을 확인한다.
(.env 에 키를 채우면 동일 경로로 OCR+LLM 실제 추출이 수행된다.)
"""
import os
import sys

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(PROJECT_ROOT)
sys.path.insert(0, PROJECT_ROOT)

# 격리된 임시 DB 사용 (env 는 settings 인스턴스화 전에 설정)
os.environ["DB_PATH"] = os.path.join(os.environ.get("CLAUDE_JOB_DIR", "/tmp"), "tmp", "e2e.db")
os.makedirs(os.path.dirname(os.environ["DB_PATH"]), exist_ok=True)
if os.path.exists(os.environ["DB_PATH"]):
    os.remove(os.environ["DB_PATH"])
os.environ["SAMPLES_DIR"] = "samples"

from fastapi.testclient import TestClient
from be.app import app


def main():
    ok = True
    with TestClient(app) as c:
        cfg = c.get("/api/config").json()
        print("config:", cfg)

        poll = c.post("/api/poll", data={"source": "eml"}).json()
        print("poll:", poll)
        ok &= poll.get("processed") == 6

        emails = c.get("/api/emails").json()
        print(f"emails: {len(emails)}")
        ok &= len(emails) == 6
        for e in emails:
            print(f"  #{e['id']} type={e['email_type']} atts={e['attachment_count']} "
                  f"status={e['status']} cost=${e['est_cost_usd']:.4f} subj={e['subject'][:40]}")

        # 상세 — 첨부/결과 구조 확인
        first = emails[-1]  # 가장 먼저 처리된(01_bl_pdf)
        detail = c.get(f"/api/emails/{first['id']}").json()
        print("detail keys:", list(detail.keys()),
              "| attachments:", len(detail["attachments"]), "| results:", len(detail["results"]))
        ok &= "email" in detail and "attachments" in detail and "results" in detail

        # 수동 분석 엔드포인트
        r = c.post("/api/analyze", data={"subject": "Tariff question", "body": "duty rate for HS 7306?", "persist": "false"})
        print("analyze status:", r.status_code, "| email_type:", r.json()["result"]["email_type"])
        ok &= r.status_code == 200

        # 정적 FE
        ui = c.get("/ui/")
        ok &= ui.status_code == 200 and "FSK Mail Analyzer" in ui.text
        print("static /ui/:", ui.status_code, "(index.html served)" if "FSK Mail Analyzer" in ui.text else "(MISSING)")

    print("\n=== E2E PASS ===" if ok else "\n=== E2E FAIL ===")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
