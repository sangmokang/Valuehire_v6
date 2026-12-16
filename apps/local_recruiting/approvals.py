"""Optional human evidence assertions. Never take scores or instructions from a model."""

import json
from engine import score, validate
from local import STATE, fingerprint

FIELDS = {
    "related_degree": 16,
    "research": 4,
    "delivery": 10,
    "continuity": 10,
    "scope": 6,
    "salary": 4,
    "adjustment": 5,
}


def reconcile(res, approval, key, raw):
    if not approval:
        return
    if (
        approval.get("source_key") != key
        or approval.get("human_approved") is not True
        or not approval.get("reviewer")
        or not approval.get("date")
    ):
        raise ValueError("invalid approval")
    facts = {f["id"]: f["quote"] for f in res["verified_evidence"]}
    reqs = res["mandatory_requirements"] + res["preferred_requirements"]
    updates = approval.get("requirements", {})
    if not set(updates) <= set(r["id"] for r in reqs):
        raise ValueError("unknown requirement")
    used = set()
    for r in reqs:
        if r["id"] in updates:
            a = updates[r["id"]]
            if not a.get("reason"):
                raise ValueError("reason")
            r.update(status=a["status"], evidence=a["evidence"])
        if r["status"] in ("CONFIRMED", "NOT_MET"):
            if not r["evidence"]:
                raise ValueError("no quote")
            for i in r["evidence"]:
                if i not in facts or facts[i] in used:
                    raise ValueError("duplicate quote")
                used.add(facts[i])
    credits = {}
    for field, a in approval.get("credits", {}).items():
        if field not in FIELDS or not a.get("reason"):
            raise ValueError("unapproved dimension")
        q = facts[a["evidence"]]
        if q in used:
            raise ValueError("duplicate quote")
        used.add(q)
        credits[field] = a["points"]
    must, pref = res["mandatory_requirements"], res["preferred_requirements"]
    parts, c, p, m = score(must, pref, credits, credits.pop("adjustment", 0))
    gaps = [r["id"] for r in reqs if r["status"] in ("UNKNOWN", "PARTIAL")]
    gaps.extend(k for k in FIELDS if k not in credits and k != "adjustment")
    if not must:
        gaps.append("missing mandatory definition")
    if not pref:
        gaps.append("missing preferred definition")
    res.update(
        score_breakdown=parts,
        confirmed_score=c,
        pending_score=p,
        maximum_possible_score=m,
        review_status="MANDATORY_GAP"
        if any(r["status"] == "NOT_MET" for r in must)
        else "PRIORITY"
        if c >= 75
        else "PENDING"
        if gaps
        else "REVIEW",
        unknown_information=gaps,
        verification_questions=["확인 필요 — " + x for x in gaps],
    )
    validate(res, raw)


def apply(db, src):
    db.execute(
        "create table if not exists consultant_queue(key text primary key,body text,priority integer,approval_hash text)"
    )
    rows = db.execute(
        """select j.key,j.src,c.body from checked c join jobs j using(key) where status='done'"""
    ).fetchall()
    with db:
        db.execute(
            "delete from consultant_queue where key not in (select key from jobs where status='done')"
        )
        for key, source, raw in rows:
            a = STATE / "approvals" / (key + ".json")
            res = json.loads(raw)
            approval = json.loads(a.read_text()) if a.exists() else None
            if approval:
                reconcile(
                    res,
                    approval,
                    key,
                    src.execute(
                        "select body from captures where id=?", (source,)
                    ).fetchone()[0],
                )
            db.execute(
                "insert or replace into consultant_queue values(?,?,?,?)",
                (
                    key,
                    json.dumps(res),
                    int(res["confirmed_score"] >= 75),
                    fingerprint(approval),
                ),
            )
