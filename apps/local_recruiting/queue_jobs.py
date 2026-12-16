import sqlite3, json
from local import STATE, ROOT, models, lock_down, fingerprint
from indexer import shortlist
import datetime


def connect():
    db = sqlite3.connect(STATE / "queue.sqlite", timeout=30, uri=True)
    db.row_factory = sqlite3.Row
    db.executescript("""
    create table if not exists jobs(key text primary key,cid text,src text,pid text,role text,status text,tries integer default 0,error text);
    create table if not exists results(key text primary key,body text,priority integer,seconds real);
    create table if not exists facts(hash text primary key,body text);
    create table if not exists review(key text primary key,reason text);
    create table if not exists history(cid text,pid text,event text,primary key(cid,pid,event));
    create table if not exists densities(cid text primary key,score real,source text,version text,calculated_at text);
    """)
    return db


def material():
    return fingerprint(
        [
            p.read_text()
            for pattern in (
                "prompts/*.md",
                "knowledge/*.json",
                "schemas/*.json",
                "engine.py",
                "local.py",
            )
            for p in sorted(ROOT.glob(pattern))
        ]
    )


def plan():
    db = connect()
    version = [material(), models()]
    roles = []
    registry = (
        STATE / "knowledge/source_registry" / (fingerprint("registry")[:24] + ".json")
    )
    current = (
        {
            d["position_id"]: d["version"]
            for d in json.loads(registry.read_text())["content"]
        }
        if registry.exists()
        else None
    )
    for file in sorted((STATE / "knowledge/position_playbooks").glob("*.json")):
        role = json.loads(file.read_text())
        r = role["content"]
        if (
            current is not None
            and current.get(r["position_id"]) != role["meta"]["version"]
        ):
            continue
        if (
            "source" in r
            and role["meta"]["version"] != fingerprint([r["source"], r])[:16]
        ):
            raise ValueError("unexpected role version")
        until = role["meta"]["valid_until"]
        if until and until < datetime.date.today().isoformat():
            continue
        if r["state"] == "가능" and r["keywords"]:
            roles.append(role)
    if not roles:
        if current is None:
            raise ValueError("missing knowledge registry")
        with db:
            db.execute("update jobs set status='stale'")
        db.close()
        return
    audit = {}
    jobs = []
    search = sqlite3.connect((STATE / "search.sqlite").as_uri() + "?mode=ro", uri=True)
    for r, hits, n, tail in shortlist([x["content"] for x in roles]):
        pid = r["position_id"]
        role = next(a for a in roles if a["content"] == r)
        audit[pid] = dict(sql_hits=n, sample=tail)
        for cid, src in hits:
            h = search.execute(
                "select hash from profiles where k=?", (cid,)
            ).fetchone()[0]
            key = fingerprint([version, cid, h, role["meta"]["version"], pid])
            jobs.append((key, cid, src, pid, json.dumps(role, ensure_ascii=False)))
    if not jobs:
        raise ValueError("empty retrieval")
    with db:
        db.execute("create temp table current(key text primary key)")
        db.executemany("insert into current values(?)", [(j[0],) for j in jobs])
        db.execute(
            "update jobs set status='stale' where key not in (select key from current)"
        )
        before = db.total_changes
        db.executemany(
            "insert or ignore into jobs(key,cid,src,pid,role,status) values(?,?,?,?,?,'queued')",
            jobs,
        )
        inserted = db.total_changes - before
        db.execute(
            "update jobs set status=case when key in (select key from results) then 'done' else 'queued' end where status='stale' and key in (select key from current)"
        )
        if db.execute(
            "select count(*) from sqlite_master where type='table' and name='consultant_queue'"
        ).fetchone()[0]:
            db.execute(
                "delete from consultant_queue where key not in (select key from current)"
            )
    (STATE / "recall_sample.json").write_text(json.dumps(audit))
    search.close()
    db.close()
    print(len(roles), len(jobs), inserted)


if __name__ == "__main__":
    lock_down()
    plan()
