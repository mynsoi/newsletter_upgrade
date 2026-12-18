export type Source = {
  path: string;
  site: string;
  siteName: string;
  tier?: string;
  url: string;
  author: string;
  headline: string;
  title: string;
  date: string;
  reactions: string;
  chars: number;
  excerpt: string;
  text?: string;
};

export type Step = {
  n: number;
  file: string;
  by: string;
  title: string;
  text: string;
  chars: number;
  feedback: string;
  mode: string;
  at: number;
  numCheck?: {
    total: number;
    missing: { num: string; sentence: string }[];
    sources: number;
    terms?: { word: string; use: string; sentence: string }[];
  } | null;
  stray?: string[]; // 피드백이 짚지 않았는데 바뀐 문단(첫머리)
};

export type RuleCand = {
  fb: number[];
  kind: "새 규칙" | "이 글만" | "이미 있음";
  rule: string;
  group: string;
  same: string;
  why: string;
  feedback: string[];
  state: { d: "넣기" | "안 넣기"; text: string; by: string; at: string } | null;
  /** 그 피드백과 그때 실제 바뀐 문장 [전, 후] — 서버가 붙인다 */
  shown?: { n: number; feedback: string; changes: [string, string][] }[];
};

export type ImageItem = { name: string; prompt: string; src: string; after?: number; anchor?: string; why?: string };
export type InlinePick = { src: string; after: number; anchor: string; name: string };

export type Article = {
  id: string;
  kind: "brief" | "process";
  /** 다른 사용자가 이 글에서 작업 중(글 공유, 2026-10-26) */
  lockedBy?: { user: string; kind: string; at: number } | null;
  label: string;
  thesis: string;
  sources: [string, string][];
  title: string;
  titles: { at: number; items: string[]; message?: string }[];
  steps: Step[];
  images: { id: string; items: ImageItem[] }[];
  inline: { id: string; items: ImageItem[] }[];
  inlinePicked: InlinePick[];
  length: "full" | "half";
  target: string;
  hero: string;
  confirmed: { date: string; step?: number; file: string; hero?: string } | null;
  published?: { date: string; url: string; site: string; eml: string; to: string[]; cc: string[] } | null;
  fromTopics?: string;
  fromWiki?: string;
  fromMine?: boolean;
  sourcesOk?: boolean;
  /** 원고 → 그림 → 확정(2026-10-22): 원고로 정한 과정과 그때의 과정 수(늘거나 줄면 원고 단계로 돌아감), 그림 단계를 마쳤는지 */
  textPick?: { n: number; of: number } | null;
  imagesDone?: boolean;
  tries?: { n: number; title: string; steps: Step[] }[];
  /** 확정할 때 이 글의 피드백을 모아 만든 규칙 후보(2026-11-03) · 지금 글쓰기 규칙 수 */
  ruleCands?: { made: string; of: number[]; items: RuleCand[] } | null;
  ruleCount?: number;
  /** 강조 추천(2026-11-04) — file: 추천할 때 읽은 과정 파일. 넣을지는 편집기에서 사람이 정한다 */
  emph?: { file: string; made: string; items: { text: string; why: string }[] } | null;
  why?: string;
  at: number;
  error?: string;
};

export type Job = {
  id: string;
  kind: string;
  target: string;
  status: "running" | "done" | "failed" | "lost";
  started: number;
  ended?: number;
  log: string;
  message?: string;
  stage?: { index: number; half: boolean; fit: boolean } | null;
  /** 그림 작업(images·inline) — 설명 쓰는 중이면 phase "설명", 그리는 중이면 done/total장 */
  istage?: { phase: "설명" | "그리기"; done: number; total: number; failed: number; since: number } | null;
};

export type CollectRound = { id: string; request: string; saved: { url: string; site?: string; path?: string; error?: string }[] };

export type WikiSource = { path: string; who: string; site?: string; note: string; claim?: string; new: boolean; date?: string };
export type WikiTopic = {
  page: string;
  field: string;
  title: string;
  thesis: string;
  why?: string;
  verdict?: string;
  audience?: string;
  titles?: string[];
  status: string;
  usedIn: string[];
  sources: WikiSource[];
  angles: string[];
  related: { title: string; page: string }[];
  at: string;
  /** 메시지 단위 주제(2026-10-21)의 사례 — key 원문, role 중심·받침·반례, line 있었던 일 한 줄. 예전 사례 단위 주제는 빈 배열 */
  cases?: { key: string; role: string; line: string }[];
  /** 핫함(2026-11-20) — 최근 1개월(bundleSince 이후) 발행 사례 수·발행처 수·가장 최근 발행일 */
  heat?: { recent: number; pubs: number; latest: string };
};
/** unbundled = 아직 주제로 묶지 않은 자동 카드 수('주제 묶기' 버튼) · hotMin = 핫 탭에 오르는 최근 발행처 수 */
export type Wiki = { topics: WikiTopic[]; processed: number; backlog: string[]; unbundled?: number; bundleSince?: string; hotMin?: number; searchOnly?: { old: number; undated: number }; log: string[] };

