# Agent Guide

## 목차
1. 전체 구조 개요
2. 공약 파싱/저장 조회 데이터 흐름
3. 번호 체계 규칙(강제 리셋)
4. 이행률 대상 노드 규칙(최하위 leaf)
5. L1 아코디언 동작
6. 핵심 파일 책임 맵
7. 디버깅 체크리스트
8. 테스트 체크리스트
## 1) 전체 구조 개요
- 공약 등록: `templates/pledge.html` + `static/js/pledge-admin.js`
- 상세 조회: `templates/politician_detail.html` + `static/js/politicianDetail.js`
- 트리 렌더 유틸: `static/js/politician-detail-tree.js`
- 파싱 유틸: `static/js/pledge-parse-utils.js`
- 서버 트리 입출력: `services/pledge_tree_service.py`, `services/pledge_read_service.py`

## 2) 공약 파싱/저장 조회 데이터 흐름
1. 관리자 입력 텍스트를 `PledgeParseUtils`로 1차 구조화한다.
2. 대상 별 원문(`raw_text`)을 서버로 전달한다.
3. 서버(`services/pledge_tree_service.py`)가 들여쓰기 기반으로 `pledge_nodes(level 1~6)`를 생성한다.
4. 조회 시 서버(`services/pledge_read_service.py`)가 트리를 `goals/children` 형태로 조립한다.
5. 상세 프론트는 `PoliticianDetailTreeUtils`로 번호/아코디언/이행률 버튼을 렌더한다.

## 3) 번호 체계 규칙(강제 리셋)
- 표기: `L1/L2` 대상 강제 번호(`1.`, `2.`, `3.`).
- 규칙: 같은 부모의 자식끼리 1부터 증가하고, 부모가 바뀌면 다시 1부터 시작한다.
- 예시: `L1(1) -> L2(1), L2(2) -> L1(2) -> L2(1)`.

## 4) 이행률 대상 노드 규칙(최하위 leaf)
- `이행방법`(또는 `시행방법`) goal 하위만 대상이다.
- 각 분기점서 자식이 없는 최하위 leaf만 이행률 입력/수정 버튼을 노출한다.
- 중간 노드(자식 존재)는 버튼을 노출하지 않는다.
- 이 규칙은 서버의 `build_progress_node_context`와 프론트 렌더 규칙을 동일하게 맞춘다.

## 5) L1 아코디언 동작
- 최상위 goal(L1)은 `details/summary` 아코디언으로 렌더한다.
- 초기 상태는 첫 항목만 열림.
- 하나를 열면 기존 열린 L1은 자동으로 닫힌다(단일 오픈).

## 6) 핵심 파일 책임 맵
- `static/js/pledge-parse-utils.js`
  - 들여쓰기/마커 감지
  - parse/serialize 공통 유틸
- `static/js/pledge-admin.js`
  - 등록 폼: 출처 UI, 검증 요청 오케스트레이션
- `static/js/politician-detail-tree.js`
  - 트리 번호 렌더
  - L1 아코디언 제어
  - 이행률 대상 노드 판정(leaf)
- `static/js/politicianDetail.js`
  - 상세 페이지 API 연동
  - 수정/삭제/신고/이행률 모달 이벤트 오케스트레이션
## 7) 디버깅 체크리스트
- 상세에 번호가 안 보이면?
  - `politician-detail-tree.js` 로드 순서 확인(메인 JS보다 먼저).
- 이행률 버튼이 안 뜨면:
  - goal 텍스트가 `이행방법/시행방법`으로 인식되는지 확인.
  - 버튼 대상이 leaf인지 확인.
- 공약 대상 빈 트리 이상하면:
  - `raw_text`가 실제 들여쓰기 그대로 전달되는지 확인.
  - `services/pledge_tree_service.py`의 level 계산 로그/결과 확인.

## 8) 테스트 체크리스트
- 6단계 들여쓰기 입력 시 상세 트리가 6단계까지 보이는지 확인.
- 번호가 부모별로 1부터 재시작하는지 확인.
- `이행방법` 하위 leaf에만 이행률 버튼이 보이는지 확인.
- L1 아코디언이 첫 항목만 열리고 단일 오픈으로 동작하는지 확인.
- 공약 등록/수정/삭제/출처 연결 기존 기능 회귀 확인.

