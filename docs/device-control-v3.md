ValueHire Device Control v3 개발 계획과 실기기 판정
개발 판정
로컬 모의 검증은 통과했다. 실기기 운용은 보류한다. 16GiB Mac에서 ADB 연결 목록은 비어 있었고 활성 개발 경로는 Command Line Tools였다. 실기기 부하를 가하기 전 swap 사용량은 약 7.8GiB였다. 이 값 하나로 성능 저하를 판단할 수 없다.

구현과 실행
tools/device_control에서 python3 -m unittest discover -s tests -v로 검증한다. devices.example.json을 권한 600의 devices.json으로 복사하고 실제 USB 식별자를 입력한다. 각 앱 프로젝트의 식별자는 kr.valueconnect.deviceprobe이며 fixtures의 SwiftUI 또는 Java 소스를 사용한다. Android의 launcher는 .MainActivity다. 토큰 두 개를 secrets.token_urlsafe(32)로 각각 생성해 VC_OWNER_TOKEN과 VC_AGENT_TOKEN 환경 변수로 제공하고 python3 service.py --config devices.json으로 실행한다.
Appium은 iPad 4723, Android 4725 포트의 루프백에 각각 실행한다. 실기기 설치와 운전자 인계를 확인한 기기만 test_enabled를 켠다. 서버는 MANUAL에서 시작한다. owner는 /v1/mode에서 device, mode, checked를 제출하고 agent는 /v1/probe에서 device와 고유 request_id를 제출한다. GET /v1/devices는 agent 권한으로 상태와 USB 목록 대조 결과를 반환한다. POST 본문은 JSON이고 인증은 Bearer다.

적대 검증
세션 시작 자체가 공개된 화면을 바꿀 수 있다. 시작 전 사용자가 fixture를 열고 수동 제어를 끝낸다. 전경 확인 후 클릭까지 사용자 개입 가능성이 남는다. 통화·알림 오버레이도 전경 패키지 이름만으로 배제할 수 없다. 개인폰에서 간섭 시 HALTED로 전환하고 실험을 중단한다. 세션 삭제 실패나 응답 유실 후 원격 세션이 남을 수 있다. 자동 재시도 없이 앱과 세션을 직접 확인한 뒤 MANUAL을 거쳐 복귀한다. 모드와 중복 기록은 프로세스 수명 동안만 유지된다. Appium과 ADB에 직접 접근 가능한 같은 계정의 프로세스는 API 권한 검사 밖에 있다.

실기기 개발 순서
1. Android에서 USB 재연결 5회, scrcpy 한글 입력·회전·통화 인계를 확인한다. ADB가 USB 운송 표시를 제공하는지 검사한다. 실제 OS에 맞춰 JDK·SDK·드라이버 버전을 기록한다.
2. iPad에서 Xcode 서명·WDA 세션을 확인한다. USB 연결 목록, fixture 접근성 식별자 및 실제 증가 값을 대조한다. 서명 만료와 잠금 후 복구를 시험한다.
3. 각 기기 100회에서 성공률 98% 이상, 잘못된 기기 및 외부 작업 0건을 요구한다. 세션 시작과 명령 지연 p50/p95를 분리하고 4~8시간 동시 운용 중 장애를 최소 10회 유도한다. 한 기기의 장애 중 다른 기기의 성공을 기록한다. 기존 업무 지연·메모리 압력·발열을 같은 조건에서 비교한다.
4. 개인정보 노출, 오조작 또는 기존 업무 저하가 있으면 해당 범위를 중단한다. MCP·DB·대시보드·Recruiter 연동은 이번 구현 범위 밖이다. 3~5일은 개발 공수 가정이고 시간 절감률은 미측정이다.
