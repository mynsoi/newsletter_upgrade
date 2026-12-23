"""claude CLI(claude -p)를 부를 때 같이 쓰는 것 (2026-12-23).

작업실의 Claude 단계(초안·제목 후보·진행자)는 이 PC에 로그인한 Claude 계정(구독)으로 돈다 — 크레딧을 쓰지 않는다.
그런데 claude CLI는 환경변수 ANTHROPIC_API_KEY가 있으면 로그인보다 그 키(API 크레딧)를 먼저 쓴다. 이 PC는
2026-10-21부터 Windows 사용자 환경변수에 키가 있어(독자 추천 질문·위키 --api용) 초안이 크레딧으로 돌았고, 크레딧이 떨어지자
"Credit balance is too low" 한 줄이 초안으로 저장돼 다음 과정이 그 오류 문장을 원고로 받았다(2026-12-23).

  env()      claude를 띄울 환경 — ANTHROPIC_API_KEY·ANTHROPIC_BASE_URL을 뺀다(키를 쓰는 다른 기능은 그대로)
  hint(text) claude가 낸 오류 문장 → 화면에 보일 안내 한 줄(모르는 오류면 빈 문자열)
"""
import os
import re

DROP = ("ANTHROPIC_API_KEY", "ANTHROPIC_BASE_URL")


def env():
    return {k: v for k, v in os.environ.items() if k not in DROP}


def hint(text):
    t = text or ""
    if re.search(r"credit balance is too low", t, re.I):
        return "Claude가 API 크레딧으로 돌았습니다(로그인 대신 API 키) — 작업실 서버를 다시 띄워 주세요"
    if re.search(r"oauth|authenticat|not logged in|/login|invalid api key", t, re.I):
        return "Claude 로그인이 풀렸습니다 — 작업실 PC 터미널에서 claude를 실행해 /login으로 다시 로그인한 뒤 다시 실행해 주세요"
    if re.search(r"usage limit|rate limit|limit reached|resets", t, re.I):
        return "Claude 사용 한도에 걸렸습니다 — 풀린 뒤 다시 실행해 주세요"
    return ""
