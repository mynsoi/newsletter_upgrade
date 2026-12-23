"""칼럼 작업실 서버 — app/dist 화면을 내주고, 화면의 버튼을 기존 명령(column_pipeline·my_topic·wiki·image_candidates·publish·collect 등)에 잇는다.

사용: python3 scripts/studio_server.py [포트=8771]
- 비밀번호 없음(멘토 결정 2026-10-09). 파이프라인 로직은 여기서 다시 짜지 않고 명령을 백그라운드로 돌리기만 한다.
- 작업 기록: runs/studio/jobs.json · logs/<작업>.log · chat/<글>.jsonl(진행자 대화) · thumbs/(그림 축소본)
"""
import base64
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from datetime import date
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse

RESTART_CODE = 75  # 서버가 "코드가 바뀌었으니 다시 띄워 달라"며 끝날 때의 종료 코드


def supervise():
    """지킴이(2026-11-20) — 진짜 서버를 자식 프로세스로 띄우고, 자식이 RESTART_CODE로 끝나면 다시 띄운다.
    받아 온 서버 코드(scripts/)는 이미 떠 있는 파이썬에는 적용되지 않아, 그전엔 사람이 서버를 껐다 켜야 했다
    (꺼져 있던 PC는 두 번 — 처음 켤 때 받아 오고, 다시 켜야 새 코드로 돈다). 지킴이는 이 파일의 맨 위만 읽고
    작업실 모듈을 하나도 싣지 않으므로 코드가 바뀌어도 그대로 두면 된다. 끄기: STUDIO_NO_RESTART=1"""
    cmd = [sys.executable, *sys.orig_argv[1:]]
    env = {**os.environ, "STUDIO_CHILD": "1"}
    recent = []
    while True:
        try:
            rc = subprocess.call(cmd, env=env)
        except KeyboardInterrupt:
            sys.exit(0)
        if rc != RESTART_CODE:
            sys.exit(rc)
        recent = [t for t in recent if time.time() - t < 600] + [time.time()]
        if len(recent) > 5:  # 다시 시작이 되풀이되면 멈춘다(있어서는 안 되는 일 — 창을 닫지 않고 알린다)
            sys.exit("작업실이 10분 사이 여섯 번 다시 시작했습니다 — 멈춥니다. 다시 실행해 보고, 되풀이되면 STUDIO_NO_RESTART=1로 띄우세요.")
        print("작업실을 새 코드로 다시 띄웁니다…", flush=True)


if __name__ == "__main__" and os.environ.get("STUDIO_CHILD") != "1" and os.environ.get("STUDIO_NO_RESTART") != "1":
    supervise()

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import wiki as W  # 주제 위키(2026-10-10 채택) — 넣은 원문·남은 원문 계산을 같이 쓴다
import internal_ctx as IC  # 회사 맥락(2026-10-23) — 글에 딸린 사내 자료 대목
import astra_limit as AL  # astra 사용 한도 안내(2026-11-24)
import claude_cli as CC  # claude -p를 로그인 계정으로(API 키 빼기, 2026-12-23)
import share as SH  # 글 공유(2026-10-26) — 글이 바뀌면 운영 브랜치에 올리고 주기적으로 받는다, 작업 중 표시
import my_topic as MT  # 내 주제로 쓰기 — 대화 차례(turns)를 같이 읽는다
import reader_stats as RS  # 발행 사이트의 조회수·좋아요(2026-11-20) — 발행 탭이 읽는다
from wiki import TARGETS  # 대상 독자 이름 — 임원급·팀장급·시니어급·주니어급·전 직원(2026-10-24)

DIST = ROOT / "app" / "dist"
SRC = ROOT / "sources"
STUDIO = ROOT / "runs" / "studio"
PY = [sys.executable, "-X", "utf8", "-I", "-u"]  # -u: 출력을 바로 작업 로그로(화면에서 진행이 보이게)
# -X utf8: Windows 기본 인코딩(cp949)으로는 한글 지시문·로그가 깨지거나 이모지에서 멈춘다 — 리눅스는 그대로
PIPE = PY + ["scripts/column_pipeline.py"]
for d in ("logs", "chat", "thumbs"):
    (STUDIO / d).mkdir(parents=True, exist_ok=True)

JOBS = {}
LOCK = threading.Lock()
# 6시간마다 저절로 도는 작업 — 기록 한 줄은 적되 그 한 줄만을 위한 커밋은 만들지 않는다(2026-11-20: 최근 2주 커밋의 23%가
# '작업 기록: db-sync 완료' 같은 줄이었고, 그 사이 다른 PC의 올리기가 거절되곤 했다). 적힌 줄은 다음 글 커밋에 함께 실려 간다.
QUIET_KINDS = {"collect", "db-sync"}
JOBS_FILE = STUDIO / "jobs.json"
if JOBS_FILE.exists():
    for j in json.loads(JOBS_FILE.read_text(encoding="utf-8")):
        if j["status"] == "running":
            j["status"] = "lost"  # 서버가 다시 뜨기 전에 돌던 작업
        JOBS[j["id"]] = j


def save_jobs():
    with LOCK:
        rows = sorted(JOBS.values(), key=lambda j: j["started"])[-300:]
    JOBS_FILE.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")


# 작업 시간 상한(분) — 외부 호출(Claude·astra·aside)이 응답 없이 멈추면 작업이 끝없이 '실행 중'으로 남아 같은 작업을 다시 누를 수 없고
# 글의 '작업 중' 표시도 안 풀렸다(서버를 다시 띄워야 풀림). 넘으면 중단하고 실패로 남긴다(2026-11-20).
# 지금까지 가장 길었던 실행: 쓰기 3분 · 주제 묶기 6분 · 수집 142분(과거분 받기) — 넉넉히 잡는다. STUDIO_JOB_MINUTES로 전부 바꿀 수 있다.
JOB_MINUTES = {"collect": 180, "wiki": 60, "wiki-lint": 60}
JOB_MINUTES_DEFAULT = 30


def job_minutes(kind):
    try:
        return float(os.environ["STUDIO_JOB_MINUTES"])
    except (KeyError, ValueError):
        return JOB_MINUTES.get(kind, JOB_MINUTES_DEFAULT)


def kill_tree(proc):
    """작업과 그 작업이 띄운 프로세스(claude·codex·aside)까지 끝낸다 — 부모만 끝내면 자식이 로그 파일을 쥔 채 남는다."""
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)
        else:
            import signal
            os.killpg(proc.pid, signal.SIGKILL)
    except (OSError, ProcessLookupError):
        pass
    try:
        proc.kill()
    except OSError:
        pass


def run_limited(cmd, log, minutes, env=None):
    """명령을 돌려 로그에 쓴다 → 성공했나. 상한을 넘거나 띄우지 못하면 로그에 사유를 남기고 False."""
    with open(log, "w", encoding="utf-8") as f:
        try:
            proc = subprocess.Popen(cmd, cwd=ROOT, env=env, stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT,
                                    **({} if os.name == "nt" else {"start_new_session": True}))
        except OSError as e:
            f.write(f"\n[실행 실패] {e}\n")
            return False
        try:
            return proc.wait(timeout=minutes * 60) == 0
        except subprocess.TimeoutExpired:
            kill_tree(proc)
            try:
                proc.wait(timeout=30)
            except subprocess.TimeoutExpired:
                pass
            f.write(f"\n[시간 초과] {minutes:g}분이 지나도 끝나지 않아 중단했습니다 — 다시 실행해 주세요\n")
            return False


def limit_note(log):
    """실패한 작업의 로그에 astra 사용 한도 안내가 있으면 맨 끝에 다시 적는다(2026-11-24) — 화면의 실패 알림은 로그의 마지막
    줄을 보여 주는데, 한도 안내 뒤에 다른 줄(빈 결과·건수 요약)이 이어져 사유가 묻혔다."""
    try:
        lines = [l for l in tail(log, 20000).splitlines() if l.strip()]
        hit = [l for l in lines if AL.MARK in l]
        if hit and AL.MARK not in lines[-1]:
            with open(log, "a", encoding="utf-8") as f:
                f.write(chr(10) + hit[-1].strip() + chr(10))
    except OSError:
        pass


def start(kind, target, cmd, after=None, env=None):
    other = SH.locked_by_other(target) if SH.is_article(target) else None
    if other:  # 다른 사용자가 이 글에서 작업 중(작업 중 표시는 git으로 받아 온 runs/columns/<글>/lock.json)
        raise ValueError(f"{other.get('user')}님이 이 글에서 작업 중입니다({other.get('kind')}) — 끝나면 다시 해 주세요")
    with LOCK:
        for j in JOBS.values():
            if j["kind"] == kind and j["target"] == target and j["status"] == "running":
                return j
        jid = time.strftime("%m%d-%H%M%S-") + uuid.uuid4().hex[:4]
        log = STUDIO / "logs" / f"{jid}.log"
        j = {"id": jid, "kind": kind, "target": target, "status": "running", "started": time.time(),
             "log": log.relative_to(ROOT).as_posix()}
        JOBS[jid] = j

    def run():
        try:
            ok = run_limited(cmd, log, job_minutes(kind), env)
        except Exception as e:  # noqa: BLE001 — 여기서 죽으면 작업이 '실행 중'으로 남는다
            ok = False
            print(f"작업 실행 실패 {kind} {target}: {e}", flush=True)
        if ok and after:
            try:
                after(j)
            except Exception as e:  # 후처리 실패도 작업 실패로 남긴다
                ok = False
                with open(log, "a", encoding="utf-8") as f:
                    f.write(f"\n[후처리 실패] {e}\n")
        if not ok:
            limit_note(log)
        j["status"] = "done" if ok else "failed"
        j["ended"] = time.time()
        save_jobs()
        try:  # 작업 기록 한 줄 · 작업 중 표시 풀기 · 바뀐 글 올리기(2026-10-26)
            SH.record(j)
            if SH.is_article(target):
                SH.unlock(target)
                SH.schedule(target, f"글 {target}: {kind} {'완료' if ok else '실패'}")
            elif kind not in QUIET_KINDS:
                SH.schedule("_activity", f"작업 기록: {kind} {'완료' if ok else '실패'}")
        except Exception as e:  # noqa: BLE001
            print(f"글 공유 준비 실패: {e}", flush=True)

    if SH.is_article(target):
        SH.lock(target, kind)
    threading.Thread(target=run, daemon=True).start()
    save_jobs()
    return j


# ---------- 읽기 ----------

def read(p):
    return Path(p).read_text(encoding="utf-8") if Path(p).exists() else ""


def front(t):
    m, body = {}, t
    if t.startswith("---"):
        _, head, body = t.split("---", 2)
        for line in head.splitlines():
            if ":" in line and not line.startswith(" "):
                k, v = line.split(":", 1)
                m[k.strip()] = v.strip().strip("'\"")
    return m, body.strip()


def clean(t):
    t = re.sub(r"^```(?:markdown)?\s*|\s*```$", "", t.strip()).strip()
    t = re.sub(r"<!--.*?-->", "", t, flags=re.S).strip()
    return re.sub(r"\s*\(끝\)\s*$", "", t)


def split_title(t):
    lines = t.splitlines()
    for i, l in enumerate(lines):
        if l.strip():
            if l.lstrip().startswith("#") or l.startswith("제목"):
                return re.sub(r"^[#*\s]+|[*\s]+$|^제목\s*[:：]\s*", "", l).strip(), "\n".join(lines[i + 1:]).strip()
            return "", t.strip()
    return "", t


def nospace(t):
    return len(re.sub(r"\s", "", t))


SITES = {"threads": "Threads", "linkedin": "LinkedIn", "infuture": "경영일기"}


_LIB = {}  # 파일 → (수정 시각, 크기, 행) — 화면이 몇 초마다 상태를 받아 가는데 원문 1,400편을 매번 다시 읽으면 10초 넘게 걸렸다(2026-10-23)


def library(full=False):
    rows = []
    for f in sorted((SRC / "originals").glob("*/*.md")):
        if f.name.startswith("_"):
            continue
        st = f.stat()
        hit = _LIB.get(f)
        if not full and hit and hit[0] == st.st_mtime and hit[1] == st.st_size:
            rows.append(hit[2])
            continue
        m, body = front(read(f))
        body = body.split("*주변 동료에게")[0].strip()
        text = re.sub(r"^## \d+/\d+\s*$", "", body, flags=re.M).strip()
        rel = f.relative_to(SRC).as_posix()
        rows.append({
            "path": rel, "site": f.parent.name, "siteName": m.get("site_name") or SITES.get(f.parent.name, f.parent.name), "tier": m.get("tier", ""),
            "url": m.get("url", ""), "author": m.get("author", ""), "headline": m.get("headline", ""),
            "title": m.get("title", ""), "date": m.get("date", ""),
            "reactions": m.get("likes") or m.get("reactions") or "", "chars": nospace(text),
            "excerpt": re.sub(r"\s+", " ", re.sub(r"^## .*$", "", text, flags=re.M)).strip()[:220], **({"text": body} if full else {}),
        })
        if not full:
            _LIB[f] = (st.st_mtime, st.st_size, rows[-1])
    return rows


def title_rounds(k):
    d = ROOT / "runs" / "titles0" / k
    files = sorted(d.glob("astra-*.md"), key=lambda p: int(p.stem.split("-")[1])) + [d / "astra.md"]
    out = []
    for f in files:
        if f.exists():
            lines = [re.sub(r"^\s*(?:\d+[.)]|[-*])\s*", "", l).strip().strip("*") for l in read(f).splitlines() if l.strip()]
            if lines:  # 회차와 같은 번호의 메시지(astra-2.md ↔ message-2.txt, astra.md ↔ message.txt)
                msg = read(d / f.name.replace("astra", "message").replace(".md", ".txt")).strip()
                out.append({"at": f.stat().st_mtime, "items": lines, "message": msg})
    return out


