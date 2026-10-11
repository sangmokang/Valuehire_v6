# Search Company Intelligence 구현·검증 결과

## 결론

2026-09-22 실행. 사용자 요청 3개 JD를 실제로 열고 회사 조사와 후보 검색을 수행했다. 코드/스킬 통합은 검증됐으며, 라이브 결과는 확인한 검색 범위의 증빙이다. 전체 인재 시장, 모든 결과 페이지, 모든 과거 제안 이력의 검토 완료를 의미하지 않는다.

## 구현과 검증 근거

1. **기존 Search 흐름**: JD 파싱 → 포지션별 평가 기준 → 사람인/잡코리아/LinkedIn RPS 검색 → 원문 보관 → 결정적 점수 → SQLite/Supabase readback → 승인된 내부 메일. 기존 코드에 모든 채널을 자동 실행하는 단일 runner가 있던 것은 아니다.

2. **새 정상 흐름**: JD → 공식 도메인 기반 회사 식별 → 기존 Company Intelligence 로드 → 공개 회사·현/전 재직자 근거 보완 → 조직 관계와 표본 제한 → JD별 Search Hypothesis → 실제 채널 검색 → A/B/C/D 평가 → 증빙 보존·보고. 회사 조사를 기본 초기 단계로 연결했다.

3. **변경 파일**:
   - `.agents/skills/search/SKILL.md`: 저장소 내 스킬 정본. `~/.codex/skills/search/SKILL.md`, `~/.claude/skills/search/SKILL.md`에도 동일 내용 적용.
   - `scripts/company_intelligence.py`, `tests/test_company_intelligence.py`: 회사 조사 검증·보존·재사용·가설 생성 및 30개 테스트.
   - `scripts/recruiting_browser.py`, `tests/test_recruiting_browser.py`: 회사 snapshot hash/상태/선택 query 확인, 잡코리아 실행 trace, local-only 경로, 실제 조건 readback과 결과 품질 분리.
   - `docs/sot/candidate-search.md`, `docs/sot/company-intelligence.md`, `docs/engineering/recruiting-search-playbook.md`: 정상 흐름·저장·권한·평가 계약.
   - `docs/engineering/search-grok-execution-prompt.md`: 복사 가능한 상세 실행/적대검증 프롬프트.
   - `docs/engineering/search-company-intelligence-goal-2026-09-22.md`, 이 결과 문서: 요구사항과 완료 범위 추적.
   - `artifacts/search-ci-20260922/`: 원문·사진·후보 원장·평가 builder·메일·검증 증거. 개인정보가 포함되어 git에 추가하지 않았다. 기존 무관한 작업트리 변경은 유지했다.

4. **재사용 기능**: Aside 직렬 브라우징, recruiting browser/archive의 기존 계약, `humansearch.recruiting_review.review_candidate()`의 고정 가중치/unknown 처리, 기존 Gmail 연결. 새 웹 서비스/프레임워크/운영 DB를 만들지 않았다. 기존 archiver의 원격 쓰기는 이번 권한에 맞지 않아 실행하지 않았다.

5. **새 기능**: 회사 도메인 키, 불변 JSON snapshot과 SHA256 검증, 기존 관찰 재사용, 출처/발행일/확인시각 보존, 동명이인 병합 방지, current/former/unknown 분리, 변경 사실 충돌 보존, 직무 관련·최신 표본만 자동 패턴에 반영, JD별 가설과 실제 검색어 연결. 수동 가설도 근거 URL이 없으면 거부하고, 출신 회사 hard filter/점수 변경을 차단한다. 의미적 사실 확인은 에이전트의 원문 판단이 필요하다.

6. **저장 구조**: Company, People, Employment, Organization의 confirmed/inferred relationships, Evidence, Talent Patterns, Search Hypothesis, channel_search_plan, raw_observations, conflicts, as_of, snapshot_hash를 로컬 회사 도메인별 폴더에 보존한다. `--load-company --homepage`로 재사용한다. 기존 값은 조용히 덮어쓰지 않으며 snapshot을 새로 만든다. 로컬 JSON을 읽고 hash를 검증했다. SQLite는 기존 원격 결합 archiver 미실행으로 `NOT_RUN_INTEGRATION`, Supabase/클라우드 이미지는 `NOT_RUN_PERMISSION`이다. 이중 저장 완료가 아니다.

7. **실제 Search 연결 지점**: `recruiting_browser.py search --company-snapshot ... --query-index ...`. snapshot hash·ready 상태·query membership을 검사한 뒤 실제 UI keyword를 적용하고 `company_snapshot` trace를 저장한다. 잡코리아 3개 JD 입력에 사용했다. 사람인/RPS는 같은 가설을 공식 UI 조건으로 번역하는 에이전트 실행이다. 사용자 화면에 태그만 맞으면 성공으로 세지 않는다. 실제 뤼튼 `QA Postman`의 무관한 결과를 제외하고 `Postman` 재검색/상세 확인으로 수정했다.

8. **테스트와 독립 감사**:

