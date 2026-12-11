# 합성 스테이징 철회 저널

`VC_TALENT_TEST_DSN`은 전용 로컬 Unix 소켓과 `vc_talent_synthetic` 접두사를 사용한다. PostgreSQL 백업과 별도의 경로에 저널을 보관하고, 신뢰할 수 있는 최신 체크포인트를 백업 경계 밖에 기록한다. POSIX 권한으로 접근을 제한하며, 스테이징 키 파일은 실행 계정이 소유해야 한다. JSON에는 `active_key_version`, `journal_keys`(버전별 Base64 AES-256 키), `identity_key_versions`(복원 범위의 키 버전 배열)을 넣는다. 예전 저널을 읽을 때는 해당 프레임의 암호화 키가 필요하다. 실행 인자나 로그에 키 값을 쓰지 않는다.

```sh
uv run --locked python -m ops.replay_deletions --journal "$VCTE_JOURNAL" --keyring "$VCTE_KEYRING" watch
uv run --locked python -m ops.replay_deletions --journal "$VCTE_JOURNAL" --keyring "$VCTE_KEYRING" watch-loop --interval 30
```

감시 성공 시 출력되는 `sequence:digest`가 체크포인트다. 오류가 지속되면 검토·평가 권한이 저널 검증 시각 5분 후 만료된다. 저널 파일 접근이나 무결성 검사에서 명시적으로 오류가 발생하면 감시 프로세스는 즉시 DB에서 신규 노출을 차단한다.

1. 검토 서버와 워커가 꺼진 별도 DB에 복원한다.
2. 백업과 별도로 보존한 체크포인트로 저널을 재생한다. 재생이 끝나도 접근은 차단 상태를 유지한다.
3. 원천 권한과 JD를 대조하고 철회된 결과와 개인 데이터가 노출되지 않는지 검사한다.
4. 담당자가 검사를 승인하면 같은 체크포인트를 사용해 차단을 해제한다. 승인 전 저널이 추가로 갱신되면 재생과 검사를 다시 실행한다.

```sh
uv run --locked python -m ops.replay_deletions --journal "$VCTE_JOURNAL" --keyring "$VCTE_KEYRING" restore --checkpoint "$VCTE_TRUSTED_HEAD"
uv run --locked python -m ops.replay_deletions --journal "$VCTE_JOURNAL" --keyring "$VCTE_KEYRING" resume --checkpoint "$VCTE_TRUSTED_HEAD" --signed-off
```

이 절차는 합성 스테이징용이다. 운영 전에는 승인된 외부 저널 저장소와 별도 권한 서비스, 복원 시 실행하는 재삭제 절차, 상시 감시의 장애 알림을 검증한다.