def image_rounds(k, inline=False):
    out = []
    for d in sorted((ROOT / "runs" / "images" / k).glob("*/")):
        if d.name.startswith("inline-") != inline:
            continue
        items = json.loads(read(d / "astra.json") or "[]")
        imgs = []
        for i, it in enumerate(items, 1):
            png = d / f"{i:02d}.png"
            imgs.append({"name": it.get("name", ""), "prompt": it.get("prompt", ""),
                         "src": png.relative_to(ROOT).as_posix() if png.exists() else "",
                         "after": it.get("after", 0), "anchor": it.get("anchor", ""), "why": it.get("why", "")})
        out.append({"id": d.name, "items": imgs})
    return out


_NUM = {}  # 수치 원문 대조 캐시 — (원고 파일, 수정 시각, 원문) → 결과


def num_check(f, text, srcs, extra=""):
    """원고 본문 숫자 중 고른 원문(+ 넣기로 한 사내 자료 대목)에서 못 찾은 것 · 용어 표기(scripts/num_check.py, 2026-10-23) — 원문이 없으면 None."""
    if not srcs:
        return None
    import num_check as NC
    key = (str(f), Path(f).stat().st_mtime, tuple(srcs), extra)
    if key not in _NUM:
        _NUM[key] = NC.check(text, list(srcs), [extra] if extra else [])
    return _NUM[key]


def step(n, f, by, feedback="", known="", mode="", srcs=(), extra=""):
    raw = clean(read(f))
    title, body = split_title(raw)
    # 가제 줄은 보이지 않게(2026-10-23 멘토 — 제목은 원고 뒤에 짓는다) — '# 가제: …'로 오든 본문 첫 줄 '가제: …'로 오든
    if re.match(r"\**가제\s*[:：]", title or ""):
        title = ""
    body = re.sub(r"^\**가제\s*[:：].*(\n|$)", "", body.lstrip()).strip()
    first = body.split("\n", 1)
    if known and not title and first[0].strip().strip("*\"'「」") == known:  # 머리표 없이 제목만 첫 줄에 쓴 원고
        title, body = known, (first[1] if len(first) > 1 else "").strip()
    plain = re.sub(r"==(.+?)==", r"\1", body, flags=re.S)  # 강조 표시(==…==)는 글자 수·수치 대조에서 뺀다(2026-11-04)
    return {"n": n, "file": Path(f).relative_to(ROOT).as_posix(), "by": by, "title": title, "text": body, "mode": mode,
            "chars": nospace(plain), "feedback": feedback.strip(), "at": Path(f).stat().st_mtime, "numCheck": num_check(f, plain, srcs, extra)}


def steps_in(d, b):
    """한 시도의 과정 1·2·3(+ 과정 4~) — 설정 글의 runs/columns/<글>/ 또는 앞 시도 폴더."""
    # 과정 3에 쓴 기준 — 2026-11-02부터 글쓰기 규칙(rules.txt로 남김), 그 전 글은 기준 피드백 원문
    standing = (read(d / "rules.txt").strip() if (d / "rules.txt").exists() else
                read(ROOT / "briefs" / "standing-feedback.md").replace("[기준 피드백 — 받은 그대로]\n", "").strip())
    steps = []
    srcs = tuple(s[0] for s in b.get("sources", []) if isinstance(s, (list, tuple)) and s)
    ic = IC.load(b)
    extra = ic["excerpt"] if ic else ""
    draft = d / "draft.md"
    if not draft.exists() and b.get("draft_from"):  # 초안을 다른 갈래와 나눠 쓴 설정
        draft = ROOT / "runs" / "columns" / b["draft_from"] / "draft.md"
    for f, by, fb in ((draft, "Claude", ""), (d / "r4.md", "astra", ""), (d / "final.md", "astra", standing)):
        if f.exists() and f.stat().st_size > 50:
            steps.append(step(len(steps) + 1, f, by, fb, b.get("title", ""), srcs=srcs, extra=extra))
    for f in sorted(d.glob("final-r*.md"), key=lambda p: int(p.stem.split("-r")[1])):
        n = f.stem.split("-r")[1]
        if f.stat().st_size > 50:
            steps.append(step(len(steps) + 1, f, read(d / f"by-r{n}.txt").strip() or "astra", read(d / f"feedback-r{n}.txt"),
                              b.get("title", ""), read(d / f"mode-r{n}.txt").strip(), srcs, extra))
            # 피드백 반영이 짚지 않은 문단까지 바꿨을 때(column_pipeline.untouched_changes, 2026-11-02)
            steps[-1]["stray"] = [x for x in read(d / f"stray-r{n}.txt").splitlines() if x.strip()]
    return steps


def article_from_brief(bp):
    k = bp.stem
    b = json.loads(read(bp))
    d = ROOT / "runs" / "columns" / k
    steps = steps_in(d, b)
    # 처음부터 다시 쓰기로 넘긴 앞 시도들(runs/columns/<글>.try-N) — 대화에 접힌 채로 남긴다
    tries = [{"n": int(x.name.rsplit("-", 1)[1]), "title": read(x / "title.txt").strip(), "steps": steps_in(x, b)}
             for x in sorted(d.parent.glob(f"{k}.try-*"), key=lambda x: int(x.name.rsplit("-", 1)[1]))]
    return {"id": k, "kind": "brief", "label": b.get("label", k), "thesis": b.get("thesis", ""), "lockedBy": SH.locked_by_other(k),
            "sources": b.get("sources", []), "title": b.get("title", ""), "titles": title_rounds(k),
            "steps": steps, "images": image_rounds(k), "inline": image_rounds(k, True), "inlinePicked": b.get("inline", []),
            "length": b.get("length", "full"), "target": b.get("target", "전 직원"), "hero": b.get("hero", ""), "confirmed": b.get("confirmed"), "published": published_view(b.get("published"), k),
            "fromTopics": b.get("from_topics", ""), "fromWiki": b.get("from_wiki", ""), "fromMine": bool(b.get("from_mine")),
            "sourcesOk": bool(b.get("sources_ok")), "why": b.get("why", ""), "tries": tries, "at": bp.stat().st_mtime,
            "textPick": b.get("text_pick"), "imagesDone": bool(b.get("images_done")),
            "ruleCands": rule_cands_view(d), "ruleCount": rule_count(),
            "emph": json.loads(read(d / "emph.json") or "null")}  # 강조 추천(column_pipeline --emph) — 어느 과정 파일을 보고 골랐는지 file로


def article_from_process(pp):
    k = pp.name.replace(".process.json", "")
    p = json.loads(read(pp))
    steps = [step(i, ROOT / s["file"], s["by"], s.get("feedback", ""), p["title"], s.get("mode", "")) for i, s in enumerate(p["steps"], 1)]
    return {"id": k, "kind": "process", "label": p["title"], "thesis": p.get("thesis", ""), "sources": p.get("sources", []),
            "title": p["title"], "titles": [], "steps": steps, "images": image_rounds(k), "inline": image_rounds(k, True),
            "inlinePicked": p.get("inline", []), "length": p.get("length", "full"), "target": p.get("target", "전 직원"), "hero": p.get("hero", ""),
            "confirmed": p.get("confirmed"), "published": published_view(p.get("published"), k), "fromTopics": "", "at": pp.stat().st_mtime}


def articles():
    out = [article_from_process(p) for p in sorted((ROOT / "columns").glob("*.process.json"))]
    for bp in sorted((ROOT / "briefs").glob("*.json")):
        try:
            if json.loads(read(bp)).get("experiment"):  # 실험판(t1-A…sim-C)은 글 목록에 섞지 않는다 (멘토 2026-10-09)
                continue
            out.append(article_from_brief(bp))
        except Exception as e:
            out.append({"id": bp.stem, "kind": "brief", "label": bp.stem, "error": str(e), "steps": [], "titles": [],
                        "images": [], "sources": [], "thesis": "", "title": "", "hero": "", "confirmed": None, "at": 0})
    return out


def sections(body):
    out, cur = {}, None
    for line in body.splitlines():
        if line.startswith("## "):
            cur = line[3:].strip()
            out[cur] = []
        elif cur:
            out[cur].append(line)
    return {k: "\n".join(v).strip() for k, v in out.items()}


def wiki_state(fresh):
    """주제 지도를 화면용으로 읽는다 (2026-10-11 개편) — 주제마다 판정·대상 독자·왜 쓸모·제목 후보·원문 카드."""
    cs = W.all_cards()  # 자동 카드(Sonnet) + 예전 astra 카드
    since = W.recent_since()
    topics = []
    for tp in W.topics():
        srcs = [tp["center"]] + [s for s in tp["sources"] if s != tp["center"]]
        rows = []
        for s in srcs:
            # 주제 지도가 이 PC에 아직 없는 원문을 가리킬 수 있다(기준 PC가 새 번호를 올린 뒤 다음 Supabase 받기 전, 2026-12-23).
            # 그때 읽다 죽으면 /api/state 전체가 멈춰 작업실이 검은 화면이 되므로, 그 원문만 '아직 안 받음'으로 보여 준다
            if (W.SRC / W.rel(s)).is_file():
                a, d, _ = W.src_meta(s)
                who = " · ".join(x for x in (a, d) if x)
            else:
                d, who = "", "원문 아직 안 받음 — Supabase 받기"
            c = cs.get(s, {})
            rows.append({"path": W.rel(s), "who": who, "site": W.site_name(s), "note": c.get("있었던 일", ""),
                         "claim": c.get("글쓴이가 하는 말", ""), "new": W.rel(s) in fresh, "date": d[:10]})
        topics.append({
            "page": tp["page"], "field": "주제", "title": tp["title"], "thesis": tp["thesis"], "why": tp["why"],
            "verdict": tp["verdict"], "audience": tp["audience"], "status": tp["status"].split("#")[0].strip(),
            "usedIn": tp["used_in"], "titles": tp["titles"], "sources": rows, "angles": [], "related": [], "at": tp["timestamp"],
            "cases": tp["cases"],
            # 핫함(2026-11-20) — 최근 1개월 사례 수·발행처 수·최근 발행일. 화면의 핫·지난 주제 탭과 정렬이 쓴다
            "heat": W.heat_of([(r["date"], r["site"]) for r in rows], since),
        })
    log = read(W.WIKI / "log.md")
    unbundled, n_old, n_undated = W.bundle_pool()  # 최근 1개월 발행 카드만 묶는다 — 나머지는 검색에만
    return {"topics": topics, "processed": len(W.processed()), "backlog": W.backlog(), "unbundled": len(unbundled),
            "bundleSince": since, "hotMin": W.HOT_MIN_PUBS, "searchOnly": {"old": n_old, "undated": n_undated},
            "log": [l for l in log.splitlines() if l.startswith(("## ", "- "))][:40]}


def chat_log(k):
    f = STUDIO / "chat" / f"{safe_id(k)}.jsonl"
    return [json.loads(l) for l in read(f).splitlines() if l.strip()]


def job_stage(j):
    """돌고 있는 쓰기 작업이 지금 몇 번째 과정인지 — 단계 폴더의 prompt.md가 작업 시작 뒤에 생겼는지로 본다."""
    if j["kind"] != "write" or j["status"] != "running":
        return None
    d = ROOT / "runs" / "columns" / j["target"]
    fresh = lambda pat: any(f.stat().st_mtime >= j["started"] - 2 for f in d.glob(pat))
    half = json.loads(read(ROOT / "briefs" / f"{j['target']}.json") or "{}").get("length") == "half"
    fit = fresh("_fit-r*/prompt.md")  # 과정 3 뒤 1,100자를 넘어 1,000자로 줄이는 중 (2026-10-11, 10/23 1,000자)
    i = 3 if (half and fresh("_shorten-r*/prompt.md")) or fit else 2 if fresh("_final/prompt.md") else 1 if fresh("_r4/prompt.md") else 0
    return {"index": i, "half": half, "fit": fit}


def image_stage(j):
    """돌고 있는 그림 작업의 진행 — 이번 회차 폴더에서 astra 설명이 나왔는지, 몇 장이 그려졌는지(2026-10-20:
    "돌고 있음"만 보여 서버를 기다리는 중인지 실패인지 알 수 없었다). 다 된 그림은 image_rounds가 바로 화면에 올린다."""
    rounds = [d for d in (ROOT / "runs" / "images" / j["target"]).glob("*/")
              if d.name.startswith("inline-") == (j["kind"] == "inline") and d.stat().st_mtime >= j["started"] - 2]
    if not rounds:
        return {"phase": "설명", "done": 0, "total": 0, "failed": 0, "since": j["started"]}
    d = max(rounds, key=lambda x: x.stat().st_mtime)
    spec = d / "astra.json"
    if not spec.exists():
        return {"phase": "설명", "done": 0, "total": 0, "failed": 0, "since": j["started"]}
    total = len(json.loads(read(spec) or "[]"))
    done = sum(1 for i in range(1, total + 1) if (d / f"{i:02d}.png").exists())
    failed = sum(1 for i in range(1, total + 1) if "failed" in read(d / f"{i:02d}.log"))
    return {"phase": "그리기", "done": done, "total": total, "failed": failed, "since": spec.stat().st_mtime}


def with_stage(jobs):
    out = []
    for j in jobs:
        if j["status"] == "running" and j["kind"] == "write":
            j = {**j, "stage": job_stage(j)}
        elif j["status"] == "running" and j["kind"] in ("images", "inline"):
            j = {**j, "istage": image_stage(j)}
        out.append(j)
    return out


