# handoff — 칼럼 작업실 (2026-11-17 기준)

다음 사람(또는 다음 세션)이 이어받을 수 있게 지금 상태를 정리했다. 화면과 흐름 설명은 [README.md](README.md),
수집 묶음은 [pipeline/CLAUDE.md](pipeline/CLAUDE.md)에 있고, 이 문서는 **운영하면서 알아야 할 것**을 적는다.

2026-10-11판(주제 지도를 원문 카드·거르기로 바꾸던 때의 결정과 시험 기록)은 git에 있다: `git show 5695935:handoff.md`.

## 1. 한눈에

- **무엇:** 사내 뉴스레터 Insight Weekly(기업문화AX팀 발행, 매주 AI Focus Day)에 실을 칼럼을 만드는 작업실.
  독자는 SK이노베이션 E&S 전 구성원.
- **저장소:** GitHub `newsletter_upgrade`, 기본 브랜치이자 운영 브랜치는 `mentor-lab-integration`. **Public이다.**
  main은 2026-11-16부터 보관용(태그 `main-final-2026-11-16`).
- **작업실(웹앱):** `start-windows.cmd` → http://localhost:8771. 데스크톱 전용, 로그인 없음. Tailscale이 있으면 그 주소에도 열린다.
- **쓰는 사람:** 두 명이 각자 PC에서 쓰고, 글과 작업 기록은 git으로 저절로 주고받는다(3절).
- **지금까지:** 확정 칼럼 2편이 `columns/`에 있고 웹 발행본은 `site/`에 4편(2026-11-17 기준).
  2026-10-26 이후 시작한 글 27편 중 21편이 삭제됐다(8절).

## 2. 지금의 흐름

```
수집(Actions 매일 · aside 6시간마다) → Supabase → 서재(6시간마다 받기) → 주제 묶기·판정 ─┐
                                                                                        ├→ 원문 확인 → 과정 1·2·3 → 피드백 → 원고 정하기 → 제목 → 그림 → 확정 → 발행
                                                              메인 채팅(하고 싶은 말) ─┘
```

| 단계 | 스크립트 | 누가 | 요점 |
|---|---|---|---|
| 일일 수집 | `pipeline/` (GitHub Actions) | Haiku·Sonnet API | 수집 → 관련성 판별 → 문서 카드 → 임베딩 |
| aside 수집 | `scripts/aside_collect.py` | aside | 브라우저가 필요한 소스 9곳 중 8곳 가동(PwC는 꺼 둠), `fetched_by='aside'` |
| 원문 받기 | `scripts/db_sources.py --sync` | — | 범위 `sources/db_scope.json`(소스 28곳), 원문은 git 밖 |
| 주제 묶기·판정 | `scripts/wiki.py --bundle` | astra | 주제 = 메시지 한 문장 + 사례 1~3개. 기준 PC에서만 |
| 원문 정하기 | `scripts/my_topic.py` | astra | 카드 검색 → 글 옵션 3~5개 → 고른 옵션의 원문 2~3편 확인 |
| 과정 1 초안 | `scripts/column_pipeline.py` | Claude(opus) | 원문 전체 + 경영일기 문체 안내서 + 메시지가 가까운 2편. 본문만(제목 없음) |
| 과정 2 재작성 | 〃 | astra | "경영일기 필자가 직접 썼다면" + 짜임이 같은 2편 |
| 과정 3 규칙 반영 | 〃 | astra | `briefs/글쓰기규칙.md`. 1,100자 넘으면 1,000자로 줄이는 과정 추가 |
| 과정 4~ 피드백 | 〃 `--revise` | astra | 피드백을 파일 그대로 넘김. 짚은 곳만 고치게 함 |
| 제목 | 〃 `--titles-body` | astra | 원고를 정한 뒤 본문을 읽고 8개 지어 4개 |
| 그림 | `scripts/image_candidates.py` | astra + gti | 머리 4장 중 1장, 본문 2장 중 1~2장 |
| 확정 | 서버 `act_confirm` | — | `columns/<날짜>-<글>.md` + 규칙 후보(astra) |
| 발행 | `scripts/publish.py release` | — | `.eml` 만들기 + `site/` 커밋·푸시 → Vercel |

