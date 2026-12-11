"""Escaped, server-rendered review pages."""

from datetime import datetime
from html import escape
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

_LABELS = {
    "REVIEW_READY": "검토 가능",
    "HOLD": "확인 대기",
    "KO_PROPOSED": "필수 요건 미충족 제안",
    "REVIEW_REQUIRED": "원문 검토 필요",
    "TECH_ERROR": "기술 오류",
    "BELOW_REVIEW_THRESHOLD": "검토 기준 미달",
}
_STYLES = """
* { box-sizing: border-box }
body { margin: 0; background: #f5f7fa; color: #172438;
font: 16px/1.55 -apple-system, BlinkMacSystemFont, system-ui, sans-serif }
header { background: #12283a; color: #fff; padding: 15px max(24px, calc((100% - 1200px)/2));
display: flex; align-items: center; justify-content: space-between; gap: 15px }
header a { color: #fff; text-decoration: none; font-weight: 700 }
main { max-width: 1248px; margin: auto; padding: 28px 24px 48px }
h1 { font-size: 1.65rem; margin: 0 0 18px }
h2 { font-size: 1.05rem; margin-top: 0 }
article { padding: 20px; border: 1px solid #d4dee8; background: #fff; border-radius: 10px;
margin: 0 0 16px; overflow-wrap: anywhere }
nav { display: flex; flex-wrap: wrap; gap: 12px; margin-bottom: 20px }
nav a { display: inline-block; padding: 7px 12px; border-radius: 6px; background: #e4edf4 }
nav a[aria-current=page] { background: #164e6e; color: #fff }
a { color: #135578 }
small { color: #435772 }
.grid { display: grid; gap: 20px; grid-template-columns: repeat(2, minmax(0, 1fr)) }
.grid article { height: 100% }
label { display: block; margin: 10px 0 }
input, select, textarea, button { font: inherit; padding: 7px; border: 1px solid #9babbb;
border-radius: 5px }
input[type=password], textarea { width: 100% }
button { background: #164e6e; color: #fff; border-color: #164e6e; cursor: pointer }
header button { background: transparent; border-color: #a6b8c7 }
li { margin-bottom: 6px }
.evidence { border-left: 3px solid #397389; padding-left: 12px; white-space: pre-wrap;
overflow-wrap: anywhere }
.narrow { max-width: 480px }
@media (max-width: 720px) { .grid { grid-template-columns: 1fr; margin-bottom: 16px } }
"""


def _text(value) -> str:
    return escape(str(value), quote=True) if value is not None else ""


def _seoul(value) -> str:
    try:
        dt = datetime.fromisoformat(str(value))
        return _text(dt.astimezone(ZoneInfo("Asia/Seoul")).strftime("%Y-%m-%d %H:%M KST"))
    except ValueError:
        return "확인 필요"


def page(title: str, body: str, csrf: str = "") -> str:
    sign_out = ""
    if csrf:
        sign_out = (
            '<form method="post" action="/logout">'
            f'<input type="hidden" name="csrf" value="{_text(csrf)}">'
            "<button>로그아웃</button></form>"
        )
    return f"""<!doctype html>
<html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{_text(title)} · VC Talent Engine</title>
<style>{_STYLES}</style>
<header><a href="/">VC Talent Engine</a>{sign_out}</header>
<main><h1>{_text(title)}</h1>{body}</main></html>"""


def login() -> str:
    return page(
        "합성 검토 환경",
        """<article class="narrow"><form method="post" action="/login">
<label>검토자 접속 키<input name="credential" type="password" required maxlength="128" autocomplete="off"></label>
<button>로그인</button></form></article>""",
    )


def results(items: list[dict], offset: int, discovery: bool, csrf: str) -> str:
    links = [
        ("검토 대기열", "/", not discovery),
        ("평가된 대안", "/?discovery=true", discovery),
        ("추가 후보 탐색", "/discovery", False),
    ]
    nav = "".join(
        f'<a href="{url}"{" aria-current=page" if current else ""}>{label}</a>'
        for label, url, current in links
    )
    cards = (
        "".join(
            f'<article><a href="/results/{_text(row["id"])}">{_text(row["candidate_id"])}</a>'
            f"<p>{_text(_LABELS.get(row['status'], row['status']))} · 직무 {_text(row['job_version_id'])}</p>"
            f"{_ranges(row)}</article>"
            for row in items
        )
        or "<article>표시할 수 있는 평가가 없습니다.</article>"
    )
    previous = (
        f'<a href="/?offset={max(0, offset - 30)}&discovery={str(discovery).lower()}">이전</a>'
        if offset
        else ""
    )
    following = (
        f'<a href="/?offset={offset + 30}&discovery={str(discovery).lower()}">다음</a>'
        if len(items) == 30
        else ""
    )
    return page("후보 검토", f"<nav>{nav}</nav>{cards}<nav>{previous}{following}</nav>", csrf)


def discovery(jobs, active_job, query, offset, items, csrf):
    options = "".join(
        f'<option value="{_text(job["job_version_id"])}"'
        f"{' selected' if job['job_version_id'] == active_job else ''}>"
        f"{_text(job['job_version_id'])} (버전 {_text(job['version'])})</option>"
        for job in jobs
    )
    cards = (
        "".join(
            f"<article><strong>{_text(item['candidate_id'])}</strong>"
            f"<p>{'기본 프로필' if item['quality'] == 'BASIC' else '상세 검토 대상'}</p>"
            f"<small>관측 {_seoul(item['observed_at'])}</small></article>"
            for item in items
        )
        or "<article>표시할 수 있는 추가 후보가 없습니다.</article>"
    )
    parameters = urlencode({"job": active_job, "q": query})
    navigation = "".join(
        f'<a href="/discovery?{_text(parameters)}&amp;offset={start}">{label}</a>'
        for start, label in [(max(0, offset - 30), "이전"), (offset + 30, "다음")]
        if (label == "이전" and offset) or (label == "다음" and len(items) == 30)
    )
    search = (
        f"""<article><form method="get" action="/discovery">
<label>직무 버전 <select name="job" required>{options}</select></label>
<label>경력 키워드 <input name="q" minlength="2" maxlength="64" value="{_text(query)}"></label>
<button>탐색</button></form></article>"""
        if options
        else ""
    )
    return page(
        "추가 후보 탐색",
        f'<nav><a href="/">후보 검토로 돌아가기</a></nav>{search}{cards}<nav>{navigation}</nav>',
        csrf,
    )


