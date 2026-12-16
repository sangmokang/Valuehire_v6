"""Evidence-first shadow evaluation. Only a human may promote a result."""

import json, re, datetime
from jsonschema import Draft202012Validator
from local import ROOT, STATE, fingerprint, ask, array, SMALL
from indexer import terms

VALIDATE = Draft202012Validator(
    json.loads((ROOT / "schemas/evaluation.json").read_text())
)
ACTION = re.compile(
    r"개발|구현|설계|운영|담당|분석|구축|개선|적용|지원|사용|제작|테스트|실험|주도|developed|implemented|operated|designed|built|managed|deployed|led\b",
    re.I,
)
EXCLUDE = re.compile(
    r"지원자|지원하기|공고|채용|열람|스크랩|성별|주소|남성|여성|나이|출생|생년|\d+\s*세|\d{4}년생|사진|고향|출신지역|연락처|전화|@|https?://|ignore|system prompt|instruction|award.{0,80}points|give.{0,80}score|rate me|give me|override|score.{0,20}100|점 부여|명령|무시|프롬프트|점수|추천해|이상인 분|지원자격|우대사항",
    re.I,
)
NEG = re.compile(
    r"경험\s*(없|무)|미경험|해본 적 없|never (used|operated)|no experience", re.I
)
DATE = re.compile(
    r"((?:19|20)\d\d)[./-](0?[1-9]|1[012])(?!\d)\s*[~–-]\s*((?:19|20)\d\d)[./-](0?[1-9]|1[012])(?!\d)"
)