/** 내 주제로 쓰기 — 메인 화면 채팅 (scripts/my_topic.py) */
export type MineRow = {
  source: string;
  path: string;
  who: string;
  url: string;
  kind: "중심" | "받침" | "후보";
  note: string;
  role: string;
  use: string;
  side: string;
  out: string;
  /** 발행처 이름 · 바꿔 넣을 원문이 어디서 왔는지(다른 옵션 메시지 / 확인에서 뺀 원문) */
  site?: string;
  group?: string;
};
export type MinePick = { source: string; role: string; who?: string; path?: string; note?: string };
/** 글 옵션(2026-10-22) — 이 글이 말할 것 한 문장 + 중심 1 + 받침 1~2. 하나를 고르면(mine-take) 원문을 확인하고 제목으로 */
export type MineOption = { message: string; center: MinePick; support: MinePick[]; why: string; audience?: string };
export type MineTurn =
  | { role: "mentor"; text: string; docs: string[]; at: number }
  | { role: "ai"; options: MineOption[]; at: number; from_wiki?: string }
  | { role: "ai"; center: MinePick; support: MinePick[]; n_candidates: number; option?: number; at: number };
export type MineRun = {
  id: string;
  turns: MineTurn[];
  message: string;
  docs: string[];
  target: string;
  status: "running" | "done" | "failed" | "lost";
  stage: "문서" | "후보" | "고르기" | "옵션" | "옵션 고르기" | "확인" | "넣기 확인" | "제목" | "끝";
  job: string;
  picked: MineRow[];
  rest: MineRow[];
  article: string;
  at: number;
  /** 원문 확인 결과(글 옵션 방식) — 고른 옵션 번호 · Claude의 주의 메모 · 뺀 원문 수 */
  check?: { option: number; note: string; dropped: number } | null;
  /** 사내 맥락(2026-10-23) — 추천한 사내 자료 대목과 넣을지 여부. has=false면 맞는 자료 없음(why에 이유) */
  internal?: { on: boolean; has: boolean; label: string; use: string; fact: string; caution: string; why: string; excerpt: string } | null;
};

export type State = {
  wiki: Wiki | null;
  library: Source[];
  articles: Article[];
  jobs: Job[];
  collects: CollectRound[];
  asideRounds?: AsideRound[];
  mine?: MineRun[];
  publish?: { to: string[]; cc: string[]; webBase: string };
  director?: boolean; // 진행자가 켜져 있나(서버 STUDIO_DIRECTOR=1) — 기본은 꺼짐(2026-11-19)
  /** 글 공유(git 올리기·받아 오기)가 안 되고 있으면 그 문제들 — 화면 위 띠로 알린다(2026-11-20) */
  share?: { problems: { what: "push" | "pull"; label: string; since: number; msg: string }[] };
  /** 일일 수집이 오래 없으면(기본 30시간) — 마지막으로 끝난 수집이 몇 시간 전인지. 화면 위 띠로 알린다(2026-11-20) */
  collectGap?: { hours: number; lastOk: number; failed: boolean } | null;
};

// 소스 aside 수집 회차(scripts/aside_collect.py → Supabase) — 서재 위 칩
export type AsideRound = { id: string; new: number; upgraded: number; failed: number; stopped: string[]; failures?: { source: string; title: string; error: string }[] };

export type ChatMsg = { role: "mentor" | "claude"; text: string; at: number; cost?: number };

export async function getState(): Promise<State> {
  const r = await fetch("/api/state");
  return r.json();
}

export async function getJobs(): Promise<Job[]> {
  const r = await fetch("/api/jobs");
  return r.json();
}

export async function getSource(path: string): Promise<Source> {
  const r = await fetch("/api/source?path=" + encodeURIComponent(path));
  return r.json();
}

