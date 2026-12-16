"""Second-pass checks. Original model output stays immutable. Review results are separate."""

import json, re, hashlib
from local import ROOT, lock_down
from queue_jobs import connect
from indexer import source
from engine import score, validate, EXCLUDE, NEG

# Explicit conjunctive tests; alternatives are grouped within individual expressions.
RULES = [
    (
        r"^Production Kubernetes",
        [
            r"\b(kubernetes|k8s|eks|gke|aks)\b",
            r"프로덕션|production|실서비스|상용 환경",
            r"운영|operated|managed",
        ],
    ),
    (
        r"리눅스 기반 로봇",
        [r"linux|리눅스", r"로봇|robot", r"개발|구현|designed|implemented"],
    ),
    (r"^Git 사용 가능", [r"\bgit\b", r"사용|버전 관리|브랜치|commit|rebase"]),
    (r"Linux 환경에? ?(을 )?기본", [r"\blinux\b|리눅스", r"개발|운영|구축|사용|관리"]),
    (
        r"RESTful API 설계",
        [r"restful api|rest api", r"설계|designed", r"개발|구현|implemented"],
    ),
    (
        r"서버·백엔드 개발 실무|Backend 개발 실무",
        [r"서버|백엔드|backend", r"개발|구현|developed|implemented"],
    ),
    (
        r"프론트엔드를 개발",
        [
            r"\breact\b|vue",
            r"프론트엔드|front.end|웹",
            r"개발|구현|developed|implemented",
        ],
    ),
    (
        r"Python, Bash 등 스크립트",
        [r"python|bash", r"자동화|스크립트|script", r"작성|구현|개발|automated"],
    ),
    (
        r"모니터링·관측 도구 활용",
        [
            r"prometheus|grafana|elasticsearch|jaeger",
            r"모니터링|관측|observability|monitoring",
            r"구축|설정|운영|implemented",
        ],
    ),
    (r"시스템 장애 분석", [r"장애|incident", r"분석|rca|원인", r"해결|복구|방지|조치"]),
    (
        r"Git 기반 협업",
        [r"\bgit\b", r"협업|코드 리뷰|pull request", r"버전 관리|브랜치|rebase"],
    ),
    (
        r"실제 산업 문제",
        [
            r"공정|제조|산업",
            r"데이터|센서|data",
            r"예측|이상탐지|모델링",
            r"적용|구축|개발",
        ],
    ),
    (
        r"Python, Java, Kotlin|Python, Java, Scala",
        [
            r"\b(python|java|kotlin|scala|node.js|go)\b",
            r"백엔드|backend|서버|api",
            r"개발|구현|implemented|developed",
        ],
    ),
    (r"하드웨어 제품의 전장", [r"로봇|자동차|하드웨어|장비", r"전장|하네스", r"설계"]),
    (
        r"3D CAD를 활용",
        [r"3d cad|solidworks|catia", r"부품", r"어셈블리|조립체", r"설계"],
    ),
]


def rule(req, quote):
    if (
        EXCLUDE.search(quote)
        or not quote
        or re.search(
            "참여|팀 전체|지원만|세미나|교육|수업|예정|모집|우대|assist|강의|수강|희망|관심|경험이 있는|요구사항|자격요건",
            quote,
            re.I,
        )
    ):
        return None
    if req["minimum_months"] or req.get("condition"):
        return None
    if quote.strip() == req["text"].strip() + " 경험 없음":
        return "NOT_MET"
    if NEG.search(quote) or re.search(
        r"못했|안 했|없음|아님|not |without |수행하지|경험은 없", quote, re.I
    ):
        return None
    for trigger, all_of in RULES:
        if re.search(trigger, req["text"], re.I) and all(
            re.search(term, quote, re.I) for term in all_of
        ):
            if "Kotlin" in req["text"] and re.search("scala", quote, re.I):
                continue
            if "Scala" in req["text"] and re.search(
                r"kotlin|node.js|\bgo\b", quote, re.I
            ):
                continue
            return "CONFIRMED"
    return None


def refine(res, role, body):
    validate(res, body)
    taken = set()
    changes = []
    facts = res["verified_evidence"]
    for name, defs in [
        ("mandatory_requirements", role["mandatory"]),
        ("preferred_requirements", role["preferred"]),
    ]:
        if [r["id"] for r in res[name]] != [r["id"] for r in defs]:
            raise ValueError("omitted requirements")
        for item, req in zip(res[name], defs):
            old = item["status"]
            candidates = [(rule(req, x["quote"]), x) for x in facts]
            matches = [(s, x) for s, x in candidates if s and x["id"] not in taken]
            if len(set(s for s, x in matches)) > 1:
                item.update(status="UNKNOWN", evidence=[])
                res["risks"].append("conflicting evidence")
            elif matches:
                state, x = matches[0]
                item.update(status=state, evidence=[x["id"]])
                taken.add(x["id"])
            elif old == "CONFIRMED" and (
                not item["evidence"] or any(i in taken for i in item["evidence"])
            ):
                item["status"] = "PARTIAL"
            if item["status"] == "CONFIRMED":
                taken.update(item["evidence"])
            if old != item["status"]:
                changes.append([item["id"], old, item["status"], item["evidence"]])
    must, pref = res["mandatory_requirements"], res["preferred_requirements"]
    credits = {}
    for k, f in [("education", "related_degree"), ("career", "delivery")]:
        # If a second pass added evidence, independent credits must be re-linked by the reviewer.
        if not changes and res["score_breakdown"][k]:
            credits[f] = res["score_breakdown"][k]
    parts, confirmed, pending, ceiling = score(must, pref, credits)
    pending_ids = [
        item["id"] for item in must + pref if item["status"] in ("UNKNOWN", "PARTIAL")
    ]
    gaps = pending_ids + [
        "related_degree",
        "research",
        "delivery",
        "continuity",
        "scope",
        "salary",
    ]
    gaps = [g for g in gaps if g not in credits]
    if not must:
        gaps.append("missing mandatory definition")
    res.update(
        score_breakdown=parts,
        confirmed_score=confirmed,
        pending_score=pending,
        maximum_possible_score=ceiling,
        unknown_information=gaps,
        verification_questions=[
            r["text"] + " — 개인 역할, 기간, 산출물 확인"
            for r in role["mandatory"] + role["preferred"]
            if r["id"] in gaps
        ],
        review_status="MANDATORY_GAP"
        if any(x["status"] == "NOT_MET" for x in must)
        else "PENDING",
    )
    res["risks"].append("independent credit evidence pending")
    validate(res, body)
    return changes


def run(db):
    src = source()
    db.execute(
        "create table if not exists checked(key text primary key,version text,body text,changes text)"
    )
    version = hashlib.sha256((ROOT / "review.py").read_bytes()).hexdigest()
    for row in db.execute(
        """select j.key,j.src,j.role,r.body from jobs j join results r using(key)
        left join checked c using(key) where j.status='done' and (c.version is null or c.version<>?)""",
        (version,),
    ).fetchall():
        res = json.loads(row["body"])
        role = json.loads(row["role"])["content"]
        text = src.execute(
            "select body from captures where id=?", (row["src"],)
        ).fetchone()[0]
        changes = refine(res, role, text)
        with db:
            db.execute(
                "insert or replace into checked values(?,?,?,?)",
                (row["key"], version, json.dumps(res), json.dumps(changes)),
            )

    from approvals import apply

    apply(db, src)


if __name__ == "__main__":
    lock_down()
    run(connect())