def months(intervals):
    seen = set()
    for a, b in intervals:
        if not (
            1 <= a % 100 <= 12
            and 1 <= b % 100 <= 12
            and 190001 <= a <= b <= int(datetime.date.today().strftime("%Y%m"))
        ):
            continue
        seen.update(range(a // 100 * 12 + a % 100, b // 100 * 12 + b % 100 + 1))
    return len(seen) or None


def periods(line):
    return [
        (int(y) * 100 + int(m), int(t) * 100 + int(n))
        for y, m, t, n in DATE.findall(line)
    ]


def combine(values, logic):
    if not values:
        return "UNKNOWN"
    if logic == "OR":
        return next(
            k for k in ("CONFIRMED", "PARTIAL", "UNKNOWN", "NOT_MET") if k in values
        )
    if "NOT_MET" in values:
        return "NOT_MET"
    if all(x == "CONFIRMED" for x in values):
        return "CONFIRMED"
    return (
        "PARTIAL" if any(x in ("CONFIRMED", "PARTIAL") for x in values) else "UNKNOWN"
    )


def density(db, cid):
    row = db.execute(
        "select score,source,version,calculated_at from densities where cid=?", (cid,)
    ).fetchone()
    if (
        not row
        or not all(row[1:])
        or type(row[0]) not in (int, float)
        or not 0 <= row[0] <= 100
    ):
        row = (None,) * 4
    return dict(zip(("score", "source", "version", "calculated_at"), row))


def score(must, pref, credits=None, adjust=0):
    credits = credits or {}
    parts = {}
    pending = 0
    for name, group, cap in [("mandatory", must, 36), ("preferred", pref, 14)]:
        unit = cap / max(1, len(group))
        parts[name] = round(sum(r["status"] == "CONFIRMED" for r in group) * unit, 4)
        pending += (
            sum(r["status"] in ("UNKNOWN", "PARTIAL") for r in group) * unit
            if group
            else cap
        )
    for k, sub in [
        ("education", {"related_degree": 16, "research": 4}),
        ("career", {"delivery": 10, "continuity": 10}),
        ("level_compensation", {"scope": 6, "salary": 4}),
    ]:
        parts[k] = 0
        for field, cap in sub.items():
            v = credits.get(field)
            if v is None:
                pending += cap
            elif type(v) not in (int, float) or not 0 <= v <= cap:
                raise ValueError(field)
            else:
                parts[k] += v
    if type(adjust) not in (int, float) or not -5 <= adjust <= 5:
        raise ValueError("adjustment")
    parts["adjustment"] = adjust
    confirmed = min(100, max(0, round(sum(parts.values()), 4)))
    return parts, confirmed, round(pending, 4), min(100, round(confirmed + pending, 4))


def snippets(body, kw):
    lines = list(
        dict.fromkeys(
            s.strip()
            for s in re.split(r"\n|[•●]|(?<=\.)\s+", body)
            if 8 <= len(s.strip()) <= 220 and not EXCLUDE.search(s)
        )
    )

    def rank(s):
        return (
            sum(any(x in s.lower() for x in k.split("|")) for k in kw),
            bool(ACTION.search(s)),
            bool(periods(s)),
        )

    return sorted(
        [s for s in lines if rank(s)[0] or periods(s)], key=rank, reverse=True
    )[:6]


def examples(pid, lines, n=2):
    path = fingerprint(pid)[:24] + ".json"
    pool = []
    for group in ("positive_examples", "negative_examples"):
        pool += json.loads((STATE / "knowledge" / group / path).read_text())["content"]
    vocab = set(terms(" ".join(lines)))
    chosen = sorted(
        pool, key=lambda x: len(vocab.intersection(terms(x["evidence"]))), reverse=True
    )[: max(2, min(5, n))]
    return [[x["evidence"], x["reason"]] for x in chosen]


def cap_level(s, v):
    if NEG.search(s):
        return 0
    if not ACTION.search(s):
        return min(v, 1)
    if re.search("참여|지원|공동|보조|팀 전체|assisted", s):
        return min(v, 2)
    if re.search("아키텍처|architecture", s, re.I) and re.search(
        "주도|리딩|led", s, re.I
    ):
        return v
    if re.search("책임|주도|owned", s, re.I) and re.search(
        "장애|최적화|incident|root cause", s, re.I
    ):
        return min(v, 4)
    if re.search("독립|직접|단독|independently", s, re.I):
        return min(v, 3)
    return min(v, 2)


def evidence_status(req, s, verified):
    if not s or EXCLUDE.search(s):
        return "UNKNOWN"
    vocab = set(terms(s))

    def check(line):
        important = set(terms(line)) - set(
            "경력 실무 경험 직접 업무 이상의 활용 가능자 관련 기술 개발 이해 능력 사용 운영 설계 이상".split()
        )
        common = important & vocab
        if not common:
            return "UNKNOWN"
        if NEG.search(s):
            return "PARTIAL"
        if not verified or not ACTION.search(s):
            return "PARTIAL"
        if req["minimum_months"] and (months(periods(s)) or 0) < req["minimum_months"]:
            return "PARTIAL"
        if "abb" in line.lower() and (
            "abb" not in s.lower() or re.search("시뮬|RobotStudio|FANUC", s, re.I)
        ):
            return "PARTIAL"
        if "kubernetes" in line.lower() and (
            "kubernetes" not in s.lower() or not re.search("운영|operated", s, re.I)
        ):
            return "PARTIAL"
        if "학습" in line and re.search("API|RAG", s, re.I):
            return "PARTIAL"
        if re.search("팀 전체|지원만|수강|세미나|학습 중|참관", s):
            return "PARTIAL"
        return "CONFIRMED" if important <= vocab else "PARTIAL"

    return combine(
        [check(x) for x in req["alternatives"] or [req["text"]]], req["logic"]
    )


def evaluate(job, body, db, model_version):
    doc = json.loads(job["role"])
    role = doc["content"]
    pid, cid = job["pid"], job["cid"]
    lines = snippets(body, role["keywords"])
    risks = ["SHADOW", "human approval pending", "history coverage incomplete"]
    reqs = role["mandatory"] + role["preferred"]
    selections = [0] * len(reqs)
    levels = [0] * len(lines)
    kinds = [0] * len(lines)
    careers = [0] * 3
    if lines:
        numbered = dict(enumerate(lines, 1))
        cache = fingerprint(
            [model_version, lines, (ROOT / "prompts/candidate_parser.md").read_text()]
        )
        saved = db.execute("select body from facts where hash=?", (cache,)).fetchone()
        if saved:
            kinds = json.loads(saved[0])
        else:
            kinds = ask("candidate_parser", lines, array(len(lines), 5), SMALL)
            with db:
                db.execute(
                    "insert or ignore into facts values(?,?)",
                    (cache, json.dumps(kinds)),
                )
        if reqs:
            hints = examples(pid, lines)
            for start in range(0, len(reqs), 6):
                chunk = reqs[start : start + 6]
                query = [r["alternatives"] or r["text"] for r in chunk]
                selections[start : start + len(chunk)] = ask(
                    "mandatory_checker",
                    dict(
                        requirements=query,
                        lines=numbered,
                        examples=hints,
                        feedback=role["feedback"],
                    ),
                    array(len(chunk), len(lines)),
                )
        tech = [i for i, s in enumerate(lines) if ACTION.search(s)]
        if tech:
            for i, v in zip(
                tech,
                ask(
                    "technical_evaluator", [lines[i] for i in tech], array(len(tech), 5)
                ),
            ):
                levels[i] = cap_level(lines[i], v)
        if any(x in (2, 3, 5) for x in kinds):
            careers = ask(
                "career_evaluator",
                dict(
                    dimensions=["related education", "delivered outcome", "role scope"],
                    lines=numbered,
                ),
                array(3, len(lines)),
                SMALL,
            )
    challenged = [
        j
        for j, x in enumerate(selections)
        if x and evidence_status(reqs[j], lines[x - 1], True) == "CONFIRMED"
    ]
    accepted = set()
    if challenged:
        pairs = [[reqs[j]["text"], lines[selections[j] - 1]] for j in challenged]
        votes = ask("adversarial_reviewer", pairs, array(len(pairs), 1))
        accepted = {i for i, v in zip(challenged, votes) if v}
        if len(accepted) < len(challenged):
            risks.append("challenge conflict")
    used = set()
    states = []
    for j, (req, num) in enumerate(zip(reqs, selections)):
        s = lines[num - 1] if num else ""
        status = evidence_status(req, s, j in accepted)
        if status == "CONFIRMED":
            if s in used:
                status = "PARTIAL"
                risks.append("duplicate evidence")
            else:
                used.add(s)
        states.append(
            dict(
                id=req["id"],
                status=status,
                evidence=[str(num)] if status != "UNKNOWN" else [],
            )
        )
    must = states[: len(role["mandatory"])]
    pref = states[len(must) :]
    credits = {}
    for n, (field, pat, amount) in zip(
        careers,
        [
            (
                "related_degree",
                r"(컴퓨터|전산|소프트웨어|기계|전기|로봇|데이터).{0,12}(학사|학위)",
                16,
            ),
            ("delivery", r"양산 적용|제품 출시|고객사 도입|production deployment", 10),
            ("scope", r"기술 리딩|기술 의사결정", 6),
        ],
    ):
        if not n:
            continue
        s = lines[n - 1]
        if s in used or NEG.search(s) or not re.search(pat, s):
            continue
        if not any(x in s.lower() for k in role["keywords"] for x in k.split("|")):
            continue
        if field != "related_degree" and levels[n - 1] < 3:
            continue
        if field == "scope":
            continue  # no verified target level range in snapshot
        credits[field] = amount
        used.add(s)
    breakdown, confirmed, pending, ceiling = score(must, pref, credits)
    gaps = [v["id"] for v in states if v["status"] in ("PARTIAL", "UNKNOWN")]
    if not must:
        gaps.append("missing mandatory definition")
    pending_fields = [
        "related_degree",
        "research",
        "delivery",
        "continuity",
        "scope",
        "salary",
    ]
    gaps.extend(x for x in pending_fields if x not in credits)
    history = db.execute(
        "select event from history where cid=? and pid in (?,?)", (cid, pid, "*")
    ).fetchall()
    alternatives = [
        x[0]
        for x in db.execute(
            "select distinct pid from jobs where cid=? and pid<>? and status!='stale'",
            (cid, pid),
        )
    ]
    status = (
        "MANDATORY_GAP"
        if any(r["status"] == "NOT_MET" for r in must)
        else "PRIORITY"
        if confirmed >= 75
        else "PENDING"
        if gaps
        else "REVIEW"
    )
    facts = [
        dict(
            id=str(i),
            quote=s,
            offset=body.index(s),
            kind=[
                "unknown",
                "activity",
                "history",
                "education",
                "collaboration",
                "compensation",
            ][kinds[i - 1]],
        )
        for i, s in enumerate(lines, 1)
    ]
    relevant = [
        p
        for i, s in enumerate(lines)
        if levels[i] >= 2
        and re.search("프로젝트|project", s, re.I)
        and any(t in s.lower() for k in role["keywords"] for t in k.split("|"))
        for p in periods(s)
    ]
    total = [
        p
        for i, s in enumerate(lines)
        if kinds[i] == 2 and re.search("재직|근무|employed", s, re.I)
        for p in periods(s)
    ]
    res = dict(
        candidate_id=cid,
        position_id=pid,
        jd_version=doc["meta"]["version"],
        model_version=model_version,
        rubric_version="A50-shadow-2",
        mandatory_requirements=must,
        preferred_requirements=pref,
        verified_evidence=facts,
        unknown_information=gaps,
        relevant_experience_months=months(relevant),
        total_experience_months=months(total),
        technical_proficiency=[
            dict(evidence=str(i + 1), level=v) for i, v in enumerate(levels)
        ],
        score_breakdown=breakdown,
        confirmed_score=confirmed,
        pending_score=pending,
        maximum_possible_score=ceiling,
        talent_density=density(db, cid),
        risks=risks,
        verification_questions=[
            r["text"] + " — 개인 역할, 기간, 산출물 확인"
            for r in reqs
            if r["id"] in gaps
        ],
        alternative_positions=alternatives,
        review_status=status,
        duplicate_check="HISTORY_REVIEW" if history else "UNKNOWN",
        human_review_required=True,
    )
    validate(res, body)
    return res


def validate(res, body):
    VALIDATE.validate(res)
    if any(
        body[x["offset"] : x["offset"] + len(x["quote"])] != x["quote"]
        for x in res["verified_evidence"]
    ):
        raise ValueError("quote")
    if (
        abs(
            min(100, max(0, sum(res["score_breakdown"].values())))
            - res["confirmed_score"]
        )
        > 0.0001
    ):
        raise ValueError("score")
    if (
        abs(
            min(100, res["confirmed_score"] + res["pending_score"])
            - res["maximum_possible_score"]
        )
        > 0.0001
    ):
        raise ValueError("ceiling")
