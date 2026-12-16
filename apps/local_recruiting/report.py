"""Re-read originals, verify stored evidence and report aggregate counts only."""

import json, statistics
from collections import Counter
from local import STATE, lock_down
from indexer import source
from queue_jobs import connect
from engine import validate


def audit(db):
    src = source()
    times = []
    totals = Counter()
    statuses = Counter()
    for (
        key,
        src_id,
        seconds,
        body,
        role,
        checked,
    ) in db.execute("""select j.key,j.src,r.seconds,r.body,j.role,c.body from jobs j
                join results r using(key) left join checked c using(key) where j.status='done'"""):
        raw = src.execute("select body from captures where id=?", (src_id,)).fetchone()[
            0
        ]
        b = json.loads(body)
        validate(b, raw)
        if checked:
            totals["reviewed"] += 1
            b = json.loads(checked)
            validate(b, raw)
        doc = json.loads(role)
        if len(b["mandatory_requirements"]) != len(doc["content"]["mandatory"]):
            raise ValueError("missing requirement")
        totals["evidence"] += len(b["verified_evidence"])
        totals["no_evidence"] += not b["verified_evidence"]
        totals["priority"] += b["confirmed_score"] >= 75
        totals["nonzero"] += b["confirmed_score"] > 0
        totals["pending"] += b["pending_score"]
        totals["history"] += b["duplicate_check"] != "UNKNOWN"
        totals["density"] += b["talent_density"]["score"] is not None
        statuses.update(x["status"] for x in b["mandatory_requirements"])
        times.append(seconds)
    logs = [
        json.loads(s)
        for s in (STATE / "calls.jsonl").read_text().splitlines()
        if s.strip()
    ]
    return dict(
        count=len(times),
        totals=dict(totals),
        mandatory=dict(statuses),
        states=dict(db.execute("select status,count(*) from jobs group by status")),
        mean_seconds=statistics.mean(times) if times else None,
        hourly=3600 / statistics.mean(times) if times else None,
        calls=dict(Counter(r["stage"] for r in logs)),
        external=sum(r["endpoint"] != "127.0.0.1:11434" for r in logs),
    )


if __name__ == "__main__":
    lock_down()
    print(json.dumps(audit(connect())))
