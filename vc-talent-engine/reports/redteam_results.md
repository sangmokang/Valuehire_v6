# v1.2 합성 검증 범위

| 계약 | 실행 계약 및 근거 |
|---|---|
| Snapshot partial/scope | 부분 페이지, 잘못된 정렬/범위, 대량 누락, backdated 내용 정합성, 이전 poll 비재활성화 |
| Lease/late commit/close | 실제 PostgreSQL 작업 리스 교체 및 만료, 두 가지 job close 순서에서 별도 연결과 트랜잭션 barrier |
| Fan-in/결과 재사용 | 양방향 구독의 동일 평가키, 늦은 구독, 0건과 만료 sweep, terminal 상태 및 이벤트 |
| Profile provenance/source freshness | 현재 grant 버전, 외래 관계 불일치, revoked/expired 입력, 신선도 초과, 복수 원천 중 한 원천 제거 |
| Evidence/duration/sparse | 허용 ID 집합, 인접 부정 문맥, 엄격한 스키마, 근거 없는 상태, 날짜 정밀도 및 경력기간 상·하한, 삼상태 논리 전수 |
| Candidate dedupe | 후보별 keyword/벡터 rank, 중복 청크가 있는 합성 29,000건 검색 |
| Restore/split revoke/purge | 저널 검증·재생, 복원 차단, split 실패, 서명·체크포인트, 파생물 삭제 후 집계 유지 |
| Roles/IDOR/outbox | 권한 경계와 배정, 세션 만료, stale ID, CSRF, 외부 응답 유실을 모사한 fault stub |
| Cloud egress | Ollama loopback 주소·리다이렉트 차단 테스트와 서비스 cloud-off 확인 |

합성 데이터에서 관측한 결과다. 재부팅, OS 수준 egress 확인, 승인된 운영 저널 및 백업 복구, 생산자 실제 scope/RLS 변경, 라벨링과 shadow는 운영 승인 조건이며 검증 통과로 집계하지 않는다.

## 실행 환경과 정적 검사

- Apple M1 Pro, macOS 15.7.3, CPython 3.12.13.
- PostgreSQL 16.14와 pgvector 0.8.2. 범위별로 별도 합성 DB에서 실행했다.
- 전체 89건 통과, 건너뜀 0건. PyMuPDF의 SWIG import deprecation 메시지 5건이 있었다.
- 마이그레이션 5개를 빈 DB에 적용하고 같은 명령을 다시 실행해 적용 이력 재사용을 확인했다.
- Ruff 0.17.7 검사와 포맷 검사, Python 컴파일 검사, 잠금 파일 검증 통과.
- `uv audit --locked`는 35개 패키지에서 알려진 취약점 및 adverse project status가 없다고 보고했다. 배포용 PyMuPDF 라이선스 조건 확인은 별도다. [PyMuPDF 라이선스 안내](https://pymupdf.readthedocs.io/en/latest/about.html#license-and-copyright)