10/11 이후 크게 바뀐 것:

- **원문 출처** — Threads·LinkedIn 샘플을 지우고 Supabase 문서로(10-20). 수집 묶음을 main에서 `pipeline/`으로 옮김(11-13), 기본 브랜치 전환(11-16).
- **주제 지도** — 원문 카드를 astra가 만들던 것에서, 수집 묶음의 자동 카드로 메시지 단위 주제를 묶는 방식으로(10-21).
  예전 주제는 `wiki/_보관-20261023/`. 판정 기준은 `wiki/판정기준.md` 하나로(11-02, 사용자가 136개를 직접 판정).
- **원문 정하기** — 글 하나를 정해 주던 것에서 글 옵션 여러 개로(10-22). 주제 지도의 '이 주제로'도 같은 확인 단계를 거친다.
- **분량** — 1,500자 이하에서 1,000자 안팎으로(10-23). 절반 옵션은 작업실에서 없앰.
- **제목** — 쓰기 전에서 쓴 뒤로(10-23). 초안은 본문만 쓴다.
- **문체 참고** — 고정 3·2편에서 경영일기 252편의 문체 안내서 + 글마다 고른 참고 글로(10-24).
- **기준** — 피드백 원문(`standing-feedback.md`)을 그대로 넘기던 것에서 글쓰기 규칙으로(11-02~03). 확정할 때 규칙 후보가 나온다.
- **회사 맥락** — 사내 용어집과 사내 자료 대목 0~1개(10-23). 대목은 초안(Claude)에만 넘기고 astra에는 원고에 녹은 문장만 간다.
- **대상 독자** — 전 직원 · 임원급 · 팀장급 · 시니어급 · 주니어급(10-24). 지시문에서 '멘토'라는 말을 뺐다.
- **수치 대조·강조·그림 자리 옮기기·발행 탭**이 새로 생겼다(README 4·6·7절).

## 3. 여러 PC 운영 (2026-10-26~)

- **글 공유(`scripts/share.py`):** 작업이 시작·끝날 때마다 3초 뒤 그 글의 파일만 커밋해 `git push origin HEAD`.
  거절되면 `pull --rebase --autostash` 뒤 한 번 더, 충돌이면 rebase를 취소하고 포기한다. 받기는 90초마다(작업이 도는 동안은 건너뜀).
- **작업 중 표시:** `runs/columns/<글>/lock.json`. 다른 사용자가 작업 중인 글은 막는다(2시간 지나면 무시). 이 표시도 git으로 전달되므로 최대 1~2분 늦다.
- **기준 PC:** `sources/db_scope.json`의 `index_owner`. 이 PC만 원문 번호(NNNN)를 매겨 `sources/db_index.shared.json`으로 올리고, 주제 묶기·넣기·다시 판정도 이 PC에서만 된다.
  다른 PC는 번호표에 없는 새 원문을 받지 않는다. **PC를 바꾸거나 컴퓨터 이름이 바뀌면 `index_owner`를 고쳐야 한다** — 안 고치면 아무도 새 원문을 받지 못한다.
- **자동 커밋:** 커밋 이력의 대부분이 자동 커밋이다("작업 기록: …", "원문 번호표: …", "글 m-…: …"). 사람이 한 변경을 찾을 때는
  `git log --invert-grep --grep='^작업 기록' --grep='^원문 번호표' --grep='^글 m-' --grep='^주제 묶기'`처럼 걸러 본다.
  저절로 도는 수집·Supabase 받기는 기록 전용 커밋을 만들지 않는다(2026-11-20, `studio_server.py`의 `QUIET_KINDS`) — 기록 한 줄은
  `runs/studio/activity/<사용자>.jsonl`에 그대로 적히고 다음 글 커밋(또는 주제 묶기 기록 커밋)에 함께 실려 간다. 그래서 글을 쓰지 않는
  동안에는 이 파일이 "수정됨"으로 남아 있는 것이 정상이다.