| 검증 | 결과 | 증거 |
|---|---|---|
| Company Intelligence + browser + archive 단위 | 52개 통과 | `verification/final-unittest.log` |
| 기존 후보 평가 | 19개 통과 | `verification/final-review-pytest.log` |
| 독립 감사 전체 tests 탐색 | 103개 통과 | `final-workflow-audit.md` |
| 최신 CI baseline | 30개 통과 | `verification/final-mutations-summary.json` |
| hash/직무/오래된 재직/충돌/출신회사 gate 변이 | 5개 모두 검출 | `verification/final-mutations.py`, `.log`, `-summary.json` |
| 이전 감사 blocker 재검증 | CI_SCOPE_PASS | `final-adversarial-closure.md` |
| 스킬 형식·설치본 일치 | PASS | `verification/skill-validation-final.json` |

→ 코드·입력 계약과 회귀 방어는 통과했다. 라이브 검색의 미열람 범위와 외부 저장 미실행은 별도 제한으로 남는다.

사용자 10개 시나리오는 `tests/test_company_intelligence.py`의 신규 회사, cache 재사용, 다른 도메인 동명 회사, 적은 표본, 현/전직 혼합, JD/조직 차이, 안정 URL 기준 동일인, 변경 사실 충돌, URL/근거 누락, channel plan 반영 테스트로 매핑된다. 기존 검사를 삭제하거나 약화하지 않았다. 단위/변이 통과를 라이브 사이트 전체 E2E 완료로 확대하지 않는다.

9. **사람이 확정할 사항**: 고객사의 실제 P&L·리딩 범위, 확인되지 않은 조직 책임자/팀 규모, 후보의 현재 이직 의사와 경력 주장 확인. 후보 컨택 및 외부 저장은 이번 승인에 포함되지 않는다. 일반 검색 클릭·증빙 정리는 사용자에게 떠넘기지 않고 실행했다.

10. **남은 제한**: 공개 표본이 작아 반복 채용 패턴을 강하게 결론내릴 수 없다. 공개 헤더도 본인 기재이며 회사의 인사 검증이 아니다. 회사 조사 CLI는 크롤러가 아니라 입력 검증/보존 도구다. Saramin 일부 이력서는 보이는 본문과 `body.innerText`가 달라 추천 위젯만 추출되었으며 상세평가로 계산하지 않았다. RPS AI 진입이 Hiring Assistant로 전환된 시도는 실패로 보존하고 일반 필터로 복구했다. 화면의 project set up 문구만으로 실제 프로젝트 생성 여부를 확정할 수 없으며, 이후 해당 경로를 중단하도록 스킬에 추가했다. 미열람 페이지/추가 쿼리/2·3촌 확장과 전 채널 과거 제안 대조는 남아 있다.

## 실제 회사 예시

번개장터 Global Team Lead JD를 파싱한 뒤 공식 `team.bgzt.co.kr` 채용 페이지와 `bgzt.co.kr`를 연결했다. 현재 공개 헤더의 Jaehyun Han, 고용 상세가 미확인인 HYUKJIN M, 과거 번개장터 경험을 공개한 Beomtaek Jeong, 2026-01-02 공식 Global 인터뷰의 Jayden/Riri를 조사했다. 공개 인물 5명 중 관련 현재 표본은 1명이다. 옛 인터뷰를 현재 조직도로 승격하지 않았다.

현재 PM의 공개 About에 있는 글로벌 커머스·ERP 연동·현장 운영 문제의 제품화와 공식 인터뷰의 PM/개발/마케팅 협업을 확인했다. 손익 책임·리딩은 JD 직접 요건이고, 출신 회사는 필수가 아니다. 이 구분을 보존하여 `크로스보더`, `글로벌 커머스`, `해외사업`을 우선 검색하고 `플랫폼 사업개발`, `팬덤 커머스`, `해외 파트너십`을 확장 가설로 만들었다. 잡코리아/사람인/RPS에서 실제 검색한 화면과 김○○·Nayoung Abby Lee의 상세 근거를 보존했다. P&L이 미확인인 후보는 확인 대기로, 기존 번개장터 InMail 이력이 있는 후보는 신규 연락 제외로 처리했다.

동일 회사의 Product Manager(Global) JD에서는 캐시를 재사용하되 출시·지표·이해관계자·운영 문제를 중심으로 새 가설을 생성했다. 뤼튼 QA Manager는 공개 인물 3명(현재 표기 1, 과거 재직 1, 고용 상세 미확인 1)을 조사했지만 QA팀 직접 표본은 0명이다. AI 개발자 이력을 QA 필수 스택으로 만들지 않고 JD의 TC·REST API·Jira·배포 프로세스에 따라 검색했다. Swagger와 Postman을 모두 필수로 요구하지 않았고, 구축 중인 자동화를 완료 실적으로 평가하지 않았다.

## 라이브 증빙·메일 정본

포지션별 `final-briefing.md`, `position-ledger.json`, `evidence-manifest.json`, `*-verified-evidence.zip`에 확인 범위를 담는다. 원장으로 본문과 첨부를 생성하고 ZIP 내 모든 파일의 SHA256을 재확인한다. 최종 메일 ID/수신자/SENT 상태/첨부 확인은 `artifacts/search-ci-20260922/mail-delivery.json`을 정본으로 한다. 앞서 상세평가 전에 보낸 3건은 중간 보고이며 완료 증빙으로 사용하지 않는다.

스킬: `.agents/skills/search/SKILL.md`. 독립 감사에 명시적으로 요청된 스킬: `~/.codex/skills/humanreview/SKILL.md`, `~/.codex/skills/codeaudit/SKILL.md`. Grok 프롬프트: `docs/engineering/search-grok-execution-prompt.md`.