def state():
    # 작업 상태는 이 순간의 복사본으로(2026-10-27) — 같은 dict를 담으면 글 목록을 읽는 1초 사이 끝난 작업이 '끝남'으로 실려
    # 화면이 '과정 5까지 + 작업 끝남'을 받고 더 묻지 않아 새 과정이 안 보였다
    with LOCK:
        jobs = [dict(j) for j in sorted(JOBS.values(), key=lambda j: j["started"], reverse=True)[:60]]
    jobs = with_stage(jobs)
    collects = collect_rounds()
    fresh = {x["path"] for x in collects[0]["saved"] if x.get("path")} if collects else set()
    return {"library": library(), "articles": articles(), "jobs": jobs,
            "collects": collects, "asideRounds": aside_rounds(), "wiki": wiki_state(fresh), "mine": mine_state(jobs), "publish": publish_settings(), "director": DIRECTOR_ON,
            "share": SH.status(), "collectGap": collect_gap()}


MINE = ROOT / "runs" / "mine"
MINE_EXT = {".pdf", ".docx", ".doc", ".hwp", ".hwpx", ".odt", ".rtf", ".txt", ".md"}


def mine_state(jobs):
    """내 주제로 쓰기(scripts/my_topic.py) — 메인 화면 채팅이 읽는다. 요청 · 올린 문서 · 진행 단계 · 고른 원문 · 나머지 후보."""
    if not MINE.exists():
        return []
    cs = W.all_cards()  # 자동 카드(main)까지 — W.cards()는 옛 astra 카드라 이제 비어 있다
    last = {}
    for j in sorted(jobs, key=lambda j: j["started"]):
        if j["kind"] == "mine":
            last[j["target"]] = j
    out = []
    for d in sorted(MINE.glob("m-*/")):
        k = d.name
        picks = json.loads(read(d / "picks.json") or "{}")
        meta = json.loads(read(d / "meta.json") or "{}")
        j = last.get(k)
        has_brief = (ROOT / "briefs" / f"{k}.json").exists()
        st = read(d / "stage.txt").strip() or ("끝" if has_brief else "문서")
        docs = [x[1].removeprefix("회사 자료 — ") for x in meta.get("docs", [])] or \
               [re.sub(r"^\d{2}-", "", f.name) for f in sorted((d / "upload").glob("*")) if f.is_file()]
        b = json.loads(read(ROOT / "briefs" / f"{k}.json") or "{}")
        now = [W.key(s[0]) for s in b.get("sources", []) if s[0].startswith("originals/")]  # 바꿔 끼운 뒤의 지금 원문(첫째가 중심)
        info = {c["source"]: {"role": c.get("why", ""), "use": "", "side": c.get("side", "")} for c in picks.get("_candidates", [])}
        for s_, v in picks.get("_verified", {}).items():  # 넣기 전에 원문을 확인한 추천 원문 — 맡는 몫·가져올 사실
            info[s_] = {**info.get(s_, {}), "role": v.get("role", ""), "use": v.get("use", "")}
        cand = {c["source"]: c for c in picks.get("_candidates", [])}
        for p_ in [picks.get("center") or {}] + picks.get("support", []):
            if p_.get("source"):
                info[p_["source"]] = {**info.get(p_["source"], {}), "role": p_.get("role", ""), "use": p_.get("use", "")}
        why_out = {x["source"]: x.get("why", "") for x in picks.get("rest", [])}
        opt_msgs = [o.get("message", "") for o in json.loads(read(d / "options.json") or "{}").get("options", [])]

        def group(s):
            """바꿔 넣을 원문이 어디서 왔는지(2026-10-22 고른 원문 화면) — 추천 원문 · 확인에서 뺀 원문 · (예전 글) 다른 옵션의 원문."""
            w = info.get(s, {}).get("role", "")
            if cand.get(s, {}).get("rec"):
                return "추천 원문"
            if s in why_out or cand.get(s, {}).get("dropped") or w.startswith(("원문 확인에서 뺌", "넣기 전 원문 확인")):
                return "확인에서 뺀 원문"
            m = re.match(r"옵션 (\d+):", w)
            if m:
                n = int(m.group(1))
                return f"옵션 {n} · {opt_msgs[n - 1]}" if 1 <= n <= len(opt_msgs) else f"옵션 {n}"
            return "후보"

        def row(s, kind):
            ok_ = (SRC / W.rel(s)).is_file()
            a_, dt, u = W.src_meta(s) if ok_ else ("", "", "")
            role = info.get(s, {}).get("role", "")
            return {"source": s, "path": W.rel(s), "who": a_, "url": u, "kind": kind, "note": cs.get(s, {}).get("있었던 일", ""),
                    "role": re.sub(r"^옵션 \d+: ", "", role), "use": info.get(s, {}).get("use", ""), "side": info.get(s, {}).get("side", ""),
                    "out": why_out.get(s, ""), "site": W.site_name(s) if ok_ else "", "group": group(s) if kind == "후보" else ""}
        picked = [row(s, "중심" if i == 0 else "받침") for i, s in enumerate(now)]
        rest = [row(c["source"], "후보") for c in picks.get("_candidates", []) if c["source"] not in now]
        status = j["status"] if j else ("done" if has_brief or (d / "options.json").exists() else "lost")
        try:
            ts = MT.turns(d) if (d / "topic.txt").exists() else []
        except (OSError, ValueError, KeyError):
            ts = []
        if not ts:  # 첫 요청을 받자마자(아직 topic.txt 전)
            ts = [{"role": "mentor", "text": read(d / "request.txt").strip(), "docs": docs, "at": d.stat().st_mtime}]
        for x in ts:  # 지난 차례의 원문에 누가 쓴 글인지 붙인다 — 글 옵션 차례(2026-10-22)는 옵션마다
            if x.get("role") != "ai":
                continue
            groups = [[o["center"]] + o.get("support", []) for o in x["options"]] if x.get("options") else [[x["center"]] + x.get("support", [])]
            for p_ in (p for g in groups for p in g):
                ok_ = (SRC / W.rel(p_["source"])).is_file()
                p_["who"] = W.src_meta(p_["source"])[0] if ok_ else ""
                p_["path"] = W.rel(p_["source"])
                if x.get("options"):  # 옵션은 '다른 발행처'가 보이게 글쓴이 대신 발행처 이름
                    p_["who"] = W.site_name(p_["source"]) if ok_ else ""
                    p_["note"] = cs.get(p_["source"], {}).get("있었던 일", "")
        out.append({"id": k, "turns": ts, "message": read(d / "topic.txt").strip() or read(d / "request.txt").strip(), "docs": docs,
                    "target": meta.get("target", ""), "status": status, "stage": st, "job": j["id"] if j else "",
                    "picked": picked, "rest": rest, "article": k if has_brief else "", "at": d.stat().st_mtime,
                    # 원문 확인 결과(글 옵션 방식, my_topic.take) — 고른 옵션 번호 · 주의 메모(astra, 10/24 전에는 Claude) · 뺀 원문 수
                    "check": {"option": picks.get("option"), "note": picks.get("note", ""), "dropped": len(picks.get("rest", []))} if picks.get("option") else None,
                    "internal": internal_row(d)})
    return out


def act_mine(a):
    """메인 화면 채팅 — 멘토가 적은 요청(받은 그대로)과 올린 문서로 my_topic.py --new를 돌린다 (멘토 2026-10-11: "메인페이지에 채팅 ui를 띄워줘")."""
    msg = str(a.get("message") or "").strip()
    if not msg:
        raise ValueError("요청이 비었음")
    target = str(a.get("target") or "")
    if target and target not in TARGETS:
        raise ValueError("잘못된 대상 독자")
    k = safe_id("m-" + time.strftime("%Y%m%d-%H%M%S"))
    d = MINE / k
    if d.exists():
        raise ValueError("방금 보낸 요청이 있음 — 잠시 뒤 다시")
    tmp = MINE / f".{k}"
    docs = save_uploads(tmp, a.get("files") or [], "")
    tmp.rename(d) if tmp.exists() else d.mkdir(parents=True)
    docs = [x.replace(f"/.{k}/", f"/{k}/") for x in docs]
    (d / "request.txt").write_text(msg + "\n", encoding="utf-8")
    cmd = PY + ["scripts/my_topic.py", "--new", (d / "request.txt").relative_to(ROOT).as_posix(), "--id", k]
    if target:
        cmd += ["--target", target]
    cmd += docs
    return start("mine", k, cmd)


def busy(k, kinds=("mine", "write", "revise", "shorten", "titles", "images", "inline", "chat")):
    with LOCK:
        return next((j for j in JOBS.values() if j["target"] == k and j["status"] == "running" and j["kind"] in kinds), None)


def save_uploads(d, files, tag):
    """올린 문서를 확인하고 runs/mine/<글>/upload/에 둔다 — 하나라도 안 되면 아무것도 쓰지 않는다."""
    got, total = [], 0
    if not isinstance(files, list):
        raise ValueError("잘못된 파일")
    for f in files:
        name = re.sub(r"[\\/:*?\"<>|\x00-\x1f]", "_", Path(str(f.get("name", ""))).name).strip() or "문서"
        if Path(name).suffix.lower() not in MINE_EXT:
            raise ValueError(f"{name}: pdf·docx·hwp·txt·md만 받습니다")
        try:
            data = base64.b64decode(str(f.get("data", "")), validate=True)
        except ValueError:
            raise ValueError(f"{name}: 파일을 읽지 못함")
        total += len(data)
        if total > 50 * 1024 * 1024:
            raise ValueError("파일이 너무 큼(합쳐 50MB까지)")
        got.append((name, data))
    out = []
    for i, (name, data) in enumerate(got, 1):
        f = d / "upload" / f"{tag}{i:02d}-{name}"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(data)
        out += ["--doc", f.relative_to(ROOT).as_posix()]
    return out


def act_mine_more(a):
    """같은 대화에서 이어서 한 말 — 대화 전체로 원문을 다시 고른다(받은 그대로 넘김). 쓰기를 시작한 글은 안 된다."""
    k = safe_id(a.get("id", ""))
    msg = str(a.get("message") or "").strip()
    d = MINE / k
    if not msg or not (d / "meta.json").exists():
        raise ValueError("이어서 할 말이 비었거나 없는 대화")
    if busy(k):
        raise ValueError("이 글에서 작업이 도는 중")
    if (ROOT / "runs" / "columns" / k / "draft.md").exists():
        raise ValueError("쓰기를 시작한 글은 원문을 다시 고르지 않습니다 — 새 대화로 시작하세요")
    stamp = time.strftime("%Y%m%d-%H%M%S")
    f = d / f"more-{stamp}.txt"
    f.write_text(msg + "\n", encoding="utf-8")
    docs = save_uploads(d, a.get("files") or [], stamp + "-")
    return start("mine", k, PY + ["scripts/my_topic.py", "--more", k, f.relative_to(ROOT).as_posix(), *docs])


def act_mine_take(a):
    """글 옵션 하나 고르기(2026-10-22) — 그 옵션의 원문을 끝까지 읽고 확인한 뒤 글 설정·제목 후보(my_topic.py --take)."""
    k = safe_id(a.get("id", ""))
    n = int(a.get("n", 0))
    d = MINE / k
    if not (d / "options.json").exists() or not 1 <= n <= len(json.loads(read(d / "options.json") or "{}").get("options", [])):
        raise ValueError("잘못된 옵션")
    if busy(k):
        raise ValueError("이 글에서 작업이 도는 중")
    if (ROOT / "runs" / "columns" / k / "draft.md").exists():
        raise ValueError("쓰기를 시작한 글은 원문을 다시 고르지 않습니다 — 새 대화로 시작하세요")
    return start("mine", k, PY + ["scripts/my_topic.py", "--take", k, str(n)])


def act_mine_ok(a):
    """'이 원문으로 본문 쓰기' — 원문 단계를 마치고 쓰기 단계로(제목은 원고를 고른 뒤 본문을 보고 짓는다)."""
    k = safe_id(a.get("article", ""))
    if busy(k, ("mine",)):
        raise ValueError("원문을 고르는 중")
    meta_update(k, sources_ok=True)
    return {"article": k}


TRASH = ROOT / "trash"


def act_delete(a):
    """글 삭제 — 지우지 않고 trash/<글>-<시각>/으로 옮긴다(되살릴 수 있게). 확정 기준 글(과정 기록)은 안 된다.
    주제 지도에서 고른 글이면 그 주제의 used_in에서 빼고, 비면 '쓸 수 있음'으로 되돌린다."""
    k = safe_id(a.get("article", ""))
    if process_path(k):
        raise ValueError("확정 기준 글은 지우지 않습니다")
    bp = ROOT / "briefs" / f"{k}.json"
    if not bp.exists() and not (MINE / k).is_dir():  # 원문 찾기에서 멈춘 글은 설정 없이 runs/mine/<글>만 있다(2026-10-28)
        raise ValueError("설정 없음: " + k)
    if busy(k):
        raise ValueError("이 글에서 작업이 도는 중")
    b = json.loads(read(bp) or "{}")
    dst = TRASH / f"{k}-{time.strftime('%Y%m%d-%H%M%S')}"
    moves = [bp, ROOT / "runs" / "columns" / k, *(ROOT / "runs" / "columns").glob(f"{k}.try-*"), ROOT / "runs" / "titles0" / k, ROOT / "runs" / "images" / k,
             MINE / k, SRC / "mine" / k, STUDIO / "chat" / f"{k}.jsonl", *(ROOT / "columns").glob(f"*-{k}.md"),
             *(ROOT / "columns" / "img").glob(f"*-{k}.png"), *(ROOT / "columns" / "img").glob(f"*-{k}-*.png")]
    for src in moves:
        if src.exists():
            to = dst / src.relative_to(ROOT)
            to.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(to))
    page = b.get("from_wiki", "")
    if page and (ROOT / page).is_file():
        f = ROOT / page
        ui = [u for u in W.used_in(f) if k not in u]
        W.set_front(f, used_in="[" + ", ".join(ui) + "]", **({"status": "쓸 수 있음"} if not ui else {}))
        W.write_index(W.topics())
        W.commit(f"주제 지도: 글 삭제 {k} → used_in에서 뺌")
    return {"trash": dst.relative_to(ROOT).as_posix()}


