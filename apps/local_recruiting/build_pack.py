"""Compile bounded, position-scoped knowledge. Source files stay outside Git."""

import json, re, datetime
from local import STATE, fingerprint, ROOT

K = STATE / "knowledge"


def put(group, pid, cid, source, content, updated=None, approved=False):
    today = datetime.date.today().isoformat()
    meta = dict(
        source=source,
        created=today,
        updated=updated or today,
        company_id=cid,
        position_id=pid,
        version=fingerprint([source, content])[:16],
        approved=approved,
        valid_from=updated or today,
        valid_until=None,
        facts="verbatim fields or labelled operating instructions",
        inferences="review only",
    )
    dest = K / group / (fingerprint(pid)[:24] + ".json")
    dest.parent.mkdir(exist_ok=True, parents=True)
    data = dict(meta=meta, content=content)
    dest.write_text(json.dumps(data, ensure_ascii=False, indent=2))
    return data


def requirements(lines, kind):
    out = []
    for line in lines:
        if not line or re.search(
            r"연령|성별|출신지|생년월일|\d+세|공고 링크|https://", line
        ):
            continue
        years = re.search(r"(\d+)\s*년\s*이상", line)
        out.append(
            dict(
                id=f"{kind}-{len(out) + 1:03}",
                text=line,
                logic="AND",
                alternatives=[],
                accepts="직접 수행한 과업·도구·산출물 또는 원문에 명시된 자격",
                rejects="키워드만 기재, 팀 실적, 대체 불가 기술",
                synonyms=[],
                non_equivalent=[],
                minimum_level=None,
                minimum_months=12 * int(years[1]) if years else None,
                customer_confirmed=False,
                missing="UNKNOWN",
            )
        )
    return out


def compile_role(r):
    pid = r["position_id"]
    cid = "local:" + fingerprint(r["company"])[:16]
    src = r["source"]
    must = requirements(r["must"], "MUST")
    if r.get("or"):
        group = requirements(["경력자 한정. 직접 실무 중 하나 이상"], "MUST")[0]
        group.update(
            id=f"MUST-{len(must) + 1:03}",
            logic="OR",
            alternatives=r["or"],
            condition="experienced",
        )
        must.append(group)
    pref = requirements(r["preferred"], "PREF")
    if r["feedback"]:
        put("hiring_manager_feedback", pid, cid, r["sheet"], r["feedback"])
    if "docs.google.com/document/" in src:
        put(
            "golden_sample_jds",
            pid,
            cid,
            src,
            dict(must=r["must"], preferred=r["preferred"], choices=r["or"]),
            r["updated"],
        )
    put("company_profiles", pid, cid, src, dict(company=r["company"]))
    role = dict(
        position_id=pid,
        title=r["title"],
        company_id=cid,
        state=r["state"],
        keywords=r["keywords"],
        purpose=dict(
            business_problem=None,
            technical_problem=None,
            role=r["role"],
            initial_outcomes=None,
            gap=None,
            independence=None,
        ),
        mandatory=must,
        preferred=pref,
        feedback=r["feedback"],
        source=src,
        verify=[
            f"{k} 관련 직접 맡은 과업과 기간, 결과물을 확인" for k in r["keywords"]
        ],
        risks=["동일 기술명만으로 숙련도 부여 금지", "원문과 고객 피드백 충돌 시 보류"],
    )
    data = put("position_playbooks", pid, cid, src, role, r["updated"])
    if r["keywords"]:
        first = r["keywords"][0].split("|")[0]
        last = r["keywords"][-1].split("|")[0]
        for group, examples in [
            (
                "positive_examples",
                [
                    (
                        "practice",
                        f"{first} 기반 기능을 직접 구현하고 {last} 검증을 담당했다",
                        "직접 수행 동사. 다른 요건은 별도 검토",
                    ),
                    (
                        "implicit",
                        f"{last} 장애를 재현해 원인을 분석하고 개선했다",
                        "제품명 없이 책임 근거 확인",
                    ),
                    (
                        "borderline",
                        f"{first} 모듈을 공동 개발했다",
                        "70~80점대라도 책임 범위 확인",
                    ),
                    (
                        "feedback",
                        r["feedback"] or f"{first}의 고객 적용 범위를 확인했다",
                        "피드백의 직무 일치 확인",
                    ),
                ],
            ),
            (
                "negative_examples",
                [
                    (
                        "unrelated",
                        f"{first} 분야 채용 행사를 지원했다",
                        "직접 기술 업무 아님",
                    ),
                    ("keyword", f"{first} 온라인 수업 수강", "학습만 확인"),
                    (
                        "density",
                        f"인재 밀도 상위. {first} 세미나 참석",
                        "밀도에 의한 가산 금지",
                    ),
                    (
                        "rematch",
                        f"{first} 팀의 구매 계약만 담당했다",
                        "다른 직무 검토. 직접 실무 미확인",
                    ),
                ],
            ),
        ]:
            put(
                group,
                pid,
                cid,
                "synthetic regression fixtures",
                [
                    dict(
                        type=t,
                        synthetic=True,
                        evidence=q,
                        jd=data["meta"]["version"],
                        assessment={"ownership": reason, "other": "UNKNOWN"},
                        reason=reason,
                        common_error="키워드만으로 충족 판정",
                        outcome="HUMAN_REVIEW",
                    )
                    for t, q, reason in examples
                ],
            )
    return data


def build():
    roles = json.loads((STATE / "inputs/sheet.json").read_text())
    tasks = json.loads((STATE / "inputs/positions.json").read_text())
    for t in tasks:
        if (
            t["kind"] != "custom"
            or "중복·집계제외" in t["title"]
            or any(r["position_id"] == t["id"] for r in roles)
        ):
            continue
        sections = {"must": [], "preferred": []}
        section = None
        for line in t["jd"].splitlines():
            s = line.strip()
            if re.fullmatch(
                r"[\W\d]*(자격\s*요건|필수\s*요건|Requirements|지원\s*자격)[\W]*",
                s,
                re.I,
            ):
                section = "must"
            elif re.fullmatch(
                r"[\W\d]*(우대\s*사항|Preferred Qualifications)[\W]*", s, re.I
            ):
                section = "preferred"
            elif re.search(
                "채용 절차|근무 조건|지원 방법|전형 절차|복리후생|채용절차|혜택", s
            ):
                section = None
            elif (
                section
                and 6 < len(s) < 220
                and len(sections[section]) < 18
                and not re.search(r"@|연락|담당자|\d{3}-|https?://", s)
            ):
                sections[section].append(s)
        roles.append(
            dict(
                position_id=t["id"],
                title=t["title"],
                company=t["title"].split(",")[0],
                role=None,
                feedback=None,
                sheet=None,
                updated=datetime.datetime.fromtimestamp(int(t["date"]) / 1000)
                .date()
                .isoformat(),
                source="ClickUp/" + t["id"],
                state="UNRESOLVED",
                keywords=[],
                **sections,
                **{"or": []},
            )
        )
    data = [compile_role(r) for r in roles]
    put(
        "source_registry",
        "registry",
        None,
        "curated input snapshot",
        [x["meta"] for x in data],
    )
    for key, body in json.loads((ROOT / "knowledge/guidance.json").read_text())[
        "content"
    ].items():
        put(key, "global", None, "teacher v2", body)
    print(
        len(data),
        sum(bool(d["content"]["mandatory"]) for d in data),
        sum(d["content"]["state"] == "가능" for d in data),
    )


if __name__ == "__main__":
    build()