def _ranges(row: dict) -> str:
    if row["status"] == "TECH_ERROR":
        return "<p>평가 오류로 점수를 표시할 수 없습니다.</p>"
    return (
        f"<p>직무 역량 {_text(row['score_min'])}–{_text(row['score_max'])} / 90"
        f" · 조건 부합 {_text(row['condition_min'])}–{_text(row['condition_max'])} / 10</p>"
    )


def _requirements(nodes: list[dict], decisions: dict) -> str:
    items = []
    for node in nodes:
        decision = decisions.get(node.get("id"), {})
        refs = " ".join(
            f'<a href="#e-{_text(ref)}">{_text(ref)}</a>'
            for ref in decision.get("evidence_ids", [])
        )
        status = " · ".join(
            _text(value)
            for value in [
                decision.get("state", decision.get("proposed_state")),
                decision.get("reason"),
            ]
            if value
        )
        nested = _requirements(node.get("children", []), decisions)
        items.append(
            f"<li><strong>{_text(node.get('id'))}</strong> {_text(node.get('source_quote'))}"
            f"<br><small>{_text(node.get('op'))} {status} {refs}</small>{nested}</li>"
        )
    return f"<ul>{''.join(items)}</ul>" if items else ""


def detail(row: dict, csrf: str) -> str:
    result_id = _text(row["id"])
    output = row.get("evidence_json") or {}
    decisions = {leaf["id"]: leaf for leaf in output.get("requirements", [])}
    tree = _requirements((row.get("rubric") or {}).get("roots", []), decisions)
    freshness = "".join(
        f"<li>{_text(source['source'])}"
        f" · 원천 목록 {_seoul(source.get('last_id_snapshot_success'))}"
        f" · 내용 대조 {_seoul(source.get('last_content_snapshot_success'))}</li>"
        for source in row.get("freshness", [])
    )
    segments = "".join(
        f'<div id="e-{_text(item["local_id"])}"><p><strong>{_text(item["local_id"])}</strong>'
        f" <small>페이지 {_text(item['page'])} · 블록 {_text(item['block'])}"
        f" · 섹션 {_text(item['section_id'])}</small></p>"
        f'<p class="evidence">{_text(item["canonical_text"])}</p></div>'
        for item in row.get("segments", [])
    )
    cited, count = output.get(
        "evidence_coverage",
        (
            sum(bool(decision.get("evidence_ids")) for decision in decisions.values()),
            len(decisions),
        ),
    )
    missing = ", ".join(_text(ident) for ident in output.get("unknown_items", []))
    missing_status = f"<p>확인할 요건 {missing}</p>" if missing else ""
    confirm = (
        '<option value="CONFIRM_KO">필수 요건 미충족 확인</option>'
        if row["status"] == "KO_PROPOSED"
        else ""
    )
    form = f"""<article><h2>검토 결정</h2><form method="post" action="/results/{result_id}/feedback">
<input type="hidden" name="csrf" value="{_text(csrf)}">
<label>결정 <select name="verdict">
<option value="ADVANCE_REVIEW">다음 검토 진행</option><option value="FOLLOW_UP">추가 확인</option>
{confirm}<option value="REPROCESS">재평가 요청</option>
</select></label><label>사유 <select name="reason_code">
<option value="EVIDENCE_VERIFIED">근거 확인</option><option value="MISSING_DATA">정보 부족</option>
<option value="CONFLICTING_EVIDENCE">근거 충돌</option><option value="RUBRIC_CORRECTION">배점 보정</option>
</select></label><label>점수 보정 <input type="number" name="adjustment" min="-5" max="5" value="0"></label>
<label>판단 근거<textarea name="rationale" maxlength="300"></textarea></label><button>기록</button></form></article>"""
    reviews = "".join(
        f"<li>{_text(review['verdict'])} · {_text(review['reason_code'])}"
        f" · 보정 {_text(review['adjustment'])} · {_seoul(review['reviewed_at'])}"
        f"<br>{_text(review['rationale'])}</li>"
        for review in row.get("reviews", [])
    )
    title = _LABELS.get(row["status"], row["status"])
    return page(
        "평가 및 근거",
        f"""<nav><a href="/">후보 검토로 돌아가기</a></nav>
<article><h2>{_text(title)}</h2>{_ranges(row)}
<p>근거가 연결된 요건 {_text(cited)} / {_text(count)}</p>{missing_status}
<p><small>직무 {_text(row["job_version_id"])} · 프로필 {_text(row["profile_version_id"])}
· 엔진 {_text(row["release_id"])} · 기준일 {_text(row["as_of_date"])}</small></p>
<ul aria-label="원천 최신성">{freshness}</ul></article>
<div class="grid"><article><h2>승인된 직무 요건</h2>{tree}</article>
<article><h2>후보 근거와 문맥</h2>{segments or "<p>연결된 근거가 없습니다.</p>"}</article></div>
<p></p>{form}<article><h2>검토 이력</h2><ul>{reviews}</ul></article>""",
        csrf,
    )
