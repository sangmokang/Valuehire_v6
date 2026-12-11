# VC Talent Engine v1.2

ValueHire와 분리된 합성 데이터용 스테이징 프로젝트다. 원장 연결, 실제 데이터 처리, 외부 발송은 승인 전까지 비활성화한다. [환경·원장 인벤토리](reports/P0_inventory.md)와 [운영 절차](ops/runbook.md)를 함께 참고한다.

## 준비

Python 3.12, uv, PostgreSQL 16과 pgvector가 필요하다. 전용 로컬 클러스터의 빈 합성 DB를 만들고 PostgreSQL의 SQL 마이그레이션을 파일명 순서대로 적용한다. 예제 환경 변수에는 별도의 로컬 Unix 소켓과 `vc_talent_synthetic` 접두사가 있는 DB만 사용한다.

```sh
uv sync --locked
uv run --locked python -m ops.migrate
uv run --locked pytest -q
```

## 로컬 Qwen

`ops/start-ollama.sh`는 전용 모델 저장소와 127.0.0.1:11435를 사용한다. 첫 실행 시 같은 호스트를 지정해 공식 모델 아티팩트를 설치한다.

```sh
OLLAMA_HOST=127.0.0.1:11435 ollama pull qwen3:8b-q4_K_M
OLLAMA_HOST=127.0.0.1:11435 ollama pull qwen3-embedding:0.6b
uv run --locked python -m benchmark.smoke
```

합성 모델 스모크는 모델 태그·digest와 Ollama 버전을 재확인하고, 벡터 1024차원과 구조화 응답, 근거 귀속을 검사한다. 14B는 별도 비교 실험으로 실행한다.

## 실행 범위

- 파싱은 원천 기록 단위의 유효 grant가 먼저 필요하다. 문서 처리는 자원 제한과 네트워크 차단이 있는 별도 프로세스에서 실행한다.
- 검색은 후보 단위 exact cosine과 승인 별칭·정확 토큰 검색을 RRF로 합친다. 양방향 작업은 같은 평가 키를 공유한다.
- 평가자는 승인된 근거 ID만 받는다. 모델의 판정 제안은 검토 대상으로 유지하고, 검증된 규칙 및 검토자 판단과 구별한다.
- 검토, 작업 완료, 알림 준비 시점에 최신 권한과 현재 데이터 버전을 재검사한다. 실데이터 연결 및 운영 승인 여부는 검증 보고서에 기록한다.

## 합성 데모와 규모 검증

새 빈 합성 DB에 마이그레이션을 적용하고 실행한다. 데모는 고정 이력서 한 건을 샌드박스에서 파싱해 새 프로필로 게시한다. 정방향과 역방향 실행을 같은 평가 작업에 묶고, 검토 결과가 한 건 생기는지 확인한다.

```sh
uv run --locked python -m benchmark.demo           # 고정 검증용 모델 응답
uv run --locked python -m benchmark.demo --ollama   # 별도의 빈 합성 DB에서 로컬 Qwen
uv run --locked python -m benchmark.database        # 별도의 빈 합성 DB에서 29,000건
```

검토 UI는 전용 `matching_review_backend` 권한을 받은 비관리자 DB 계정으로 실행한다. 로컬 소켓의 `vc_talent_synthetic`에 데모로 만든 검토자 배정이 있어야 한다. 무작위 로그인 키의 SHA-256 값을 검토자 UUID에 매핑한 JSON으로 `VC_TALENT_REVIEW_CREDENTIALS`를 주입하고, 전용 연결을 `VC_TALENT_REVIEW_DSN`으로 지정한다. `uv run --locked python -m review`를 실행하면 127.0.0.1:8751에서 볼 수 있다.

## 검색 서비스

새 빈 합성 DB에 마이그레이션을 적용한 뒤 로컬 Qwen 임베딩(digest 고정)으로 시드하고 실행한다. 검색은 `matching.eligible_profile` 게이트를 그대로 통과하며 루프백 전용이다.

```sh
VC_TALENT_TEST_DSN=... uv run --locked python -m ops.seed_search --profiles 30
VC_TALENT_SEARCH_DSN=... uv run --locked python -m search_service   # 127.0.0.1:8752
```

웹 앱(`apps/web`)이 `/api/search`로 이 서비스를 호출한다. 계약(쿼리 1~4096자 문자 그대로, 페이지 25/50/100, offset+page_size ≤ 200)은 `search_service/contract.py`와 `apps/web/lib/search-contract.ts`가 같이 소유한다.

[승인 및 검증 상태](reports/gate_matrix.md) · [적대 테스트 범위](reports/redteam_results.md) · [철회 복구 실행법](ops/replay_deletions.md)
