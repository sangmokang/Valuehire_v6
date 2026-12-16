import fcntl, json, time, sys
from local import STATE, lock_down, models
from queue_jobs import connect
from indexer import source
from engine import evaluate
from review import run as recheck


def recover(db):
    with db:
        db.execute(
            "update jobs set status='queued' where status='running' and key not in (select key from results)"
        )
        db.execute(
            "update jobs set status='done' where status='running' and key in (select key from results)"
        )


def step(db, src, version):
    job = db.execute(
        "select * from jobs where status='queued' order by tries,rowid limit 1"
    ).fetchone()
    if not job:
        return False
    key = job["key"]
    with db:
        won = db.execute(
            "update jobs set status='running' where key=? and status='queued'", (key,)
        ).rowcount
        if not won:
            return True
    start = time.monotonic()
    try:
        text = src.execute(
            "select body from captures where id=?", (job["src"],)
        ).fetchone()[0]
        res = evaluate(job, text, db, version)
        with db:
            db.execute("begin immediate")
            if (
                db.execute("select status from jobs where key=?", (key,)).fetchone()[0]
                != "running"
            ):
                return True
            db.execute(
                "insert into results values(?,?,?,?)",
                (
                    key,
                    json.dumps(res, ensure_ascii=False),
                    int(res["confirmed_score"] >= 75),
                    time.monotonic() - start,
                ),
            )
            db.execute("update jobs set status='done',error=null where key=?", (key,))
            if res["unknown_information"]:
                db.execute(
                    "insert or ignore into review values(?,?)",
                    (
                        key,
                        "pending fields="
                        + str(len(res["unknown_information"]))
                        + "; check source and human review",
                    ),
                )
    except Exception as e:
        with db:
            db.execute(
                "update jobs set status=case when tries<1 then 'queued' else 'failed' end,tries=tries+1,error=? where key=? and status='running'",
                (type(e).__name__, key),
            )
            db.execute(
                "insert or replace into review values(?,?)", (key, type(e).__name__)
            )
        time.sleep(0.3)
    return True


def main():
    lock_down()
    lock = (STATE / "worker.lock").open("w")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    db = connect()
    src = source()
    recover(db)
    version = json.dumps(models(), sort_keys=True)
    changed = True
    while True:
        if step(db, src, version):
            changed = True
        else:
            if not changed:
                time.sleep(15)
                continue
            recheck(db)
            changed = False
            lines = ["# Teacher review", ""]
            for k, reason in db.execute(
                'select review.key,reason from review join jobs using(key) where status!="stale"'
            ):
                lines.append("- " + k[:16] + " " + reason)
            (STATE / "TEACHER_REVIEW_QUEUE.md").write_text("\n".join(lines))
            if "--once" in sys.argv:
                return
            time.sleep(15)


if __name__ == "__main__":
    main()
