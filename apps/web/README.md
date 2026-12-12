# ValueHire Web (apps/web)

Next.js App Router + TypeScript 제품 웹 앱의 첫 증분입니다. **합성 스테이징 전용**으로,
`vc-talent-engine`의 검색 서비스(`search_service`)가 승인한 합성 프로필만 검색합니다.
실데이터 연결·운영 배포는 별도 승인 경계입니다.

## 명령

```sh
npm install
npm test        # 계약 테스트 (vitest)
npm run typecheck
npm run build
npm run dev     # http://127.0.0.1:3000
```

## 엔진 연결

`ENGINE_SEARCH_URL` (기본 `http://127.0.0.1:8752`)로 검색 서비스를 지정합니다.
엔진 시작은 `vc-talent-engine/`에서:

```sh
VC_TALENT_SEARCH_DSN="host=<socket-dir> port=<port> dbname=vc_talent_synthetic_web user=vc_staging" \
  uv run --locked python -m search_service
```

## CI 배선

`scripts/acceptance-web-search.sh`가 이 앱의 계약 테스트·타입체크·빌드와 엔진
pytest·ruff를 실행하며, `verify.yml` 27번 스텝과 `docs/sot/verification-commands.md`
표에 등록돼 있다. 로컬 pre-push 글로브에도 자동 포함된다.

## 계약

- `lib/search-contract.ts`가 엔진 `search_service/contract.py`와 같은 규칙을 소유합니다:
  쿼리 1~4096자 문자 그대로(`%`·`_`·따옴표 포함), 페이지 25/50/100(기본 50),
  offset ≥ 0, offset + page_size ≤ 200(검색 풀 상한).
- `/api/health`는 웹 상태와 엔진 도달 가능성을 함께 보고합니다.
- `/api/search`는 입력을 계약으로 검증한 뒤 엔진에 전달하고, 엔진 응답을 계약으로
  재검증한 뒤 반환합니다. 엔진 오류 코드는 상태 코드와 함께 그대로 전달합니다.
- 결과 표시는 합성 후보 ID뿐입니다. 이름·학력·경력 등 표시 필드와 근거 enrich는
  다음 Work Unit에서 추가하며, 없는 값을 만들어내지 않습니다.