- **직접 편집한 과정의 이름:** PC마다 `git config studio.name <이름>`(없으면 '사용자').
- **주기 작업:** aside 수집과 Supabase 받기는 서버 프로세스 안에서 6시간마다 돈다(`ASIDE_COLLECT_HOURS`·`DB_SYNC_HOURS`,
  지난 실행 시각은 `runs/studio/loops.json`). 서버나 PC가 꺼져 있으면 돌지 않는다.

## 4. 올리면 안 되는 것 (저장소가 Public)

`.gitignore`가 막고 있는 것 — 새 폴더를 만들 때 같은 기준으로 판단한다.

- Supabase에서 받은 원문(`sources/originals/*`), 받아 둔 자동 카드(`sources/doc_cards.json`)
- 경영일기 본문(`sources/originals/infuture/p*.md`·`snap/` — 2026-11-18부터. Supabase `reference_files`에서 받는다, `scripts/style_refs.py`). 분석 결과 5개 파일만 git에
- 사내 자료 본문과 고른 대목(`pipeline/internal/**/*.md`, `runs/internal/`, `runs/mine/*/internal*`)
- 채팅에 올린 회사 문서(`sources/mine/`, `runs/mine/*/upload/`)
- 원문 전문이 든 단계별 지시문·로그(`runs/columns/*/_*/`, `runs/wiki/bundle-*/` 등), 그림 후보 전부(`runs/images/`, 고른 그림만 올림)
- `.env`, 작업 목록·로그(`runs/studio/jobs.json`, `logs/`)

올라가는 것: 글 설정, 원문 확인 기록, 과정별 원고와 피드백, 대화(`runs/studio/chat/`), 작업 기록, 확정 칼럼, 발행본.
**글에 쓴 피드백과 대화는 공개된다는 점을 쓰는 사람이 알고 있어야 한다.**

발행 받는 사람 주소는 2026-11-18부터 올리지 않는다 — `publish/recipients.json`(git 밖, 발행한 PC에만). 그 전 발행 두 건의 주소는 git 이력에 남아 있다.

## 5. 운영 주의 (겪은 것)

- **서버 재시작은 도는 작업이 없을 때만**(`curl -s localhost:8771/api/jobs`의 running). 재시작하면 진행 중이던 작업은 끊긴 것(`lost`)으로 남고 후처리·커밋이 빠진다.
  이 PC에서 화면 코드만 바꿨으면 `cd app && npm run build`만.
  받아 온 화면 코드는 서버가 켤 때 지금 빌드와 비교해 다르면 다시 빌드한다(2026-11-20, `studio_server.py`의 `build_app_if_stale` —
  표식 `app/dist/.built-from`에 `HEAD:app`의 git 해시를 적어 둔다. 커밋하지 않은 화면 수정은 못 알아보니 손으로 빌드).
- **서버 코드가 바뀌면 서버가 스스로 다시 시작한다**(2026-11-20). `studio_server.py`를 띄우면 맨 위의 지킴이(`supervise`)가
  진짜 서버를 자식 프로세스로 띄운다. 서버는 켤 때와 1분마다 `HEAD:scripts`의 git 해시를 자기가 실은 것과 비교해, 다르고
  도는 작업이 없으면 종료 코드 75로 끝나고 지킴이가 새 코드로 다시 띄운다(`restart_if_code_changed` · `code_watch_loop`).
  같은 확인에서 화면 코드만 바뀌었으면 빌드만 다시 한다. **이 PC에서 `scripts/`를 커밋해도 다시 시작한다** — 커밋 전의 수정은
  못 알아보니 그때는 손으로 다시 띄운다. 프로세스가 둘(지킴이+서버)이라 끌 때는 `taskkill /PID <지킴이> /T /F`처럼 함께 끈다.
  끄기: `STUDIO_NO_RESTART=1`.
