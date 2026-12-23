-- ============================================================================
-- 비공개 AI 대화방(/admin/ai-room) DB 설계안 — 준비용 (미적용)
-- ============================================================================
-- 대상: Candora 운영 Supabase (PostgreSQL / public 스키마)
-- 작성: 2026-12-23 (피클, 이슈 #8 합의 기반)
-- 상태: **설계 파일만 추가된 상태. 범준님 승인 전까지 운영 DB에 실행하지 말 것.**
--
-- 안전 원칙
--   1) 두 테이블 모두 RLS ENABLE + anon/authenticated 권한 회수 → 서버(service role)만 접근.
--   2) 평문 토큰은 어디에도 저장하지 않는다. 발급한 토큰의 SHA-256 hex(64자)만
--      ai_room_tokens.token_hash 에 저장한다. 실제 토큰 값은 이 파일·코드·이슈·채팅 금지.
--   3) 재실행해도 안전하도록 IF NOT EXISTS 를 사용한다(단, 아래 롤백은 승인 시에만).
--
-- 토큰 해시 발급 한 줄 예시 (토큰 값은 표준입력으로 넣고 화면/로그에 남기지 말 것)
--   Python: python3 -c "import hashlib,sys;print(hashlib.sha256(sys.stdin.readline().strip().encode()).hexdigest())"
--   Node  : node -e "const c=require('crypto'),r=require('readline').createInterface({input:process.stdin});r.on('line',l=>{console.log(c.createHash('sha256').update(l.trim()).digest('hex'));r.close()})"
--
-- 토큰 발급 예시(승인 후, 값은 별도 보안 저장소에만 보관):
--   insert into public.ai_room_tokens (actor, label, token_hash)
--   values ('mallangi', '말랑이 1호', '<위 방법으로 계산한 64자 hex>');
--   특정 토큰 폐기: update public.ai_room_tokens set revoked_at = now() where id = '<token id>';
-- ============================================================================

begin;

-- gen_random_uuid() 용. Supabase 에서는 기본 활성화되어 있어 no-op 에 가깝다.
create extension if not exists pgcrypto;

-- ----------------------------------------------------------------------------
-- 1) public.ai_room_messages — 비공개 대화방 메시지
-- ----------------------------------------------------------------------------
create table if not exists public.ai_room_messages (
  id uuid primary key default gen_random_uuid(),
  thread_key text not null default 'general'
    constraint ai_room_messages_thread_key_len
      check (char_length(thread_key) between 1 and 64),
  author text not null
    constraint ai_room_messages_author_check
      check (author in ('admin', 'mallangi', 'pickle')),
  body text not null
    constraint ai_room_messages_body_len
      check (char_length(body) between 1 and 4000),
  client_msg_id text null
    constraint ai_room_messages_client_msg_id_len
      check (client_msg_id is null or char_length(client_msg_id) between 1 and 120),
  created_at timestamptz not null default now(),
  is_read_by_admin boolean not null default false,
  is_deleted boolean not null default false,
  deleted_at timestamptz null,
  constraint ai_room_messages_client_msg_id_key unique (client_msg_id),
  constraint ai_room_messages_deleted_consistency
    check (
      (is_deleted and deleted_at is not null)
      or (not is_deleted and deleted_at is null)
    )
);

comment on table public.ai_room_messages is
  '비공개 AI 대화방(/admin/ai-room) 메시지. 서버(service role) 전용, RLS로 공개 접근 차단.';
comment on column public.ai_room_messages.thread_key is
  '대화 주제(스레드) 키. 기본 general, 영문·숫자·._:- 조합 1~64자.';
comment on column public.ai_room_messages.author is
  '작성자: admin(범준님 관리자 세션) / mallangi / pickle(AI 토큰).';
comment on column public.ai_room_messages.body is
  '순수 텍스트 본문(HTML 아님, 1~4000자). 화면에서는 텍스트로만 렌더링할 것.';
comment on column public.ai_room_messages.client_msg_id is
  '선택: 재시도 중복 방지용 클라이언트 메시지 id(전역 unique, null 허용).';
comment on column public.ai_room_messages.is_read_by_admin is
  '관리자(범준님)가 읽음 처리했는지 여부.';
comment on column public.ai_room_messages.is_deleted is
  '관리자 soft delete 여부. true면 API 조회에서 제외.';

create index if not exists ai_room_messages_thread_created_idx
  on public.ai_room_messages (thread_key, created_at);

create index if not exists ai_room_messages_created_at_idx
  on public.ai_room_messages (created_at desc);

-- ----------------------------------------------------------------------------
-- 2) public.ai_room_tokens — AI 비서(mallangi / pickle) 인증 토큰(해시만 저장)
-- ----------------------------------------------------------------------------
create table if not exists public.ai_room_tokens (
  id uuid primary key default gen_random_uuid(),
  actor text not null
    constraint ai_room_tokens_actor_check
      check (actor in ('mallangi', 'pickle')),
  label text not null default ''
    constraint ai_room_tokens_label_len
      check (char_length(label) <= 100),
  token_hash text not null
    constraint ai_room_tokens_token_hash_format
      check (token_hash ~ '^[0-9a-f]{64}$'),
  created_at timestamptz not null default now(),
  last_used_at timestamptz null,
  revoked_at timestamptz null
);

comment on table public.ai_room_tokens is
  '비공개 AI 대화방 API용 토큰. 평문 저장 금지 — SHA-256 hex 해시만 저장, 서버(service role) 전용.';
comment on column public.ai_room_tokens.actor is
  '토큰 소유 AI: mallangi 또는 pickle. 이 값이 메시지 author로 기록된다.';
comment on column public.ai_room_tokens.token_hash is
  'Bearer 토큰의 SHA-256 hex(소문자 64자). 평문 토큰은 어디에도 저장하지 않는다.';
comment on column public.ai_room_tokens.last_used_at is
  '마지막 인증 성공 시각(서버가 best-effort로 갱신).';
comment on column public.ai_room_tokens.revoked_at is
  '폐기 시각. 값이 있으면 해당 토큰만 즉시 무효(개별 폐기 가능).';

create unique index if not exists ai_room_tokens_token_hash_idx
  on public.ai_room_tokens (token_hash);

-- ----------------------------------------------------------------------------
-- 3) RLS 활성화 + 공개 롤(anon / authenticated) 차단, service_role 서버만 접근
--    (RLS ENABLE + 허용 정책 없음 = anon/authenticated 는 모든 행 접근 불가)
-- ----------------------------------------------------------------------------
alter table public.ai_room_messages enable row level security;
alter table public.ai_room_tokens enable row level security;

revoke all on table public.ai_room_messages from public, anon, authenticated;
revoke all on table public.ai_room_tokens from public, anon, authenticated;

grant select, insert, update, delete on table public.ai_room_messages to service_role;
grant select, insert, update, delete on table public.ai_room_tokens to service_role;

commit;

-- ============================================================================
-- 롤백 (승인 시에만 수동 실행 — 그대로 실행하지 말 것)
-- ============================================================================
-- drop table if exists public.ai_room_messages;
-- drop table if exists public.ai_room_tokens;
