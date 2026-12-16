"""Join only verified archive identifiers. Never resolve people by name."""

import sys
from pathlib import Path
from local import STATE
from queue_jobs import connect


def load(path):
    db = connect()
    db.execute(
        "attach database ? as original",
        ((STATE / "inputs/snapshot.sqlite").as_uri() + "?mode=ro",),
    )
    db.execute(
        "attach database ? as contacts", (Path(path).resolve().as_uri() + "?mode=ro",)
    )
    with db:
        db.execute("""insert or ignore into history
            select distinct c.identity_hash,'*',h.state from original.captures c
            join contacts.archive_contact_evidence h on h.archive_id=c.id
            where h.state is not null""")
        db.execute("""update results set body=json_set(body,'$.duplicate_check','HISTORY_REVIEW')
            where key in (select j.key from jobs j join history h on j.cid=h.cid and h.pid in ('*',j.pid))""")
        for target in ("checked", "consultant_queue"):
            if db.execute(
                "select count(*) from sqlite_master where name=? and type='table'",
                (target,),
            ).fetchone()[0]:
                db.execute(f"""update {target} set body=json_set(body,'$.duplicate_check','HISTORY_REVIEW')
                    where key in (select j.key from jobs j join history h on j.cid=h.cid and h.pid in ('*',j.pid))""")
    print(
        "indexed", db.execute("select count(distinct cid) from history").fetchone()[0]
    )
    print(
        "overlap",
        db.execute(
            "select count(distinct cid) from history join jobs using(cid) where status!='stale'"
        ).fetchone()[0],
    )


if __name__ == "__main__":
    load(sys.argv[1])