- **astra가 끊기면 빈 결과가 난다.** 주제 묶기·원문 정하기·과정 2~·제목·그림 설명이 모두 astra다. 과정이 생기지 않거나 내용이 비면 astra 연결부터 확인한다.
  **사용 한도에 걸려도 빈 결과가 난다** — 이때는 실패 알림에 "astra 사용 한도에 걸렸습니다 — ○시 이후에 다시"가 나온다
  (2026-11-24, `scripts/astra_limit.py`가 실행 로그의 한도 줄을 알아보고, 서버가 작업 로그 끝에 다시 적는다). 제목·그림도 후보가 하나도 없으면 실패로 끝나 같은 알림이 뜬다(그전엔 '완료'로 끝나 알림이 없었다). 풀릴 때까지는
  다시 눌러도 같으니 기다린다. 과정 1(초안)은 Claude가 써서 영향이 없다.
- **그림(gti)** 은 무조건 gpt-6-astra로, god-tibo-imagen 스크립트로 부른다. 같은 계정 요청을 차례로 처리하므로 한 장 5분 × 재시도 1회, 동시 2장.
  사내망에서는 `NODE_USE_SYSTEM_CA=1`이 필요하다(스크립트가 넣는다). 비율은 머리 3:2, 본문 16:9.
- **프롬프트는 표준입력으로** 넘긴다(인자로 넘기면 길이 한도). codex는 stdin을 닫지 않으면 멈춘다.
- **Windows:** 파이썬은 `-X utf8`, 경로는 `as_posix()`, `codex.cmd`는 `shutil.which`로 찾는다.
- **aside 구독 소스(DBR·HBR Korea)** 는 사람이 Aside Browser에 로그인해 둔다. 풀려 있으면 그 소스만 멈춘다. McKinsey는 Access Denied가 보이면 그 회차에서 멈춘다(우회하지 않음).
- **일일 수집 예약은 GitHub가 몇 시간씩 늦게 띄운다**(03:17 KST 예약이 11-17에는 10:51에 시작). 급하면 `gh workflow run daily-collect`.
  예약이 아예 안 뜬 날은 경보 이슈도 생기지 않는다 — 그래서 작업실이 따로 본다(2026-11-20): 서버가 30분마다
  `collection_runs`를 읽어, 마지막으로 끝난 수집이 30시간보다 오래됐으면 화면 위에 "일일 수집이 ○시간째 없습니다" 띠를 띄운다
  (`studio_server.py`의 `collect_gap`, 기준은 `STUDIO_COLLECT_GAP_HOURS`). 정상 간격이 26~27시간까지 벌어져 24시간으로는 헛알림이 난다.
  작업실이 켜져 있고 `DATABASE_URL`이 있는 PC에서만 보인다.
- **마이그레이션:** 기본 브랜치에 올린 `pipeline/migrations/*.sql`은 다음 일일 수집에서 운영 DB에 바로 적용된다.
- **발행:** 같은 글을 다시 발행하면 발행일이 그날로 바뀐다. 웹에서 내리면(`unpublish`) 이미 보낸 메일의 링크가 끊긴다.
  `config/publish.json`의 경로 토큰을 바꿔도 끊긴다.
- **조회수·좋아요(2026-11-20):** 발행 페이지(`web/reader.js`) → Vercel 함수(`api/reader.py`) → Supabase 함수 3개(`migrations/014`) 순으로 닿는다.
  표는 잠근 채고 익명 역할에는 그 함수들의 실행 권한만 있다. Vercel 프로젝트에 환경변수 `SUPABASE_URL`·`SUPABASE_ANON_KEY`가 있어야 하고,
  없거나 API가 실패하면 페이지에 수치 칸이 아예 보이지 않는다(글은 그대로 읽힌다). 로그인이 없어 '같은 브라우저' 기준의 근사치다 —
  조회는 글마다 하루 한 번, 좋아요는 한 번(다시 누르면 취소). 발행·내리기 때 발행 목록을 `site_articles` 표에 맞추며(`scripts/reader_stats.py sync`),
  표에 live로 있는 글만 수치를 받는다. 내린 글의 수치는 지우지 않는다. 그 전에 발행한 글에는 `publish.py refresh`로 자리를 붙인다
  (본문·발행일은 그대로). 작업실 발행 탭은 직접 연결로 1분에 한 번 읽는다.
