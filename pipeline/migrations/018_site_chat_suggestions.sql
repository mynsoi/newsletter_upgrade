-- 018_site_chat_suggestions.sql — 챗봇 추천 질문을 글 페이지에 전달 (2026-12-10)
--
-- 대화창을 열었을 때 '무엇을 물을지' 보여 줄 추천 질문 3개를 글마다 둔다. 발행·refresh 때 작업실이 만들어
-- site_chat_context.context의 "suggestions"(문자열 배열)에 넣는다(scripts/reader_stats.py suggest_questions).
-- 글 페이지는 이미 부르고 있는 수치 함수(site_reader_hit → site_reader_counts)의 응답에서 받는다 — 새 길을 열지 않는다.
--   "chat": 'on' · 'test' · null(017 그대로)   "ask": 추천 질문 배열 또는 null(챗봇이 꺼져 있거나 추천 질문이 없음)
-- 추천 질문은 우리가 만든 짧은 글이라 익명 키로 읽혀도 된다(원문 전문은 여전히 비밀값으로 잠긴 site_chat_begin으로만 나간다).
-- 표는 바꾸지 않는다. SQLite(테스트용 로컬 모드)에는 처음부터 만들지 않았다.

-- +postgres
CREATE OR REPLACE FUNCTION site_reader_counts(p_article TEXT, p_visitor TEXT)
RETURNS JSON
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
  SELECT json_build_object(
    'views', (SELECT COALESCE(SUM(views), 0) FROM site_views_daily WHERE article_id = p_article),
    'likes', (SELECT COUNT(*) FROM site_likes WHERE article_id = p_article),
    'liked', EXISTS (SELECT 1 FROM site_likes WHERE article_id = p_article AND visitor = p_visitor),
    'chat', site_chat_state(p_article),
    'ask', CASE WHEN site_chat_state(p_article) IS NOT NULL
                THEN (SELECT NULLIF(context -> 'suggestions', 'null'::jsonb) FROM site_chat_context WHERE article_id = p_article) END
  );
$$;

NOTIFY pgrst, 'reload schema';
-- +end
