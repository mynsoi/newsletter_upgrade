-- 019_site_chat_rating.sql — 챗봇 답변 평가 (2026-12-10)
--
-- 독자가 답변 아래의 '도움이 됐어요 / 아쉬워요'를 누르면 그 질문 기록에 남긴다. 작업실 '독자 질문' 화면이 아쉬운 답부터 볼 수 있게.
--   site_chat_log.rating   1(도움이 됐다) · -1(아쉽다) · NULL(누르지 않음 — 다시 눌러 취소한 것 포함)
--   site_chat_rate(번호, 방문자, 값)   값은 1 · -1 · 0(취소). 같은 브라우저(방문자 값)가 물은, 끝까지 답한 질문에만, 물은 지 하루 안에만.
-- 평가에는 원문이 오가지 않으므로 비밀값 없이 익명 키로 부른다(api/reader.py). 남이 바꿀 수 있는 것은 자기 질문의 평가뿐이다.
-- SQLite(테스트용 로컬 모드)에는 챗봇 표를 만들지 않았다.

-- +postgres
ALTER TABLE site_chat_log ADD COLUMN IF NOT EXISTS rating SMALLINT CHECK (rating IN (1, -1));

CREATE OR REPLACE FUNCTION site_chat_rate(p_id BIGINT, p_visitor TEXT, p_rating INTEGER)
RETURNS BOOLEAN
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
BEGIN
  IF p_rating IS NULL OR p_rating NOT IN (1, -1, 0) OR p_visitor IS NULL OR p_visitor !~ '^[A-Za-z0-9-]{8,64}$' THEN
    RETURN FALSE;
  END IF;
  UPDATE site_chat_log SET rating = NULLIF(p_rating, 0)
  WHERE id = p_id AND visitor = p_visitor AND status = 'done' AND created_at > now() - interval '1 day';
  RETURN FOUND;
END $$;

DO $$
DECLARE
  r text;
BEGIN
  REVOKE ALL ON FUNCTION site_chat_rate(BIGINT, TEXT, INTEGER) FROM PUBLIC;
  FOREACH r IN ARRAY ARRAY['anon', 'authenticated'] LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
      EXECUTE format('REVOKE ALL ON FUNCTION site_chat_rate(BIGINT, TEXT, INTEGER) FROM %I', r);
    END IF;
  END LOOP;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
    GRANT EXECUTE ON FUNCTION site_chat_rate(BIGINT, TEXT, INTEGER) TO anon;
  END IF;
END $$;

NOTIFY pgrst, 'reload schema';
-- +end