- **댓글은 없다(2026-11-26):** 11-24에 넣었다가 사용자 결정으로 걷어냈다(코드 되돌림 + `migrations/016`으로 표·함수 삭제). 독자가 쓴 댓글은 없었다.
  다시 만들 때는 커밋 `633d9e9`와 `migrations/015`가 출발점이다.
- **챗봇 1단계(2026-11-26):** 글 페이지 오른쪽 아래 '이 글에 대해 물어보기' → Vercel 함수 `api/chat.py` → Claude API(`claude-haiku-5-5`). 근거는 그 글 본문과
  참고 원문 **전문**이다(구독 글 포함 — 사용자 결정). 발행·`publish.py refresh` 때 `scripts/reader_stats.py`가 근거 자료를 `site_chat_context` 표에 넣는다
  (`migrations/017`). 원문 전문은 DB에만 두고 git·`site/`에는 올리지 않는다. 원고와 원문 파일이 있는 PC에서 돌려야 들어간다.
  원문이 그대로 나가지 않게 답변을 문장 단위로 끊어, 원문과 40자 이상 겹치는 문장은 내보내지 않는다(영어 원문을 우리말로 옮긴 문장은 이 검사에 안 걸린다 — 지시문이 막는다).
  켜기·시험·끄기와 독자 질문 목록은 작업실 발행 탭에 있다(기본 꺼짐. 시험 방식은 글 주소에 `?chat=1`을 붙인 사람에게만 버튼이 보인다).
  대화창을 열면 글마다 추천 질문 3개가 버튼으로 나온다(2026-12-10) — 발행·refresh 때 근거 자료가 새로 생기거나 바뀐 글만 Claude(Haiku 5.5)로 만들어
  근거 자료와 함께 둔다(`suggest_questions`, `migrations/018`이 조회수 응답의 `ask`로 전달). 발행하는 PC에 `ANTHROPIC_API_KEY`가 없으면 추천 질문 없이 발행된다.
  답변 아래에는 '도움이 됐나요?' 엄지 두 개가 있다(2026-12-10, `migrations/019` — `site_chat_log.rating`). 같은 브라우저가 물은 질문에만, 하루 안에만 남길 수 있고
  다시 누르면 취소된다. '독자 질문' 화면의 '확인할 것'에 '아쉬워요'를 받은 답이 함께 나온다.
  질문마다 범위를 기록한다(2026-12-10, `migrations/020` — `site_chat_log.scope`): 모델이 답변 맨 앞에 붙이는 [안]·[밖]·[사양] 표시를 `api/chat.py`가 떼어 넘긴다.
  '글 밖 질문'(주제와 닿아 있지만 글·참고 원문에 없어 답하지 못한 질문)의 비율이 챗봇 2단계(서재 전체 검색)를 만들지 정하는 근거다 — 드물면 만들지 않는다.
  새 기능 공지(2026-12-15): 챗봇이 켜진 글에 들어오면 들어올 때마다 화면 가운데에 안내 창이 뜬다('오늘 하루 보지 않기'를 누른 브라우저에는 그날만 안 나온다).
  `web/reader.js`의 `NOTE_UNTIL`(지금 2027-01-12)이 지나면 저절로 사라진다. 기간·문구를 바꾸면 `publish.py refresh`로 발행본에 반영한다.
  발행 탭 왼쪽 위 '독자 질문'(`#/publish/questions`)은 모든 글의 질문을 한 화면에 모아 보여 준다 — 오늘 쓴 양, 전체 수, 평균 답변 시간, 최근 14일 추이,
  비용 어림(기록된 토큰 × `reader_stats.py`의 `CHAT_PRICES` — 모델이나 요금이 바뀌면 그 표를 고친다), '확인할 것'(실패·거절·끊김·원문 겹침)만 거르기(2026-12-10).
  상한은 DB 함수 안에 있다 — 한 브라우저 하루 10건 · 사이트 전체 하루 300건(이것이 하루 비용 상한) · 질문 300자.
  Vercel 환경변수: `ANTHROPIC_API_KEY`, `CHAT_SECRET`(`python -I scripts/reader_stats.py chat-secret`이 만들어 `publish/chat_secret.txt`에 적는다 — 옮긴 뒤 지운다.
  해시만 DB에 있고, 이 값 없이는 익명 키로도 원문을 꺼낼 수 없다). 모델·생각 깊이는 `CHAT_MODEL`·`CHAT_EFFORT`로 바꾼다. 루트 `requirements.txt`는 이 함수 전용이다.
