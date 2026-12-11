# 합성 데이터 검토 화면

격리된 합성 DB에 마이그레이션을 적용한다. 스테이징 관리자는 전용 로그인 역할에 `matching_review_backend`를 부여하고, `matching.reviewer_assignment`에 검토자 UUID와 승인된 직무 버전 UUID를 등록한다. 기술 운영 계정이나 migrator 계정으로 화면을 실행하면 시작 검사를 통과할 수 없다.

로컬에서 만든 검토자별 무작위 접속 키의 SHA-256 값을 `VC_TALENT_REVIEW_CREDENTIALS`에 JSON 객체로 설정한다. 객체 키는 검토자 UUID다. `VC_TALENT_REVIEW_DSN`에는 합성 DB 전용 Unix 소켓 DSN을 설정한다. 접속 키 원문은 실행 설정과 로그에 저장하지 않는다.

```sh
uv run --locked python -m review
```

기본 주소는 `http://127.0.0.1:8751`이다. 직무 배정과 현재 권한은 조회 및 검토 결정마다 확인한다. 세션은 30분 또는 서버 종료 시 만료된다. 화면에는 권한 범위 안의 근거 절과 위치가 표시된다. 합성 구성에는 원본 문서 저장소 연결이 없다.

알림 발송 어댑터는 구성되어 있지 않다. PostgreSQL outbox는 권한을 확인한 불투명 ID만 작업자에 반환한다. 결과가 불명확한 배송은 `DELIVERY_UNKNOWN`으로 보존되며 송신 작업에서 자동으로 다시 가져가지 않는다.
