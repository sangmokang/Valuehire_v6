# P0 환경 및 원장 인벤토리

2026-12-11 KST. 승인 상태는 합성 개발만 허용이다.

## 실행 환경

| 항목 | 관측값 |
|---|---|
| 칩·GPU | Apple M1 Pro, GPU 16코어, arm64 |
| OS | macOS 15.7.3 (24G419) |
| 메모리·시작 시 여유 디스크 | 32 GiB · 179 GiB |
| FileVault | 켜짐 |
| 로컬 PostgreSQL | 16.14, pgvector 0.8.2, 분리된 Unix 소켓 |
| Ollama | 0.40.11, Metal 감지, 합성 전용 127.0.0.1:11435 |
| Ollama 실행 설정 | 부팅 로그에서 `Ollama cloud disabled: true` 확인 |
| 운영 네트워크·복구 | 원장용 제한 계정 TLS/CA, OS 수준 egress 통제, 재시작 및 복원 승인 미확인 |

## Supabase 메타데이터

두 연결 프로젝트의 찾기 및 카탈로그 SELECT를 실행했다. `valueconnect`의 PostgreSQL 17 카탈로그에서 다음을 확인했다. 집계는 `pg_stat_user_tables.n_live_tup` 추정치이며 후보 본문 또는 실제 행에 대한 쿼리는 실행하지 않았다.

| 관계 | 관측된 식별자·생명주기 신호 |
|---|---|
| `pipeline_candidates` | 기본 키 `id`, `source`, `updated_at`, `intake_status`, `status_history`. 통계 추정 28,672행 |
| `pipeline_candidates_active`, `pipeline_candidates_archive` | 같은 생명주기 컬럼을 노출하는 뷰 2개. 뷰 범위와 철회 의미는 소유자 확인 필요 |
| `candidates`, `resumes`, `resume_profiles` | `id` 기본 키와 `updated_at`. 통계값은 승인 또는 보유 당위의 증거가 될 수 없음 |
| `resume_view_consents` | `id` 기본 키, 동의 문구 버전 및 `retention_until`. 인재 매칭 목적 근거와 연결 미확인 |
| `unified_candidate_history_view` | materialized view, `source`, `source_id`, 통계 추정 42,064행 |
| `vcx_recommendations` | 두 프로젝트 모두 `id`, 상태, 생성일 확인. 연락·추천 중복 정책 매핑 미확인 |

프로필 기본·상세 승인 수, 고유 인재 수, 만료·철회·중복 수는 미확정이다. 확인된 처리 근거로 이번 작업이 실제 적재한 프로필은 0개다. 데이터 책임자가 목적별 근거와 보유 기한, 안정 ID 재사용 및 갱신 규칙, 활성/보관/삭제 및 정정 의미, 스냅샷 범위와 전용 읽기 계정을 승인해야 한다. 운영 원장과 앱의 스키마·데이터·설정을 변경한 작업은 없다.

- Supabase 노출·권한 메타데이터 참고. [Securing your API](https://supabase.com/docs/guides/api/securing-your-api)