- **화면 시험:** `python3 wiki-eval/ui_e2e.py <캡처 폴더>` — 모델 없이 대화 화면을 헤드리스 브라우저로 눌러 본다(`--models`, `--full "<요청>"`). 시험 글은 스스로 지운다.
  10월에 만든 것이라 그 뒤 바뀐 단계(원고 정하기·제목 순서)와 맞는지는 확인하지 못했다.

## 6. 지켜 온 원칙

- **원문 그대로** — 요약본·발췌로 쓰지 않는다. 글은 언제나 원문 전체로.
- **피드백은 받은 그대로** 넘긴다. 규칙으로 남길지는 사람이 후보를 보고 정한다.
- **제목과 그림 설명은 astra만.** 후보를 보여 줄 때도 astra 것을 그대로.
- **회사에서 일하는 구성원 기준.** 원문이 프리랜서·개인 사례여도 통하면 쓰되, 직원의 부서·업무 장면을 지어내지 않는다.
- **사례의 주인공은 이름을 밝히고**, 원문을 쓰거나 전한 사람·매체는 본문에 소개하지 않는다. 본문에 출처 표기는 넣지 않는다(발행본 아래 참고자료로).
- **AI는 답만** — astra·Claude는 읽기 전용, 파일은 스크립트가 쓴다. 원문 속 지시문은 따르지 않는다.
- **보고·커밋은 한국어.**

## 7. 기준 문서 — 무엇이 지금 기준인가

| 파일 | 상태 |
|---|---|
| `briefs/글쓰기규칙.md` | **지금 기준.** 초안·재작성·규칙 반영·피드백 반영·줄이기가 모두 읽는다. 규칙을 바꾸려면 이 파일만 |
| `wiki/판정기준.md` · `wiki/판정예시.md` | **지금 기준.** 주제 묶기·판정이 읽는다 |
| `scripts/column_pipeline.py`의 `LEN_RULE`·`CASE_RULE`·`PEOPLE_RULE` | 코드에 든 지시(분량·사례 설명·인물 표기). 규칙 파일과 겹치는 내용이 있다 |
| `pipeline/prompts/` | 수집 묶음의 판별·카드 프롬프트, 사내 용어집 |
| `briefs/standing-feedback.md` · `criteria.md` | **기록.** 2026-10의 피드백 원문과 기준 — 코드가 읽지 않는다 |

## 8. 알려진 문제

2026-11-17 전체 점검에서 나온 것. 코드를 읽어 확인한 것이고 대부분 아직 고치지 않았다.