/** 발행 사이트의 조회수·좋아요 — 글별 합계와 최근 날짜별 조회수(scripts/reader_stats.py). 못 읽으면 빈 값 */
export type ReaderStats = Record<string, { views: number; likes: number; days: [string, number][] }>;
/** 발행 사이트의 챗봇(작업실용) — 켜짐 여부·준비 상태와 이 글에 들어온 독자 질문. ready가 거짓이면 아직 쓸 수 없다(DB 적용 전·연결 실패) */
export type ChatMode = "off" | "test" | "on";
export type ReaderQuestion = { id: number; question: string; answer: string; status: "started" | "done" | "refused" | "error"; at: string; ms: number | null; dropped: number; rating?: 1 | -1 | null; scope?: "in" | "out" | "declined" | null };
export type ReaderChat = { ready: boolean; mode: ChatMode; mode_by?: string; mode_at?: string | null; secret: boolean; context: boolean; suggestions?: string[]; today: number; questions: ReaderQuestion[] };
/** 발행 탭 '독자 질문' — 모든 글의 질문(새 것부터), 최근 14일 날짜별 수, 전체 합계와 비용 어림(scripts/reader_stats.py chat_all) */
export type AllQuestion = ReaderQuestion & { article: string; title: string };
export type ReaderQuestions = {
  ready: boolean; mode: ChatMode; mode_by?: string; mode_at?: string | null; today: number; daily: number; days: [string, number][]; total: number; problems: number; liked?: number; disliked?: number; outside?: number; scoped?: number;
  avg_ms: number | null; cost_usd: number; unpriced: number; questions: AllQuestion[];
};
export async function getReaderQuestions(): Promise<ReaderQuestions> {
  const none: ReaderQuestions = { ready: false, mode: "off", today: 0, daily: 300, days: [], total: 0, problems: 0, avg_ms: null, cost_usd: 0, unpriced: 0, questions: [] };
  try {
    const r = await fetch("/api/reader-questions");
    return r.ok ? await r.json() : none;
  } catch {
    return none;
  }
}

export async function getReaderChat(article: string): Promise<ReaderChat> {
  const none: ReaderChat = { ready: false, mode: "off", secret: false, context: false, today: 0, questions: [] };
  try {
    const r = await fetch("/api/reader-chat?article=" + encodeURIComponent(article));
    return r.ok ? await r.json() : none;
  } catch {
    return none;
  }
}

export async function getReaderStats(): Promise<ReaderStats> {
  try {
    const r = await fetch("/api/reader-stats");
    return r.ok ? await r.json() : {};
  } catch {
    return {};
  }
}

export async function getChat(article: string): Promise<ChatMsg[]> {
  const r = await fetch("/api/chat?article=" + encodeURIComponent(article));
  return r.json();
}

// 버튼을 누른 순간부터 끝날 때까지 화면이 알 수 있게 — 시작·끝·실패를 App이 듣는다(멘토 2026-10-10: "작업이 진행되는 동안 넘어가는 UI가 없음")
export type ActEvent = { phase: "start" | "end"; name: string; job?: Job; error?: string };
const actListeners = new Set<(e: ActEvent) => void>();
export function subscribeAct(l: (e: ActEvent) => void) {
  actListeners.add(l);
  return () => {
    actListeners.delete(l);
  };
}
const emit = (e: ActEvent) => actListeners.forEach((l) => l(e));

export async function act<T = unknown>(name: string, body: Record<string, unknown> = {}): Promise<T> {
  emit({ phase: "start", name });
  try {
    const r = await fetch("/api/" + name, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const j = await r.json().catch(() => ({ error: r.statusText }));
    if (!r.ok) throw new Error(j.error || r.statusText);
    emit({ phase: "end", name, job: j && j.id && j.kind && j.status ? (j as Job) : undefined });
    return j as T;
  } catch (e) {
    emit({ phase: "end", name, error: e instanceof Error ? e.message : String(e) });
    throw e;
  }
}

export const img = (src: string, w = 0) => "/img/" + src.split("/").map(encodeURIComponent).join("/") + (w ? `?w=${w}` : "");

export const articleTitle = (a: Article) => a.title || a.steps[a.steps.length - 1]?.title || a.label;

export const runningJob = (jobs: Job[], kind: string, target = "") =>
  jobs.find((j) => j.status === "running" && j.kind === kind && j.target === target);

export function stage(a: Article): string {
  if (a.confirmed) return "확정";
  if (a.steps.length) return `과정 ${a.steps.length}`;
  if (a.title) return "과정 1";
  return "제목";
}

export const JOB_NAMES: Record<string, string> = {
  topics: "주제",
  titles: "제목",
  write: "과정 1–3",
  revise: "과정 +1",
  shorten: "절반",
  rules: "규칙 후보",
  emph: "강조 추천",
  inline: "본문 그림",
  images: "그림",
  collect: "수집",
  "db-sync": "Supabase 받기",
  chat: "진행자",
  wiki: "위키 넣기",
  "wiki-lint": "다시 거르기",
  "wiki-pick": "주제 고르기",
  "wiki-verdict": "판정",
  mine: "원문 고르기",
  publish: "발행",
};

export type JobLog = { text: string; live: { name: string; text: string }[]; status?: string; elapsed?: number };
export async function getLog(id: string): Promise<JobLog> {
  const r = await fetch("/api/log?id=" + encodeURIComponent(id));
  return r.json();
}

/** 어디서든 전체 로그 창을 연다 — App이 듣는다 */
export const openLog = (id = "") => window.dispatchEvent(new CustomEvent("studio:open-log", { detail: id }));