def internal_row(d):
    """원문 확인 화면의 '사내 맥락'(2026-10-23) — 추천한 사내 자료 대목과 넣을지 여부. 추천을 안 돌린 글은 None."""
    ic = json.loads(read(d / "internal.json") or "null")
    if not ic:
        return None
    return {"on": bool(ic.get("on")), "has": bool(ic.get("excerpt")), "label": ic.get("label", ""), "use": ic.get("use", ""),
            "fact": ic.get("fact", ""), "caution": ic.get("caution", ""), "why": ic.get("why", ""), "excerpt": ic.get("excerpt", "")}


def act_mine_internal(a):
    """사내 맥락 넣기·빼기 — 쓰기 전에만. 초안 지시가 이 표시를 읽는다(internal_ctx.load)."""
    k = safe_id(a.get("id", ""))
    p = MINE / k / "internal.json"
    ic = json.loads(read(p) or "null")
    if not ic or not ic.get("excerpt"):
        raise ValueError("추천한 사내 자료가 없음")
    if busy(k, ("mine", "write")) or (ROOT / "runs" / "columns" / k / "draft.md").exists():
        raise ValueError("쓰기를 시작한 글은 사내 맥락을 바꾸지 않습니다")
    ic["on"] = bool(a.get("on"))
    p.write_text(json.dumps(ic, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"id": k}


def act_mine_swap(a):
    """고른 원문 바꿔 끼우기 — 첫째가 중심. 설정만 다시 쓴다(LLM 없음, 제목·대상 독자·분량은 그대로)."""
    k = safe_id(a.get("id", ""))
    srcs = a.get("sources") or []
    cs = W.all_cards()
    if not (MINE / k / "picks.json").exists() or not isinstance(srcs, list) or not srcs or any(s not in cs for s in srcs):
        raise ValueError("잘못된 원문")
    if busy(k, ("mine", "write")):
        raise ValueError("이 글에서 작업이 도는 중")
    # 추천 원문(카드만 보고 고른 것)을 넣으면 그 원문을 끝까지 읽고 확인한 뒤 넣는다(2026-10-22) — astra(10/24부터)
    picks = json.loads(read(MINE / k / "picks.json") or "{}")
    rec = {c["source"] for c in picks.get("_candidates", []) if c.get("rec")}
    new = [s for s in dict.fromkeys(srcs) if s in rec and s not in picks.get("_verified", {})]
    if len(new) > 1:
        raise ValueError("추천 원문은 한 편씩 넣어 주세요")
    if new:
        return start("mine", k, PY + ["scripts/my_topic.py", "--add", k, new[0], *(["--center"] if srcs[0] == new[0] else [])])
    r = subprocess.run(PY + ["scripts/my_topic.py", "--brief", k, *dict.fromkeys(srcs)], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    if r.returncode:
        raise ValueError((r.stderr or r.stdout)[-500:])
    return {"id": k}


def collect_rounds():
    """요청 수집(scripts/collect.py) 기록. 저장한 원문이 하나도 남지 않은 회차(2026-10-20 지운 Threads·LinkedIn 샘플)는 숨긴다."""
    out = []
    for d in sorted((ROOT / "runs" / "collect").glob("*/"), reverse=True):
        saved = json.loads(read(d / "saved.json") or "[]")
        if not any((SRC / x["path"]).exists() for x in saved if x.get("path")):
            continue
        out.append({"id": d.name, "request": read(d / "request.txt"), "saved": saved})
    return out


def aside_failures(rep):
    """회차의 실패 글 — 서재 칩 툴팁용(2026-11-25 사용자). 글 주소 끝 조각 + 오류 첫 줄('Error: ' 되풀이는 뺀다)"""
    out = []
    for r in rep:
        for i in r.get("items", []):
            if not i.get("error"):
                continue
            slug = [s for s in i.get("url", "").split("?")[0].split("/") if s and not s.isdigit()][-1:] or [i.get("url", "")]
            err = re.sub(r"^(Error:\s*)+", "", str(i["error"]).strip().splitlines()[0]).strip()
            out.append({"source": r["source"], "title": i.get("title") or slug[0], "error": err[:160]})
    return out


def aside_rounds():
    """소스 aside 수집(scripts/aside_collect.py) 회차 — runs/aside/<시각>/report.json. 미리보기 회차는 뺀다."""
    out = []
    for d in sorted((ROOT / "runs" / "aside").glob("2*/"), reverse=True):
        rep = json.loads(read(d / "report.json") or "[]")
        if not rep or any(i.get("result") == "미리보기" for r in rep for i in r.get("items", [])):
            continue
        n = lambda k: sum(r.get(k, 0) for r in rep)
        out.append({"id": d.name, "new": n("new"), "upgraded": n("upgraded"), "failed": n("failed"),
                    "stopped": sorted({r["source"] for r in rep if r.get("stopped")}),
                    "failures": aside_failures(rep)})
        if len(out) >= 12:
            break
    return out


# ---------- 쓰기 ----------
# 입력값은 모두 검사한다: 글 이름·회차·그림 경로가 폴더 밖을 가리키지 못하게 (2026-10-09 보안 점검)

ID = re.compile(r"^[0-9A-Za-z가-힣][0-9A-Za-z가-힣_.-]{0,80}$")


def safe_id(k):
    if not isinstance(k, str) or not ID.match(k) or ".." in k:
        raise ValueError("잘못된 글 이름")
    return k


def inside(p, base):
    p, base = Path(p).resolve(), Path(base).resolve()
    return p == base or base in p.parents


def brief_path(k):
    p = ROOT / "briefs" / f"{safe_id(k)}.json"
    if not p.exists():
        raise ValueError("설정 없음: " + k)
    return p


def process_path(k):
    p = ROOT / "columns" / f"{safe_id(k)}.process.json"
    return p if p.exists() else None


def image_src(src):
    """머리 그림은 runs/images/ 아래에서 만든 PNG만 받는다."""
    if not isinstance(src, str) or not re.match(r"^runs/images/[^/]+/(?:inline-)?\d{8}-\d{6}/\d{2}\.png$", src):
        raise ValueError("잘못된 그림 경로")
    if not inside(ROOT / src, ROOT / "runs" / "images") or not (ROOT / src).is_file():
        raise ValueError("그림 없음")
    return src


def meta_update(k, **kv):
    p = process_path(k) or brief_path(k)
    d = json.loads(read(p))
    d.update(kv)
    p.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


def tail(f, n=4000):
    try:
        b = Path(f).read_bytes()[-n:]
        return re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", b.decode("utf-8", "ignore"))
    except OSError:
        return ""


def live_of(j):
    """작업마다 지금 쓰이고 있는 파일 — 초안 글자(live.md)·astra 출력(run.log·astra.log)·그림 로그."""
    k, kind = j.get("target", ""), j["kind"]
    cands = []
    if kind in ("write", "revise", "shorten"):
        cands = [*(ROOT / "runs" / "columns" / k).glob("_*/live.md"), *(ROOT / "runs" / "columns" / k).glob("_*/thinking.md"),
                 *(ROOT / "runs" / "columns" / k).glob("_*/run.log")]
    elif kind == "titles":
        cands = [ROOT / "runs" / "titles0" / k / "astra.log"]
    elif kind in ("images", "inline"):
        rounds = sorted((ROOT / "runs" / "images" / k).glob("*/"), key=lambda d: d.stat().st_mtime)
        if rounds:
            cands = [rounds[-1] / "run.log", *rounds[-1].glob("[0-9][0-9].log")]
    cands = [c for c in cands if c.is_file() and c.stat().st_mtime >= j["started"] - 5]
    cands.sort(key=lambda c: c.stat().st_mtime, reverse=True)
    return [{"name": c.relative_to(ROOT).as_posix(), "text": tail(c)} for c in cands[:3]]


def act_titles(a):
    """제목 후보 — 멘토가 메시지를 같이 보내면 받은 그대로 파일로 넘긴다(멘토 2026-10-10: "원할 시 메시지를 같이")."""
    k = a["article"]
    bp = brief_path(k)
    msg = str(a.get("message") or "").strip()
    with LOCK:  # 돌고 있는 회차의 파일을 밀어내지 않게
        if any(j["kind"] == "titles" and j["target"] == k and j["status"] == "running" for j in JOBS.values()):
            raise ValueError("제목 후보를 짓는 중")
    d = ROOT / "runs" / "titles0" / k
    if (d / "astra.md").exists():  # 다시 뽑으면 앞 회차를 남긴다
        n = len(list(d.glob("astra-*.md"))) + 1
        (d / "astra.md").rename(d / f"astra-{n}.md")
        if (d / "message.txt").exists():
            (d / "message.txt").rename(d / f"message-{n}.txt")
    cmd = PIPE + ["--titles", bp.relative_to(ROOT).as_posix()]
    f_ = picked_file(k)
    if f_:  # 원고를 정했으면 그 본문을 읽고 짓는다(2026-10-23 — 제목은 쓴 뒤에)
        cmd = PIPE + ["--titles-body", bp.relative_to(ROOT).as_posix(), f_]
    if msg:
        inbox = d / "inbox"
        inbox.mkdir(parents=True, exist_ok=True)
        f = inbox / (time.strftime("%Y%m%d-%H%M%S") + ".txt")
        f.write_text(msg, encoding="utf-8")
        cmd += ["--message", f.relative_to(ROOT).as_posix()]
    j = start("titles", k, cmd)
    if msg:
        j["message"] = msg  # 도는 동안에도 화면이 보낸 말을 보여 주게
    return j


def act_titles_ui(a):
    """화면에서 누른 제목 후보 — 깊게 읽기가 도는 동안은 거절한다. 읽기가 끝나면 제목 후보가 저절로 이어지므로,
    그 사이에 보낸 메시지 회차가 밀려나거나 이어지는 회차가 막히지 않게 (내부 호출은 act_titles를 바로 부른다)."""
    k = safe_id(a["article"])
    with LOCK:
        if any(j["kind"] == "wiki-pick" and j["target"] == k and j["status"] == "running" for j in JOBS.values()):
            raise ValueError("주제를 고르는 중 — 끝나면 제목 후보가 이어서 나옵니다")
    return act_titles(a)


def act_title(a):
    k, t = a["article"], a["title"].strip()
    b = json.loads(read(brief_path(k)))
    b["title"] = t
    brief_path(k).write_text(json.dumps(b, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"title": t}


def act_write(a):
    k = a["article"]
    return start("write", k, PIPE + [brief_path(k).relative_to(ROOT).as_posix()])


def act_revise(a):
    k, fb = a["article"], str(a["feedback"])
    brief_path(k)
    inbox = ROOT / "runs" / "columns" / k / "inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    f = inbox / (time.strftime("%Y%m%d-%H%M%S") + ".txt")
    f.write_text(fb, encoding="utf-8")  # 멘토 피드백은 받은 그대로 파일로만 넘긴다
    j = start("revise", k, PIPE + ["--revise", brief_path(k).relative_to(ROOT).as_posix(), f.relative_to(ROOT).as_posix()])
    j["message"] = fb  # 도는 동안 대화에 보낸 말이 보이게
    return j


def act_weave(a):
    """사내 맥락 넣어 고쳐 쓰기(2026-10-23) — 넣기로 한 사내 자료 대목을 원고 한 곳에 넣어 다음 과정을 만든다(Claude).
    바탕 원고: 확정한 과정 → 원고로 정한 과정 → 마지막 과정 순. 확정한 글도 된다(새 과정으로 다시 확정)."""
    k = safe_id(a["article"])
    bp = brief_path(k)
    b = json.loads(read(bp) or "{}")
    if not IC.load(b):
        raise ValueError("넣기로 한 사내 자료가 없음")
    if busy(k, ("write", "revise", "shorten")):
        raise ValueError("이 글에서 쓰기가 도는 중")
    art = next(x for x in articles() if x["id"] == k)
    if not art["steps"]:
        raise ValueError("아직 원고가 없음 — 쓰기 전이면 초안이 사내 맥락을 넣는다")
    conf = (b.get("confirmed") or {}).get("step")
    base = art["steps"][conf - 1]["file"] if conf and conf <= len(art["steps"]) else picked_file(k) or art["steps"][-1]["file"]
    j = start("revise", k, PIPE + ["--weave", bp.relative_to(ROOT).as_posix(), base])
    j["message"] = "사내 맥락 넣기"
    return j


def act_images(a):
    k = safe_id(a["article"])
    pp = process_path(k)
    target = json.loads(read(pp))["steps"][-1]["file"] if pp else k
    if pp:  # 확정 칼럼은 원고 파일 이름이 그림 폴더 이름이 된다
        target = Path(target).as_posix()
    extra = []
    if not pp:  # 원고로 정한 과정이 있으면 그 원고로 그린다(2026-10-22 원고 → 그림 → 확정) — 없으면 마지막 과정
        b = json.loads(read(brief_path(k)) or "{}")
        art = next((x for x in articles() if x["id"] == k), None)
        tp = b.get("text_pick") or {}
        if art and tp.get("of") == len(art["steps"]) and 1 <= tp.get("n", 0) <= len(art["steps"]):
            extra = ["--file", art["steps"][tp["n"] - 1]["file"]]
    if a.get("kind") == "inline":
        return start("inline", k, PY + ["scripts/image_candidates.py", "--inline", target, *extra])
    return start("images", k, PY + ["scripts/image_candidates.py", target, *extra])


def act_inline(a):
    """본문 그림 고르기/빼기 — 고른 그림은 확정할 때 그 문단 뒤에 들어간다."""
    k, src, on = safe_id(a["article"]), image_src(a["src"]), bool(a.get("on", True))
    art = next(x for x in articles() if x["id"] == k)
    item = next((it for r in art["inline"] for it in r["items"] if it["src"] == src), None)
    if not item:
        raise ValueError("본문 그림 아님")
    picked = [x for x in art["inlinePicked"] if x["src"] != src]
    if on and len(picked) >= 2:  # 본문 그림은 2장까지(2026-10-22 사용자 결정 — 2장 그려 1~2장 고름)
        raise ValueError("본문 그림은 2장까지 — 하나를 빼고 고르세요")
    if on:
        picked.append({"src": src, "after": item["after"], "anchor": item["anchor"], "name": item["name"]})
    picked.sort(key=lambda x: x["after"])
    meta_update(k, inline=picked)
    reconfirm(k)  # 확정한 뒤 고른 그림도 확정본에 들어가게(2026-12-17 — 고르기만 하면 발행 탭에 안 나왔다)
    return {"inline": picked}


def reconfirm(k):
    """확정한 과정이 마지막이면 확정본을 지금 그림으로 다시 만든다 — 확정 뒤 본문 그림·타이틀 그림을 바꿨을 때.
    확정 뒤 새 과정이 있으면 손대지 않는다(바꿔 확정할 때 들어간다)."""
    art = next((x for x in articles() if x["id"] == k), None)
    conf = ((art or {}).get("confirmed") or {}).get("step")
    if conf and conf == len(art["steps"]):
        act_confirm({"article": k, "step": conf})


def act_inline_move(a):
    """고른 본문 그림의 자리 옮기기(2026-10-29 사용자 — 자동으로 정한 자리를 바꿀 수 있게). 화면이 보고 있는 원고의
    몇째 문단 뒤인지(after)와 그 문단 첫머리(anchor)를 받는다 — 확정할 때도 같은 규칙(첫머리로 찾고, 못 찾으면 번호)으로 넣는다."""
    k, src = safe_id(a["article"]), image_src(a["src"])
    after, anchor = int(a.get("after") or 0), str(a.get("anchor") or "")[:40]
    if after < 1:
        raise ValueError("잘못된 문단 번호")
    art = next(x for x in articles() if x["id"] == k)
    if busy(k, ("write", "revise", "shorten")):
        raise ValueError("이 글에서 쓰기가 도는 중")
    picked = [dict(x) for x in art["inlinePicked"]]
    it = next((x for x in picked if x["src"] == src), None)
    if not it:
        raise ValueError("고른 본문 그림 아님")
    it["after"], it["anchor"] = after, anchor
    picked.sort(key=lambda x: x["after"])
    meta_update(k, inline=picked)
    # 확정한 글도 옮긴다(2026-11-03 사용자) — 확정한 과정이 마지막이면 확정본을 바로 다시 만들고, 확정 뒤 새 과정이 있으면 바꿔 확정할 때 들어간다
    reconfirm(k)
    return {"inline": picked}


def act_length(a):
    """분량 두 가지: full(기본) / half(절반). 절반으로 바꾸면 마지막 과정을 줄여 다음 과정을 만든다."""
    k, mode = safe_id(a["article"]), a.get("mode")
    if mode not in ("full", "half"):
        raise ValueError("잘못된 분량")
    meta_update(k, length=mode)
    art = next(x for x in articles() if x["id"] == k)
    if mode != "half" or not art["steps"] or art["steps"][-1].get("mode") == "절반":
        return {"length": mode}
    pp = process_path(k)
    if not pp:
        return start("shorten", k, PIPE + ["--shorten", brief_path(k).relative_to(ROOT).as_posix()])
    out_dir = ROOT / "runs" / "columns" / k / ("_shorten-" + time.strftime("%Y%m%d-%H%M%S"))

    def after(j):  # 확정 칼럼: 결과를 과정 기록에 다음 과정으로 붙인다 — 비었으면 붙이지 않고 실패로
        text = read(out_dir / "output.md").strip()
        if not text:
            raise ValueError("절반 결과가 비었음")
        f = ROOT / "columns" / f"{k}-절반.md"
        f.write_text(text + "\n", encoding="utf-8")
        d = json.loads(read(pp))
        d["steps"].append({"file": f.relative_to(ROOT).as_posix(), "by": "astra", "mode": "절반"})
        pp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    return start("shorten", k, PIPE + ["--shorten-file", art["steps"][-1]["file"], out_dir.relative_to(ROOT).as_posix()], after)


def act_target(a):
    """대상 독자 고르기 (멘토 2026-10-10: "팀장급이거나 신입사원이거나 사수급이거나") — 설정만 바꾼다.
    다음 제목 후보·쓰기·다시 쓰기부터 이 독자로 쓴다(이미 쓴 과정은 그대로)."""
    k, t = safe_id(a["article"]), a.get("target")
    if t not in TARGETS:
        raise ValueError("잘못된 대상 독자")
    meta_update(k, target=t)
    return {"target": t}


EDIT_MAX = 40000  # 공백 포함 글자 — 칼럼 한 편의 열 배쯤


def blocks(t):
    return [x.strip() for x in re.split(r"\n\s*\n", t) if x.strip()]


def editor_name():
    """사람이 쓴 과정에 붙는 이름 — PC마다 `git config studio.name <이름>`으로 바꾼다. 없으면 '사용자'(2026-10-29 사용자: '멘토'로 뜨지 않게).
    예전 기록의 '멘토'는 그대로 둔다(그때는 멘토가 고쳤다)."""
    return SH.git("config", "studio.name").stdout.strip() or "사용자"


def act_edit(a):
    """직접 편집 — 사람이 고친 원고를 덮어쓰지 않고 사람(editor_name)이 쓴 다음 과정으로 쌓는다
    (멘토 2026-10-10: "과정, 확정에서 뷰어를 에디터로 만들어서 직접 사람이 편집할 수도 있게").
    설정 글은 final-rN.md로 남겨 다음 피드백 반영·절반 줄이기가 이 원고를 바탕으로 이어지게 한다."""
    k = safe_id(a["article"])
    text = str(a.get("text") or "").replace("\r\n", "\n").strip()
    if not text:
        raise ValueError("빈 원고")
    if len(text) > EDIT_MAX:
        raise ValueError("원고가 너무 김")
    with LOCK:  # 같은 글을 AI가 쓰는 중이면 과정 번호가 부딪친다
        if any(j["target"] == k and j["kind"] in ("write", "revise", "shorten") and j["status"] == "running" for j in JOBS.values()):
            raise ValueError("이 글을 쓰는 중 — 끝난 뒤에 고치세요")
    art = next((x for x in articles() if x["id"] == k), None)
    if not art or not art["steps"]:
        raise ValueError("고칠 과정이 없음")
    n = len(art["steps"])
    base = int(a.get("base") or n)
    if not 1 <= base <= n:
        raise ValueError("잘못된 과정 번호")
    src = art["steps"][base - 1]
    if blocks(text) == blocks(src["text"]):
        raise ValueError("바뀐 곳이 없음")
    mode = "직접 편집" if base == n else f"직접 편집 · 과정 {base}에서"
    title = art["title"] or src["title"]  # 제목은 고치는 대상이 아니다(제목 탭에서 astra 후보로)
    body = (f"# {title}\n\n" if title else "") + text + "\n"
    d = ROOT / "runs" / "columns" / k
    d.mkdir(parents=True, exist_ok=True)
    pp = process_path(k)
    if pp:  # 확정 칼럼 기록 — columns/(결과물 자리)에는 쓰지 않고 과정만 하나 늘린다
        f = d / f"edit-{time.strftime('%Y%m%d-%H%M%S')}.md"
        f.write_text(body, encoding="utf-8")
        p = json.loads(read(pp))
        p["steps"].append({"file": f.relative_to(ROOT).as_posix(), "by": editor_name(), "mode": mode})
        pp.write_text(json.dumps(p, ensure_ascii=False, indent=1), encoding="utf-8")
    else:
        r = len(list(d.glob("final-r*.md"))) + 1  # column_pipeline.revise()와 같은 번호 규칙
        (d / f"final-r{r}.md").write_text(body, encoding="utf-8")
        (d / f"by-r{r}.txt").write_text(editor_name(), encoding="utf-8")
        (d / f"mode-r{r}.txt").write_text(mode, encoding="utf-8")
    return {"n": n + 1}


def act_base(a):
    """여기서 이어 쓰기 — 앞 과정 하나를 그대로 다음 과정으로 올린다. 이 뒤의 피드백·편집·절반은 이 원고에서 이어진다(내용은 안 바꾼다)."""
    k = safe_id(a["article"])
    if process_path(k):
        raise ValueError("확정 기준 글에서는 안 됨")
    if busy(k, ("write", "revise", "shorten")):
        raise ValueError("이 글을 쓰는 중 — 끝난 뒤에")
    art = next((x for x in articles() if x["id"] == k), None)
    n = len(art["steps"]) if art else 0
    base = int(a.get("step") or 0)
    if not 1 <= base < n:
        raise ValueError("잘못된 과정 번호")
    src = art["steps"][base - 1]
    title = art["title"] or src["title"]
    d = ROOT / "runs" / "columns" / k
    r = len(list(d.glob("final-r*.md"))) + 1
    (d / f"final-r{r}.md").write_text((f"# {title}\n\n" if title else "") + src["text"].strip() + "\n", encoding="utf-8")
    (d / f"by-r{r}.txt").write_text(editor_name(), encoding="utf-8")
    (d / f"mode-r{r}.txt").write_text(f"과정 {base}에서 이어 감", encoding="utf-8")
    return {"n": n + 1}


def act_restart(a):
    """처음부터 다시 쓰기 — 같은 대화 안에서. 지금까지의 과정은 runs/columns/<글>.try-N/로 옮겨 대화에 접어 두고,
    쓰기 전 단계(제목 고르기·쓰기)로 돌아간다. 제목·원문은 그대로 — 바꾸고 싶으면 그 단계에서 바꾼다."""
    k = safe_id(a["article"])
    if process_path(k):
        raise ValueError("확정 기준 글에서는 안 됨")
    b = json.loads(read(brief_path(k)) or "{}")
    if b.get("confirmed"):
        raise ValueError("확정한 글 — 다시 쓰려면 확정을 풀어야 함")
    if busy(k):
        raise ValueError("이 글에서 작업이 도는 중")
    d = ROOT / "runs" / "columns" / k
    if not d.exists():
        raise ValueError("다시 쓸 과정이 없음")
    n = len(list(d.parent.glob(f"{k}.try-*"))) + 1
    (d / "title.txt").write_text(b.get("title", ""), encoding="utf-8")
    d.rename(d.parent / f"{k}.try-{n}")
    return {"try": n}


def act_hero(a):
    src = image_src(a["src"])
    meta_update(a["article"], hero=src)
    reconfirm(safe_id(a["article"]))  # 확정본에 예전 타이틀 그림(confirmed.hero)이 남아 발행본이 그걸 쓰지 않게(2026-12-17)
    return {"hero": src}


def picked_file(k):
    """원고로 정한 과정의 파일(원고 → 제목 → 그림 → 확정) — 없거나 그 뒤 과정이 바뀌었으면 None."""
    b = json.loads(read(brief_path(k)) or "{}")
    art = next((x for x in articles() if x["id"] == k), None)
    tp = b.get("text_pick") or {}
    if art and tp.get("of") == len(art["steps"]) and 1 <= tp.get("n", 0) <= len(art["steps"]):
        return art["steps"][tp["n"] - 1]["file"]
    return None


def act_emph(a):
    """강조 추천 — 고른 과정의 원고에서 강조할 문장 1~3개를 Claude가 추천한다(2026-11-04 사용자: AI가 추천하고 사람이 고쳐 확정).
    넣는 일은 편집기에서 사람이 한다: 추천을 받아 편집을 열면 고른 문장에 강조가 들어간 채로 열리고, 저장하면 다음 과정으로 쌓인다."""
    k = safe_id(a["article"])
    bp = brief_path(k)
    art = next((x for x in articles() if x["id"] == k), None)
    if not art or not art["steps"]:
        raise ValueError("추천할 원고가 없음")
    n = int(a.get("step") or len(art["steps"]))
    if not 1 <= n <= len(art["steps"]):
        raise ValueError("잘못된 과정 번호")
    return start("emph", k, PIPE + ["--emph", bp.relative_to(ROOT).as_posix(), art["steps"][n - 1]["file"]])


def act_text_pick(a):
    """원고 → 그림 → 확정 단계(2026-10-22). 원고로 정한 과정과 그때의 과정 수를 적는다 — 그 뒤 피드백·편집·절반·다시 쓰기로
    과정이 늘거나 줄면 화면이 저절로 '원고' 단계로 돌아간다. n=0이면 원고 고르기로 되돌림. images_done은 그림 단계를 마쳤는지."""
    k = safe_id(a["article"])
    art = next(x for x in articles() if x["id"] == k)
    if art["kind"] != "brief" or art.get("confirmed"):
        raise ValueError("확정 전 글에서만")
    n = int(a.get("n", 0))
    if n:
        if not 1 <= n <= len(art["steps"]):
            raise ValueError("잘못된 과정 번호")
        first = not (art.get("textPick") or {}).get("n") or (art["textPick"].get("of") != len(art["steps"]))
        meta_update(k, text_pick={"n": n, "of": len(art["steps"])}, images_done=bool(a.get("images_done", False)))
        if first and not a.get("images_done") and not art.get("title") and not busy(k, ("titles",)):
            act_titles({"article": k})  # 원고를 정하면 그 본문으로 제목 후보를 바로 짓는다(2026-10-23)
    else:
        meta_update(k, text_pick=None, images_done=False)
    return {"ok": True}


def act_confirm(a):
    k, n = safe_id(a["article"]), int(a["step"])
    art = next(x for x in articles() if x["id"] == k)
    if not 1 <= n <= len(art["steps"]):
        raise ValueError("잘못된 과정 번호")
    st = art["steps"][n - 1]
    out = ROOT / "columns" / f"{date.today().isoformat()}-{k}.md"
    if not process_path(k):  # 바꿔 확정(2026-11-03) — 다른 날 확정한 예전 확정본·그림이 남아 같은 글이 두 벌이 되지 않게. 그림은 아래서 다시 복사한다
        for f in [*(ROOT / "columns").glob(f"*-{k}.md"), *(ROOT / "columns" / "img").glob(f"*-{k}.png"), *(ROOT / "columns" / "img").glob(f"*-{k}-*.png")]:
            if f != out:
                f.unlink()
    title = art["title"] or st["title"]
    paras = [x for x in re.split(r"\n\s*\n", st["text"]) if x.strip()]
    imgs = {}
    for i, it in enumerate(art.get("inlinePicked", []), 1):
        at = next((j for j, x in enumerate(paras, 1) if it.get("anchor") and x.strip().startswith(it["anchor"][:20])), it["after"])
        dst = ROOT / "columns" / "img" / f"{out.stem}-{i}.png"
        dst.parent.mkdir(exist_ok=True)
        shutil.copyfile(ROOT / image_src(it["src"]), dst)
        imgs.setdefault(min(max(at, 1), len(paras)), []).append(f"![{it['name']}](img/{dst.name})")
    body = "\n\n".join(x + "".join("\n\n" + m for m in imgs.get(j, [])) for j, x in enumerate(paras, 1))
    out.write_text(f"# {title}\n\n{body}\n", encoding="utf-8")
    conf = {"date": date.today().isoformat(), "step": n, "file": out.relative_to(ROOT).as_posix(), "inline": sum(map(len, imgs.values()))}
    # 이 원고가 사내 자료를 썼나(2026-10-23) — 초안 지시에 대목이 들어갔거나, 이 과정까지 '사내 맥락' 과정이 있었으면. 발행 참고자료가 이 표시를 본다
    b_ = json.loads(read(brief_path(k)) or "{}") if not process_path(k) else {}
    if IC.load(b_) and ("[우리 회사 자료 —" in read(ROOT / "runs" / "columns" / k / "_draft" / "prompt.md")
                       or any(x.get("mode") == "사내 맥락" for x in art["steps"][:n])):
        conf["internal"] = True
    if art.get("hero"):
        img = ROOT / "columns" / "img" / f"{out.stem}.png"
        img.parent.mkdir(exist_ok=True)
        shutil.copyfile(ROOT / image_src(art["hero"]), img)
        conf["hero"] = img.relative_to(ROOT).as_posix()
    meta_update(k, confirmed=conf)
    if not process_path(k):
        src_page = json.loads(read(brief_path(k))).get("from_wiki", "")
        if src_page:
            subprocess.run(PY + ["scripts/wiki.py", "--written", src_page, conf["file"]], cwd=ROOT, capture_output=True)
        rule_cands_start(k)
    return conf


# ---------- 규칙 후보(2026-11-03 사용자: 피드백마다가 아니라 확정할 때 그 글의 피드백을 모아 한 번에 · 넣으면 바로 올린다) ----------

def rule_cands_start(k):
    """확정한 글에 피드백이 있고 아직 그 피드백들로 후보를 안 만들었으면 만든다(astra, 20~30초)."""
    import column_pipeline as CP
    d = ROOT / "runs" / "columns" / k
    fbs = [x["n"] for x in CP.feedbacks(d)]
    old = json.loads(read(d / "rule-cands.json") or "null")
    if fbs and (not old or old.get("of") != fbs):
        start("rules", k, PIPE + ["--rule-cands", brief_path(k).relative_to(ROOT).as_posix()])


def rule_cands_view(d):
    """규칙 후보 + 후보마다 그 피드백으로 실제 바뀐 문장(2026-11-03 사용자: 규칙만 보면 판단이 어렵다 — 글에서 어디가 고쳐졌는지 같이)."""
    rc = json.loads(read(d / "rule-cands.json") or "null")
    if not rc or not rc.get("items"):
        return rc
    import column_pipeline as CP
    fbs = {x["n"]: x for x in CP.feedbacks(d)}
    for it in rc["items"]:
        it["shown"] = [{"n": n, "feedback": fbs[n]["feedback"], "changes": fbs[n]["changes"]} for n in it.get("fb", []) if n in fbs]
    return rc


def rule_count():
    import column_pipeline as CP
    return CP.rule_count()


def act_rule_decide(a):
    """규칙 후보 하나를 정한다 — '넣기'면 글쓰기 규칙 파일에 한 줄 더하고(다음 글부터 적용), 글과 함께 올린다."""
    import column_pipeline as CP
    k, i, dec = safe_id(a["article"]), int(a["i"]), str(a.get("d") or "")
    if dec not in ("넣기", "안 넣기"):
        raise ValueError("잘못된 결정")
    f = ROOT / "runs" / "columns" / k / "rule-cands.json"
    res = json.loads(read(f) or "null")
    if not res or not 0 <= i < len(res["items"]):
        raise ValueError("규칙 후보가 없습니다")
    it = res["items"][i]
    if it.get("state"):
        raise ValueError("이미 정한 후보입니다")
    text = re.sub(r"\s+", " ", str(a.get("text") or it.get("rule") or "")).strip()
    if dec == "넣기":
        if not text:
            raise ValueError("넣을 규칙 문장을 적어 주세요")
        if len(text) > 400:
            raise ValueError("규칙이 너무 깁니다 — 한두 문장으로 줄여 주세요")
        CP.add_rule(text, it.get("group") or "문장과 표현")
    it["state"] = {"d": dec, "text": text if dec == "넣기" else "", "by": editor_name(), "at": time.strftime("%Y-%m-%d %H:%M")}
    f.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"article": k, "item": it}


MAIL = re.compile(r"^[^@\s,<>\"]+@[^@\s,<>\"]+\.[^@\s,<>\"]+$")


def confirmed_id(a):
    k = safe_id(a["article"])
    art = next((x for x in articles() if x["id"] == k), None)
    if not art or not art.get("confirmed"):
        raise ValueError("확정한 글만 발행할 수 있습니다")
    return k


def act_publish_build(a):
    """발행 미리보기 — publish/<글>/에 웹 발행본과 메일 캡처용 변형을 만든다(모델 없음, 1초 안팎)."""
    k = confirmed_id(a)
    r = subprocess.run(PY + ["scripts/publish.py", "build", k], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode:
        raise ValueError((r.stderr or r.stdout).strip().splitlines()[-1] if (r.stderr or r.stdout).strip() else "미리보기 실패")
    return json.loads(r.stdout.strip().splitlines()[-1])


def act_publish(a):
    """발행 — 웹(site/ 커밋·푸시 → Vercel) + 이미지 메일(.eml). 메일은 보내지 않고 Outlook에서 열 파일을 만든다."""
    k = confirmed_id(a)
    to, cc = [[x.strip() for x in a.get(f, []) if str(x).strip()] for f in ("to", "cc")]
    if not to:
        raise ValueError("받는 사람을 적어 주세요")
    bad = [x for x in to + cc if not MAIL.match(x)]
    if bad:
        raise ValueError("메일 주소가 아닙니다: " + ", ".join(bad))
    return start("publish", k, PY + ["scripts/publish.py", "release", k, "--to", ",".join(to), "--cc", ",".join(cc)])


def recipients_for(k=None):
    """받는 사람 — git 밖 publish/recipients.json(이 PC에만)에서. 그 글에 쓴 주소 → 마지막에 쓴 주소 → config/publish.json 기본값 순.
    2026-11-18부터 글 설정(briefs/, Public 저장소)에는 주소를 적지 않는다."""
    try:
        r = json.loads(read(ROOT / "publish" / "recipients.json") or "{}")
    except ValueError:
        r = {}
    try:
        c = json.loads(read(ROOT / "config" / "publish.json") or "{}")
    except ValueError:
        c = {}
    x = (r.get(k) if k else None) or r.get("_last") or {}
    return {"to": x.get("to") or c.get("to", []), "cc": x.get("cc") or c.get("cc", [])}


def published_view(pub, k):
    """화면에 줄 발행 기록 — 받는 사람은 이 PC의 기록에서 채운다(글 설정에 남아 있던 옛 주소는 쓰지 않는다)."""
    return {**{f: v for f, v in pub.items() if f not in ("to", "cc")}, **recipients_for(k)} if pub else pub


def publish_settings():
    try:
        c = json.loads(read(ROOT / "config" / "publish.json"))
        return {**recipients_for(), "webBase": c.get("web_base_url", "")}
    except Exception:
        return {"to": [], "cc": [], "webBase": ""}


READER_EVERY = 60  # 초 — 발행 탭이 열려 있어도 DB는 이 간격으로만 읽는다
_reader, _reader_lock = {"at": 0.0, "data": {}}, threading.Lock()


def reader_stats_view():
    """발행 사이트의 조회수·좋아요 {"<글>": {"views", "likes", "days"}} — Supabase 직접 연결(scripts/reader_stats.py).
    닿지 못하거나 표가 아직 없으면 빈 값(화면은 수치 칸을 그리지 않는다)."""
    with _reader_lock:
        if time.time() - _reader["at"] >= READER_EVERY:
            _reader["data"], _reader["at"] = RS.stats(), time.time()
        return _reader["data"]


def reader_chat_view(k):
    """발행 탭의 챗봇 상자 — 켜짐 여부, 준비 상태, 이 글에 들어온 독자 질문(scripts/reader_stats.py chat)."""
    return RS.chat(safe_id(k))


def act_chat_mode(a):
    """챗봇 끄기·시험·켜기 — {"mode": "off"|"test"|"on"}. 모든 글에 바로 적용된다."""
    return {"mode": RS.set_chat_mode(str(a.get("mode") or ""), by=SH.user())}


def act_reader_repair(a):
    """발행 탭 '다시 맞추기' — 발행했는데 DB에 빠진 글(발행 목록·챗봇 근거 자료)을 채운다. 있는 것은 건드리지 않는다."""
    ok, msg = RS.repair()
    _reader["at"] = 0.0  # 수치를 바로 다시 읽게
    if not ok:
        raise ValueError("채우지 못했습니다 — " + msg)
    return {"ok": True, "message": msg}


def act_collect(a):
    """수집. 비우면 소스 aside 수집(scripts/aside_collect.py — Deloitte·BCG·DBR·HBR Korea·McKinsey·Wharton을 Supabase에 저장,
    과거분 백필(설정 backfill_since 이후)도 회차마다 조금씩 — 다 받으면 저절로 '백필 끝')
    → 끝나면 Supabase 받기로 서재에 반영. 적으면 예전처럼 그 요청으로 aside가 글을 찾는다(scripts/collect.py, 작업실 로컬 저장).
    주제 지도 넣기는 잇지 않는다(2026-10-20 — 원문이 수백 편이라 넣기는 '넣기' 버튼으로)."""
    req = str(a.get("request", "")).strip()
    if not req:
        return start("collect", "aside · 소스", PY + ["scripts/aside_collect.py", "--write"], lambda j: act_db_sync({}))
    return start("collect", req[:40], PY + ["scripts/collect.py", req])


ASIDE_EVERY = float(os.environ.get("ASIDE_COLLECT_HOURS", "6")) * 3600  # 소스 aside 수집 간격 — Aside Browser가 켜져 있을 때만
ASIDE_RETRY = 600  # Aside Browser가 꺼져 있을 때 다시 확인하는 간격(초)
LOOPS = STUDIO / "loops.json"  # 주기 실행의 지난 실행 시각 — 서버를 다시 띄워도 간격을 이어 간다(2026-10-21: 재시작마다 돌던 문제)


def last_run(name):
    try:
        return float(json.loads(LOOPS.read_text(encoding="utf-8")).get(name, 0))
    except (OSError, ValueError):
        return 0.0


def mark_run(name):
    try:
        d = json.loads(LOOPS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    d[name] = time.time()
    LOOPS.write_text(json.dumps(d), encoding="utf-8")


def wait_due(name, every):
    """지난 실행에서 every초가 안 지났으면 남은 만큼 기다린다."""
    left = last_run(name) + every - time.time()
    if left > 0:
        time.sleep(left)


def aside_loop():
    time.sleep(120)  # 서버가 켜질 때의 Supabase 받기와 겹치지 않게
    every = max(ASIDE_EVERY, 1800)
    while True:
        ran = False
        try:  # 한 바퀴가 죽어도 반복은 이어 간다(2026-11-20 — 예외 한 번에 자동 수집이 서버를 다시 띄울 때까지 멈췄다)
            wait_due("aside", every)
            if not SH.is_owner():  # 기준 PC만 자동 수집(2026-10-26 — 여러 PC가 같은 사이트를 겹쳐 긁지 않게)
                time.sleep(every)
                continue
            if os.environ.get("DATABASE_URL"):
                ok = subprocess.run(PY + ["scripts/aside_collect.py", "--check"], cwd=ROOT, stdin=subprocess.DEVNULL, capture_output=True,
                                    timeout=300).returncode == 0
                if ok:
                    mark_run("aside")
                    act_collect({})
                    ran = True
        except Exception as e:  # noqa: BLE001
            print(f"aside 자동 수집 반복 실패(10분 뒤 다시): {e}", flush=True)
        if not ran:
            # Aside가 꺼져 있었으면 기록 없이 10분 뒤 다시 본다(2026-11-19 — 예전엔 한 간격(6시간)을 쉬어,
            # PC를 켤 때 서버가 Aside보다 10초 먼저 확인하자 오전 회차가 통째로 빠졌다). DATABASE_URL이 없으면 한 간격.
            time.sleep(ASIDE_RETRY if os.environ.get("DATABASE_URL") else every)


DB_EVERY = float(os.environ.get("DB_SYNC_HOURS", "6")) * 3600  # Supabase 받기 간격 — 지난 실행(loops.json)에서 이만큼 지나면(서버를 다시 띄워도 이어서)


def act_db_sync(_):
    """Supabase 받기 — main 파이프라인이 매일 쌓는 원문을 서재로(scripts/db_sources.py). 반려된 원문은 정리(--prune, 카드 있는 원문은 남김).
    주제 지도 넣기는 이어 붙이지 않는다 — astra를 쓰고 주제 판정은 사람이 보는 일이라 '넣기' 버튼으로."""
    return start("db-sync", "Supabase", PY + ["scripts/db_sources.py", "--sync", "--prune"])


def db_sync_loop():
    every = max(DB_EVERY, 600)
    while True:
        try:  # 한 바퀴가 죽어도 반복은 이어 간다(2026-11-20)
            wait_due("db-sync", every)
            if os.environ.get("DATABASE_URL"):
                mark_run("db-sync")
                act_db_sync({})
                # 발행 사이트의 빈 곳도 함께 채운다(2026-12-18) — 발행 뒤 DB 정리가 실패한 글이 있어도 몇 시간 안에 저절로 고쳐지게
                try:
                    ok, msg = RS.repair()
                    if not ok or "새로 0편" not in msg or "근거 자료" in msg:
                        print(f"발행 사이트 빈 곳 채우기: {msg}", flush=True)
                except Exception as e:  # noqa: BLE001
                    print(f"발행 사이트 빈 곳 채우기 실패: {e}", flush=True)
            else:
                time.sleep(every)
        except Exception as e:  # noqa: BLE001
            print(f"Supabase 받기 반복 실패(10분 뒤 다시): {e}", flush=True)
            time.sleep(600)


# 일일 수집 공백 알림(2026-11-20) — 수집 실패는 GitHub 이슈로 오지만, GitHub가 예약을 아예 띄우지 않은 날은 이슈도 없다.
# Supabase의 collection_runs(수집 묶음이 하루 한 줄씩 남긴다, 시각은 UTC)를 30분마다 읽어, 마지막으로 끝난 수집이
# COLLECT_GAP_HOURS보다 오래됐으면 화면 위 띠로 알린다. 예약이 평소에도 21~24시간 간격에서 ±3시간쯤 흔들려(가장 긴
# 정상 간격 26.7시간, 2026-11) 24시간으로 자르면 헛알림이 난다 — 기본 30시간.
COLLECT_GAP_HOURS = float(os.environ.get("STUDIO_COLLECT_GAP_HOURS", "30"))
COLLECT_WATCH_EVERY = 1800
COLLECT_SEEN = {"checked": 0.0, "lastOk": 0.0, "last": None}


def collect_check():
    """마지막 수집 기록을 읽어 COLLECT_SEEN에 둔다(읽기 전용 연결). 못 읽으면 예외."""
    import psycopg
    from datetime import timezone
    with psycopg.connect(os.environ["DATABASE_URL"], prepare_threshold=None, connect_timeout=20) as c:
        c.read_only = True
        rows = c.execute("SELECT status, started_at, finished_at FROM collection_runs ORDER BY started_at DESC LIMIT 10").fetchall()
    ts = lambda v: v.replace(tzinfo=timezone.utc).timestamp() if v else 0.0
    ok = [ts(r[1]) for r in rows if r[0] == "completed"]
    with LOCK:
        COLLECT_SEEN.update(checked=time.time(), lastOk=max(ok) if ok else 0.0,
                            last={"status": rows[0][0], "started": ts(rows[0][1])} if rows else None)


def collect_gap(now=None):
    """수집이 끊겼으면 {hours, lastOk, failed}, 아니면 None. 확인한 지 오래됐으면(DB에 못 닿음) 모르는 것이니 알리지 않는다."""
    now = now or time.time()
    with LOCK:
        seen = dict(COLLECT_SEEN)
    if not seen["lastOk"] or now - seen["checked"] > 3 * COLLECT_WATCH_EVERY:
        return None
    last = seen["last"] or {}
    if last.get("status") == "running" and now - last.get("started", 0) < 3 * 3600:
        return None  # 지금 수집이 돌고 있다
    hours = (now - seen["lastOk"]) / 3600
    if hours < COLLECT_GAP_HOURS:
        return None
    return {"hours": int(hours), "lastOk": seen["lastOk"], "failed": last.get("status") == "failed"}


def collect_watch_loop():
    while True:
        try:
            if os.environ.get("DATABASE_URL"):
                collect_check()
        except Exception as e:  # noqa: BLE001 — 네트워크가 잠깐 끊겨도 다음 바퀴에 다시 본다
            print(f"수집 기록 확인 실패(30분 뒤 다시): {type(e).__name__}", flush=True)
        time.sleep(COLLECT_WATCH_EVERY)


def owner_only(what):
    """주제 지도를 새로 만드는 일은 기준 PC에서만(2026-10-26 — 두 PC가 같은 카드로 주제를 겹쳐 만들거나 wiki/가 부딪치지 않게)."""
    if not SH.is_owner():
        raise ValueError(f"{what}는 기준 PC({SH.owner()})에서만 합니다 — 기준 PC에서 눌러 주세요. 결과는 1~2분 안에 여기로 받아집니다")


def act_wiki_bundle(_):
    """주제 묶기 — 지난 묶기 이후 새 자동 카드로 메시지 단위 주제(scripts/wiki.py --bundle, astra — 2026-10-23부터)."""
    owner_only("주제 묶기")
    return start("wiki", "주제 묶기", PY + ["scripts/wiki.py", "--bundle"])


def act_wiki_ingest(_):
    owner_only("넣기")
    return start("wiki", "넣기", PY + ["scripts/wiki.py", "--ingest"])


def act_wiki_lint(_):
    """다시 거르기 — 판정 예시가 쌓였을 때 모든 주제를 다시 거른다(Claude)."""
    owner_only("다시 거르기")
    return start("wiki-lint", "다시 거르기", PY + ["scripts/wiki.py", "--refilter"])


def act_wiki_pick(a):
    """주제 카드의 '이 주제로' — 2026-10-22부터 '내 주제로 쓰기'와 같은 원문 확인 단계를 거친다(my_topic.py --topic).
    주제를 고른 글 옵션 하나로 보고: 원문 최대 3편을 끝까지 읽고 확인 + 추천 원문(주제의 나머지 사례 먼저) → 고른 원문 화면 → 제목.
    미리 지어 둔 제목 후보는 제목 탭에 그대로 뜬다. 주제 지도 기록(진행 중 · 쓴 글)은 확인이 끝날 때 남긴다."""
    page = str(a.get("page", ""))
    f = (ROOT / page).resolve()
    if not re.match(r"^wiki/주제/[^/]+\.md$", page) or not inside(f, W.TOPICS) or not f.is_file():
        raise ValueError("잘못된 주제 페이지")
    k = safe_id("m-" + time.strftime("%Y%m%d-%H%M%S"))
    d = MINE / k
    if d.exists():
        raise ValueError("방금 고른 주제가 있음 — 잠시 뒤 다시")
    d.mkdir(parents=True)
    (d / "request.txt").write_text((W.read_topic(f)["thesis"] or W.read_topic(f)["title"]).strip() + "\n", encoding="utf-8")
    start("mine", k, PY + ["scripts/my_topic.py", "--topic", page, "--id", k])
    return {"article": k}


def act_wiki_verdict(a):
    """멘토가 판정을 바꾼다 — 판정 예시에 쌓여 다음 거르기가 따른다. 쓸 만함으로 올리면 제목 후보를 뽑는다(astra)."""
    page, verdict = str(a.get("page", "")), str(a.get("verdict", ""))
    f = (ROOT / page).resolve()
    if not re.match(r"^wiki/주제/[^/]+\.md$", page) or not inside(f, W.TOPICS) or not f.is_file():
        raise ValueError("잘못된 주제 페이지")
    if verdict not in W.VERDICTS:
        raise ValueError("잘못된 판정")
    return start("wiki-verdict", page, PY + ["scripts/wiki.py", "--verdict", page, verdict])


DIRECTOR = ROOT / "scripts" / "director_system.md"
# 진행자(입력창 드롭다운에서 말로 작업을 부탁하는 비상구)는 꺼 둔다(2026-11-19 사용자 결정 — 한 번도 쓰지 않았고,
# 로그인 없는 작업실에서 권한 확인 없이 명령을 실행하는 통로라서). 되살리려면 환경변수 STUDIO_DIRECTOR=1로 서버를 띄운다.
DIRECTOR_ON = os.environ.get("STUDIO_DIRECTOR", "") == "1"


def director_prompt():
    """진행자 지시문 — Windows 셸(Git Bash)에는 python3가 없을 수 있어 작업실을 띄운 파이썬을 그대로 쓰게 한다."""
    t = read(DIRECTOR)
    if sys.platform == "win32":
        t = t.replace("python3 -I", f'"{Path(sys.executable).as_posix()}" -X utf8 -I').replace("aside-win", "aside")
    return t


def act_chat(a):
    if not DIRECTOR_ON:
        raise ValueError("진행자는 꺼져 있습니다 — 쓰려면 STUDIO_DIRECTOR=1로 작업실 서버를 다시 띄우세요")
    k, msg = safe_id(a["article"]), str(a["message"]).strip()
    sess_f = STUDIO / "chat" / "sessions.json"
    sess = json.loads(read(sess_f) or "{}")
    first = k not in sess
    sid = sess.get(k) or str(uuid.uuid4())
    sess[k] = sid
    sess_f.write_text(json.dumps(sess, indent=1), encoding="utf-8")
    log = STUDIO / "chat" / f"{k}.jsonl"
    with open(log, "a", encoding="utf-8") as f:
        f.write(json.dumps({"role": "mentor", "text": msg, "at": time.time()}, ensure_ascii=False) + "\n")
    ctx = f"[지금 보고 있는 글: {k} — 설정 briefs/{k}.json, 결과 runs/columns/{k}/]\n" if not process_path(k) else \
        f"[지금 보고 있는 글: 확정 칼럼 columns/{k}.md — 과정 기록 columns/{k}.process.json]\n"
    cmd = ["claude", "-p", "--model", "opus", "--output-format", "json", "--tools", "Bash,Read,Write,Glob,Grep",
           "--permission-mode", "bypassPermissions", "--append-system-prompt", director_prompt()]
    cmd += ["--session-id", sid] if first else ["--resume", sid]
    cmd += [ctx + msg]

    def after(j):
        raw = read(ROOT / j["log"])
        m = re.search(r"\{.*\}\s*$", raw, re.S)
        res = json.loads(m.group(0)) if m else {"result": raw[-2000:]}
        with open(log, "a", encoding="utf-8") as f:
            f.write(json.dumps({"role": "claude", "text": res.get("result", ""), "cost": res.get("total_cost_usd"),
                                "at": time.time()}, ensure_ascii=False) + "\n")
    return start("chat", k, cmd, after, CC.env())  # 로그인 계정으로 — API 키(크레딧)를 쓰지 않게(2026-12-23)


ACTIONS = {"titles": act_titles_ui, "title": act_title,
           "write": act_write, "revise": act_revise, "weave": act_weave, "images": act_images, "hero": act_hero,
           "confirm": act_confirm, "text-pick": act_text_pick, "collect": act_collect, "db-sync": act_db_sync, "chat": act_chat, "inline": act_inline, "inline-move": act_inline_move, "length": act_length, "target": act_target, "edit": act_edit,
           "wiki-ingest": act_wiki_ingest, "wiki-bundle": act_wiki_bundle, "wiki-lint": act_wiki_lint, "wiki-pick": act_wiki_pick,
           "wiki-verdict": act_wiki_verdict, "mine": act_mine, "mine-swap": act_mine_swap, "mine-internal": act_mine_internal, "mine-more": act_mine_more,
           "mine-ok": act_mine_ok, "mine-take": act_mine_take, "delete": act_delete, "base": act_base, "restart": act_restart,
           "publish-build": act_publish_build, "publish": act_publish, "chat-mode": act_chat_mode, "reader-repair": act_reader_repair, "rule-decide": act_rule_decide, "emph": act_emph}


# ---------- 그림 축소본 ----------

def thumb(rel, w):
    src = (ROOT / rel).resolve()
    if not any(inside(src, ROOT / d) for d in ALLOWED) or not src.is_file():
        return None
    out = STUDIO / "thumbs" / f"{re.sub(r'[^0-9A-Za-z가-힣._-]', '_', rel)}.{w}.jpg"
    if not out.exists() or out.stat().st_mtime < src.stat().st_mtime:
        from PIL import Image
        im = Image.open(src).convert("RGB")
        im.thumbnail((w, w * 2))
        im.save(out, "JPEG", quality=86)
    return out


ALLOWED = ("runs/images/", "columns/", "runs/studio/thumbs/")


HOSTS = set()  # 실행 때 채운다 — 이 서버가 받는 주소


def host_ok(h):
    return (h or "").rsplit(":", 1)[0].strip("[]") in HOSTS


class H(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(DIST), **kw)

    def guard(self):
        if not host_ok(self.headers.get("Host")):
            self.send_error(403)
            return False
        return True

    def log_message(self, *a):
        pass

    def send_json(self, obj, code=200):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b)

    def send_file(self, p, ctype):
        b = Path(p).read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "max-age=3600")
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        if not self.guard():
            return
        u = urlparse(self.path)
        q = parse_qs(u.query)
        try:
            return self.get(u, q)
        except ValueError as e:
            return self.send_json({"error": str(e)}, 400)

    def get(self, u, q):
        if u.path == "/api/state":
            return self.send_json(state())
        if u.path == "/api/jobs":
            with LOCK:
                jobs = sorted(JOBS.values(), key=lambda j: j["started"], reverse=True)[:60]
            return self.send_json(with_stage(jobs))
        if u.path == "/api/source":
            p = q.get("path", [""])[0]
            row = next((r for r in library(full=True) if r["path"] == p), None)
            if not row and p.startswith("excerpts/") and inside(SRC / p, SRC / "excerpts") and (SRC / p).is_file():
                row = {"path": p, "text": front(read(SRC / p))[1]}
            return self.send_json(row or {}, 200 if row else 404)
        if u.path == "/api/chat":
            return self.send_json(chat_log(q.get("article", [""])[0]))
        if u.path == "/api/reader-stats":
            return self.send_json(reader_stats_view())
        if u.path == "/api/reader-questions":  # 발행 탭 '독자 질문' — 모든 글의 질문·날짜별 수·비용 어림
            return self.send_json(RS.chat_all())
        if u.path == "/api/reader-chat":
            return self.send_json(reader_chat_view(q.get("article", [""])[0]))
        if u.path == "/api/log":
            j = JOBS.get(q.get("id", [""])[0])
            if not j:
                return self.send_json({"text": "", "live": []})
            return self.send_json({"text": tail(ROOT / j["log"], 6000), "live": live_of(j), "status": j["status"],
                                   "elapsed": round((j.get("ended") or time.time()) - j["started"])})
        if u.path.startswith(("/docs/", "/wiki-eval/report/")):
            rel = unquote(u.path.lstrip("/"))
            f = (ROOT / rel).resolve()
            if not any(inside(f, ROOT / d) for d in ("docs", "wiki-eval/report")) or not f.is_file():
                return self.send_error(404)
            ctype = {".html": "text/html; charset=utf-8", ".md": "text/markdown; charset=utf-8",
                     ".css": "text/css", ".png": "image/png", ".jpg": "image/jpeg"}.get(f.suffix, "application/octet-stream")
            return self.send_file(f, ctype)
        if u.path.startswith("/publish/"):  # 발행 미리보기·결과물(scripts/publish.py) — publish/<글>/ 안의 파일만
            rel = unquote(u.path[len("/publish/"):])
            k, _, name = rel.partition("/")
            f = (ROOT / "publish" / safe_id(k) / (name or "index.html")).resolve()
            if not inside(f, ROOT / "publish" / k) or not f.is_file():
                return self.send_error(404)
            ctype = {".html": "text/html; charset=utf-8", ".css": "text/css", ".png": "image/png",
                     ".json": "application/json", ".eml": "message/rfc822", ".js": "text/javascript; charset=utf-8"}.get(f.suffix)
            if not ctype:
                return self.send_error(404)
            b = f.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(b)))
            self.send_header("Cache-Control", "no-store")
            if f.suffix == ".eml":
                self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + quote(f"{k}.eml"))
            self.end_headers()
            self.wfile.write(b)
            return
        if u.path.startswith("/img/"):
            rel = unquote(u.path[5:])
            if not rel.startswith(ALLOWED) or ".." in rel or not rel.lower().endswith((".png", ".jpg")):
                return self.send_error(404)
            if not any(inside(ROOT / rel, ROOT / d) for d in ALLOWED):
                return self.send_error(404)
            w = min(int(q.get("w", ["0"])[0] or 0), 2400)
            p = thumb(rel, w) if w else ROOT / rel
            if not p or not Path(p).exists():
                return self.send_error(404)
            return self.send_file(p, "image/jpeg" if w else "image/png")
        if not (DIST / u.path.lstrip("/")).exists():
            self.path = "/index.html"
        return super().do_GET()

    def do_POST(self):
        if not self.guard():
            return
        origin = self.headers.get("Origin")
        if origin and not host_ok(urlparse(origin).netloc):
            return self.send_error(403)
        if not (self.headers.get("Content-Type") or "").startswith("application/json"):
            return self.send_error(415)  # JSON만 — 다른 사이트의 form/text 요청은 브라우저가 사전 확인 없이 못 보낸다
        u = urlparse(self.path)
        name = u.path.removeprefix("/api/")
        if name not in ACTIONS:
            return self.send_error(404)
        n = int(self.headers.get("Content-Length") or 0)
        try:
            a = json.loads(self.rfile.read(n) or b"{}")
            if not isinstance(a, dict):
                raise ValueError("잘못된 요청")
            k = str(a.get("article") or a.get("id") or "")
            other = SH.locked_by_other(k) if k and SH.is_article(k) else None
            if other and name not in ("publish-build",):
                raise ValueError(f"{other.get('user')}님이 이 글에서 작업 중입니다({other.get('kind')}) — 끝나면 다시 해 주세요")
            res = ACTIONS[name](a)
            if name != "publish-build":  # 글이 바뀌었으면 올린다(작업을 띄운 경우는 작업이 끝날 때 한 번 더)
                k = k or (str(res.get("article") or res.get("id") or "") if isinstance(res, dict) else "")
                if k:
                    SH.schedule(k, f"글 {k}: {name}")
            return self.send_json(res)
        except Exception as e:
            return self.send_json({"error": str(e)}, 400)