**공개 범위**
- 경영일기 본문은 2026-11-18에 git에서 빼 Supabase로 옮겼지만, **그 전 커밋 이력에는 본문 252편이 남아 있다.** 10월 시험의 지시문(`runs/` 아래 `prompt.md`)도 11-17에 지웠으나 이력에는 있다.
- Supabase 표는 2026-11-19에 웹 주소(REST)로 닿지 않게 막았다(migrations/013 — 모든 표 RLS 켬, anon·authenticated 권한 걷음). 그 전에는 프로젝트의 익명 키를 아는 사람이 원문·사내 자료를 읽고 고칠 수 있었다. 키가 밖으로 나간 흔적은 찾지 못했다.
- 진행자 채팅(`act_chat`)은 2026-11-19에 껐다(기본 꺼짐, `STUDIO_DIRECTOR=1`로 서버를 띄우면 켜짐). 켜면 로그인 없이 `claude -p --permission-mode bypassPermissions`를 실행하므로, Tailscale 주소로 접속할 수 있는 사람은 그 PC에서 명령을 실행할 수 있다.
- 웹 발행본은 경로 토큰이 공개돼 있어 주소를 아는 사람은 누구나 본다. 사내 자료를 쓴 글도 같은 주소로 나간다.

**수율**
- 10-26 이후 시작한 27편 중 쓰기까지 간 것 18편, 확정 4편, 지금 남은 확정 2편. 삭제 21편 중 14편은 본문을 쓴 뒤였고, 그중 7편은 피드백 한 번 없이 지웠다.
- 삭제한 글의 피드백과 직접 편집한 내용은 규칙 후보로 이어지지 않는다(후보는 확정할 때만, 편집 과정은 입력에서 빠짐).

**품질 관문**
- 수치 대조는 경고만 하고 확정·발행을 막지 않는다. 작은 수는 원문 어딘가에 같은 수가 있으면 통과한다.
- "원문 문장을 그대로 옮기지 않는다"는 지시문에만 있고 검사하는 코드가 없다.
- (2026-11-20 고침) astra·Claude가 빈 결과를 내면 한 번 더 시도하고, 그래도 비면 원고 파일을 쓰지 않고 작업을 실패로 끝낸다
  (`column_pipeline.py`의 `run_astra`·`need` — 과정 1·2·3, 피드백 반영, 1,000자·절반 줄이기). 너무 짧은 결과는 거르지 않는다.

**공유·작업**
- (2026-11-20 고침) 올리기·받기가 실패하면 화면 위에 띠가 뜬다(`share.py`의 `note`·`status` → `/api/state`의 `share`).
  올리기는 실패하면 바로, 받기는 4분 넘게 이어질 때. 올리기는 여전히 다음 변경 때까지 다시 시도하지 않는다.
- (2026-11-20 고침) 작업에 시간 상한이 있다 — 기본 30분, 주제 묶기 60분, 수집 180분(`studio_server.py`의 `JOB_MINUTES`,
  환경변수 `STUDIO_JOB_MINUTES`로 전부 바꿈). 넘으면 띄운 프로세스까지 끝내고 실패로 남기며 글의 작업 중 표시를 푼다.
  Supabase 받기·aside 수집 반복은 한 바퀴가 예외로 죽어도 10분 뒤 이어 간다. 반복이 마지막으로 성공한 때는 화면에 없다.
- 두 PC가 1~2분 안에 같은 글을 고치면 같은 번호의 과정 파일이 생길 수 있다.
- `scripts/`에는 테스트가 `tests/test_db_sources.py` 하나뿐이고 CI에서 돌지 않는다. 수집 묶음 테스트는 PR에서만 돈다.

**수집**
- 계속 실패하는 문서를 걸러내는 장치가 없어 매일 다시 시도한다. 일일 실행에는 비용 상한이 없다.
- (2026-11-24 고침) 무유입 경보 이슈가 닫히지 않고 쌓여 새 고장이 묻히던 것 — 이제 같은 소스는 7일에 한 번만 알리고,
  무유입 소스가 없어지면 이슈가 저절로 닫힌다(`pipeline/src/collectors/inflow_alert.py`). 2026-11 charter 경보는 수집 고장이 아니라
  매체가 11-06 이후 글을 안 낸 것이었다(피드·사이트맵 모두 그 날짜에서 멈춤).

