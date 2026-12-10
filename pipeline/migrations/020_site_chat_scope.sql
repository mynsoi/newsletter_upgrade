-- 020_site_chat_scope.sql — 챗봇 질문이 '글 밖'이었는지 기록 (2026-12-10)
--
-- 챗봇 2단계(서재 전체 검색)가 필요한지 재려고, 답변마다 모델이 붙인 범위 표시를 질문 기록에 남긴다(api/chat.py가 답변 맨 앞의 표시를 떼어 넘긴다).
--   site_chat_log.scope   'in'(글·참고 원문에 있는 내용으로 답함) · 'out'(주제와 닿아 있지만 자료에 없어 답하지 못함 — 2단계가 풀어 줄 질문)
--                         · 'declined'(회사 방침·원문 그대로 요청·무관한 부탁이라 사양함) · NULL(표시가 없었거나 이 기록 전의 질문)
-- site_chat_end에 p_scope를 더한다. 인자가 늘어 함수를 지우고 다시 만든다 — p_scope에 기본값을 둬서, 아직 예전 코드인 배포가 인자 없이 불러도 그대로 돈다.
-- SQLite(테스트용 로컬 모드)에는 챗봇 표를 만들지 않았다.

-- +postgres
ALTER TABLE site_chat_log ADD COLUMN IF NOT EXISTS scope TEXT CHECK (scope IN ('in', 'out', 'declined'));

DROP FUNCTION IF EXISTS site_chat_end(TEXT, BIGINT, TEXT, TEXT, TEXT, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER);

CREATE OR REPLACE FUNCTION site_chat_end(p_secret TEXT, p_id BIGINT, p_answer TEXT, p_status TEXT, p_model TEXT,
                                         p_input INTEGER, p_cached INTEGER, p_output INTEGER, p_ms INTEGER, p_dropped INTEGER,
                                         p_scope TEXT DEFAULT NULL)
RETURNS BOOLEAN
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
BEGIN
  IF NOT site_chat_auth(p_secret) OR p_status NOT IN ('done', 'refused', 'error') THEN
    RETURN FALSE;
  END IF;
  UPDATE site_chat_log
  SET answer = left(p_answer, 8000), status = p_status, model = left(p_model, 60), input_tokens = p_input,
      cached_tokens = p_cached, output_tokens = p_output, ms = p_ms, dropped = p_dropped,
      scope = CASE WHEN p_scope IN ('in', 'out', 'declined') THEN p_scope END
  WHERE id = p_id AND status = 'started';
  RETURN FOUND;
END $$;

DO $$
DECLARE
  r text;
BEGIN
  REVOKE ALL ON FUNCTION site_chat_end(TEXT, BIGINT, TEXT, TEXT, TEXT, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, TEXT) FROM PUBLIC;
  FOREACH r IN ARRAY ARRAY['anon', 'authenticated'] LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
      EXECUTE format('REVOKE ALL ON FUNCTION site_chat_end(TEXT, BIGINT, TEXT, TEXT, TEXT, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, TEXT) FROM %I', r);
    END IF;
  END LOOP;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
    GRANT EXECUTE ON FUNCTION site_chat_end(TEXT, BIGINT, TEXT, TEXT, TEXT, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, TEXT) TO anon;
  END IF;
END $$;

NOTIFY pgrst, 'reload schema';
-- +end