def tailnet_ips():
    """Tailscale 주소(100.64.0.0/10)만 찾는다 — 같은 공유기(LAN)에는 열지 않는다.
    Windows에는 ip 명령이 없어 tailscale CLI로 묻는다. 둘 다 없으면 localhost에만 붙는다."""
    cmd = ["tailscale", "ip", "-4"] if sys.platform == "win32" else ["ip", "-4", "-o", "addr"]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
    except OSError:
        return []
    ips = re.findall(r"(?<![\d.])(100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.\d+\.\d+)(?![\d.])", out)
    return list(dict.fromkeys(ips))


BUILT = DIST / ".built-from"  # 지금 화면(app/dist)을 어느 코드로 빌드했나 — vite가 빌드할 때 dist를 비우므로 손으로 빌드하면 사라진다


def build_app_if_stale():
    """켤 때 — 받아 온 화면 코드(app/)가 지금 빌드와 다르면 다시 빌드한다(2026-11-20).
    app/dist는 git 밖이라, 그전엔 다른 PC에서 받아 온 화면 변경이 손으로 npm run build를 하기 전까지 보이지 않았다.
    패키지 목록(package-lock.json)도 바뀌었으면 npm install부터. 실패하면 알리고 지금 화면으로 그대로 뜬다. 끄기: STUDIO_NO_BUILD=1"""
    if os.environ.get("STUDIO_NO_BUILD") == "1":
        return
    rev = SH.git("rev-parse", "HEAD:app").stdout.strip()
    lock = SH.git("rev-parse", "HEAD:app/package-lock.json").stdout.strip()
    if not rev:
        return
    try:
        was = json.loads(BUILT.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        was = {}
    if (DIST / "index.html").exists() and was.get("app") == rev:
        return
    npm = shutil.which("npm")
    if not npm or not (ROOT / "app" / "node_modules").is_dir():
        print("화면 코드가 바뀌었지만 npm 또는 app/node_modules가 없어 빌드하지 못했습니다 — setup-windows.cmd(또는 cd app && npm install && npm run build)", flush=True)
        return
    steps = ([["install", "--no-audit", "--no-fund"]] if was.get("lock") and was.get("lock") != lock else []) + [["run", "build"]]
    print("화면 코드가 바뀌어 다시 빌드합니다(잠시만요)…", flush=True)
    t = time.time()
    for args in steps:
        try:
            r = subprocess.run([npm, *args], cwd=ROOT / "app", stdin=subprocess.DEVNULL, capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=900)
        except (OSError, subprocess.TimeoutExpired) as e:
            print(f"화면 빌드 실패(npm {' '.join(args)}): {e} — 지금 화면으로 그대로 띄웁니다", flush=True)
            return
        if r.returncode:
            print(f"화면 빌드 실패(npm {' '.join(args)}) — 지금 화면으로 그대로 띄웁니다. cd app && npm install && npm run build로 확인하세요\n"
                  + (r.stdout + r.stderr).strip()[-800:], flush=True)
            return
    BUILT.write_text(json.dumps({"app": rev, "lock": lock}), encoding="utf-8")
    print(f"화면 빌드됨 · {time.time() - t:.0f}s", flush=True)


CAN_RESTART = os.environ.get("STUDIO_CHILD") == "1"  # 지킴이(supervise) 아래에서 돌 때만 스스로 끝낸다
CODE_WATCH_EVERY = 60


def code_rev():
    return SH.git("rev-parse", "HEAD:scripts").stdout.strip()


BOOT_REV = code_rev()  # 이 프로세스가 실은 서버 코드(scripts/) — 받아 오기 전에 잡아 둔다


def restart_if_code_changed():
    """받아 온 서버 코드(scripts/)가 이 프로세스가 실은 것과 다르면, 도는 작업이 없을 때 끝낸다 — 지킴이가 새 코드로 다시 띄운다.
    git 작업 중(올리기·받아 오기)에는 끝내지 않도록 SH.GIT을 잡고 끝낸다. 화면은 몇 초 뒤 저절로 다시 이어진다."""
    if not CAN_RESTART or not BOOT_REV:
        return
    rev = code_rev()
    if not rev or rev == BOOT_REV:
        return
    with LOCK:
        if any(j["status"] == "running" for j in JOBS.values()):
            return  # 작업이 끝난 뒤 다음 확인 때
    with SH.GIT:
        print("서버 코드가 바뀌었습니다 — 다시 시작합니다", flush=True)
        os._exit(RESTART_CODE)


def code_watch_loop():
    """켜 둔 채로도 새 코드가 적용되게(2026-11-20) — 1분마다: 서버 코드가 바뀌었으면 다시 시작, 화면 코드만 바뀌었으면 다시 빌드."""
    while True:
        time.sleep(CODE_WATCH_EVERY)
        try:
            restart_if_code_changed()
            with LOCK:
                busy = any(j["status"] == "running" for j in JOBS.values())
            app = SH.git("rev-parse", "HEAD:app").stdout.strip()
            if not busy and app and app != code_watch_loop.tried:  # 같은 코드로는 한 번만 시도(실패 알림이 1분마다 되풀이되지 않게)
                code_watch_loop.tried = app
                build_app_if_stale()
        except Exception as e:  # noqa: BLE001
            print(f"코드 변경 확인 실패: {e}", flush=True)


code_watch_loop.tried = ""


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8771
    binds = ["127.0.0.1"] + tailnet_ips()
    HOSTS.update(binds + ["localhost"])
    try:
        servers = [ThreadingHTTPServer((h, port), H) for h in binds]
    except OSError as e:  # 이미 작업실이 떠 있거나 다른 프로그램이 그 포트를 쓴다
        sys.exit(f"포트 {port}을 열 수 없습니다({e}). 이미 작업실이 떠 있지 않은지 확인하거나 다른 포트로 띄우세요"
                 f" (예: start-windows.cmd {port + 10} / python3 -I scripts/studio_server.py {port + 10}).")
    for srv in servers[1:]:
        threading.Thread(target=srv.serve_forever, daemon=True).start()
    print("칼럼 작업실 " + " · ".join(f"http://{h}:{port}" for h in binds), flush=True)
    threading.Thread(target=db_sync_loop, daemon=True).start()
    threading.Thread(target=aside_loop, daemon=True).start()
    threading.Thread(target=collect_watch_loop, daemon=True).start()
    SH.start(lambda: any(j["status"] == "running" for j in JOBS.values()))  # 글 공유 — 받아 오기·올리기(2026-10-26)
    restart_if_code_changed()  # 위에서 한 번 받아 왔다 — 서버 코드가 바뀌었으면 여기서 끝나고 지킴이가 새 코드로 다시 띄운다
    threading.Thread(target=code_watch_loop, daemon=True).start()
    try:  # 받아 온 화면 코드가 지금 빌드와 다르면 다시 빌드
        build_app_if_stale()
    except Exception as e:  # noqa: BLE001 — 빌드 문제로 작업실이 안 뜨면 안 된다
        print(f"화면 빌드 확인 실패: {e}", flush=True)
    if not os.environ.get("DATABASE_URL"):
        print("DATABASE_URL이 없어 Supabase 자동 받기를 건너뜁니다(서재의 'Supabase 받기'도 실패합니다).", flush=True)
    servers[0].serve_forever()