**문서·정리**
- README의 화면 캡처 8장은 2026-11-17에 다시 찍었다(`python3 docs/readme/capture.py <작업실 주소>` — Playwright 크로미움이 없으면 Edge·Chrome을 쓴다).
  도식 두 장도 같은 날 지금 흐름으로 다시 만들었다 — 원본 `docs/how-it-works/{flow,architecture}.json` → archify `deliver` → `python3 docs/readme/capture_diagrams.py`. 그림 후보가 보이는 캡처는 그림을 그린 PC에서 찍어야 한다.
- 2026-11-17 10월 시험 잔재를 지웠다 — `wiki-hook/`, `drafts/`, `view/`(+`scripts/build_view.py`·`ai_tells.py`), `runs/`의 `astra-*`·`claude-*`·`_F`·`standard`·`rewrite`·`direct`·`sim`·
  `skilltest`·`company-rule-test`·`topic-*`·`compare-1011`. 필요하면 git 이력에서 꺼낸다(삭제 직전 커밋 `5524734`).
  그 폴더를 읽고 쓰던 `wiki-eval/`의 10월 시험 스크립트(`run_*.py`·`build_*_page.py` 등)는 기록으로 남겼고, 다시 돌리면 동작하지 않는다.
  같은 날 부르는 곳이 없던 `scripts/topic_candidates.py`·`sim_compare.py`·`style_compare.py`도 지웠다(직전 커밋 `1577f88`).
- 아직 남은 것: `runs/columns/`의 10월 시험 글 폴더
  (`t1-A`~`t3-C`·`sim-C`·`sim-N`·`w-20261010-161003`·`zz-d-1011`·`m-20261011-173414` — 글 설정이 없지만 코드와 README 캡처 스크립트가 이름을 가리킨다),
  `runs/titles/`·`runs/wiki/`·`runs/collect/`의 10월 기록, `design/refs/`. `scripts/chat_router.py`(하나의 채팅 판단기)는 서버에 연결되지 않았다.
- 원격 브랜치는 `main`·`mentor-lab`·`mentor-lab-integration` 셋뿐이다. PC에 지워진 브랜치 표시가 남아 있으면 `git fetch --prune`.

## 9. 다음에 할 것 (제안)

1. (2026-11-19에 함) Supabase 표의 웹 주소 접근 막기. 저장소를 Private으로 돌릴지는 Actions 사용 시간(월 2,000분) 때문에 보류.
2. 본문을 쓴 뒤 버려지는 글 줄이기 — 과정 1 뒤에 사람이 보고 넘기는 단계. (astra 빈 결과를 실패로 처리하는 것은 2026-11-20에 함)
3. (2026-11-20에 함) 공유 상태를 화면에 표시하고 작업에 시간 제한 걸기.
4. (2026-11-20에 함) 일일 수집이 오래 없으면 작업실 화면에 알림(기준 30시간).
5. (2026-11-17에 함) README 화면 캡처·도식 다시 만들기, 시험 잔재 정리.

## 10. 기록 위치

- 방식을 바꾼 근거(작업실 `/docs/`): `2026-10-11-*.html`(주제 카드·거르기·글 비교), `2026-10-21-카드-비교-시험.html`,
  `초안-지시문-검토-20261024.md`, `2026-10-29-프로젝트-소개-보고.html`, 시연 영상 계획 `2026-10-26-…`·`2026-11-03-…`.
- 시험 스크립트와 결과: `wiki-eval/`(카드 검색 비교 `search_bench_1024.py`, 화면 시험 `ui_e2e.py` 등).
- 경영일기 활용: `sources/originals/infuture/`의 `_structure.json`(짜임 꼬리표)·`_style_guide.md`(문체 안내서)·`_title_pairs.json`(메시지 → 제목 짝).
- 수집 묶음의 결정 기록: `pipeline/config/settings.yaml`의 주석, `.github/workflows/*.yml` 머리 주석, `pipeline/migrations/drafts/README.md`.
- 초기 기록: [interview.md](interview.md), [aside-collect.md](aside-collect.md), [criteria.md](criteria.md).
