"""Manual acquisition only. No links or instructions from the payload are followed."""

from pathlib import Path
import hashlib, re, sqlite3, time, os
import sys, json, urllib.request

sys.path.insert(0, str(Path(os.environ["VC_LEGACY_ROOT"]).resolve()))
from apps.aisearch_qwen.sources.env import load_env_file

env = load_env_file(os.environ["VC_SOURCE_CONFIG"])


def fetch(page):
    list_id = env["CLICKUP_POSITIONS_LIST_ID"]
    assert list_id.isdigit()
    u = (
        f"https://api.clickup.com/api/v2/list/{list_id}/task?include_closed=false&subtasks=true&page="
        + str(page)
    )
    return json.load(
        urllib.request.urlopen(
            urllib.request.Request(
                u, headers={"Authorization": env["CLICKUP_API_TOKEN"]}
            ),
            timeout=20,
        )
    )


from apps.aisearch_qwen.sources.supabase_rest import SupabaseRest

root = Path.home() / ".vh-data/recruiting-v2/inputs"
root.mkdir(parents=True, exist_ok=True, mode=0o700)


def positions():
    out = []
    for page in range(30):
        data = fetch(page)
        for x in data["tasks"]:
            out.append(
                dict(
                    id=x["id"],
                    title=x["name"],
                    status=x["status"]["status"],
                    kind=x["status"]["type"],
                    date=x["date_updated"],
                    jd=x.get("text_content") or x.get("description") or "",
                )
            )
        if data.get("last_page") or not data["tasks"]:
            break
    else:
        raise RuntimeError("pagination incomplete")
    (root / "positions.json").write_text(json.dumps(out, ensure_ascii=False))
    print("positions", len(out))


def profiles():
    url = env["NEXT_PUBLIC_SUPABASE_URL"].rstrip("/")
    if not re.fullmatch(r"https://[a-z0-9]+[.]supabase[.]co", url):
        raise ValueError("project URL")
    # The existing GET-only source adapter is isolated from the worker process.
    client = SupabaseRest(url, env["VC_READ_ONLY_KEY"])
    db = sqlite3.connect(root / "snapshot.sqlite")
    db.execute(
        "create table if not exists captures(id text primary key, identity_hash text, ts text, body text)"
    )
    db.execute("create table if not exists cursor(last_id text)")
    sources = "in.(jobkorea,jobkorea_corp,saramin,saramin_hiring,linkedin,linkedin_recruiter,linkedin_rps,linkedin.com,humansearch_capture:jobkorea:profile,humansearch_capture:linkedin_rps:profile,humansearch_capture:linkedin:profile)"
    last = db.execute("select last_id from cursor").fetchone()
    while True:
        filters = {"site": sources, "text_content": "not.is.null"}
        if last:
            filters["id"] = "gt." + last[0]
        for n in range(4):
            try:
                rows = client.select(
                    "profile_archives",
                    "id,url,captured_at,text_content",
                    filters,
                    limit=350,
                    order="id.asc",
                )
                break
            except Exception as e:
                print(type(e).__name__, getattr(e, "code", None), flush=True)
                if n == 3:
                    return
                time.sleep(2**n)
        if not rows:
            break

        def clean(row):
            url = (row["url"] or "").split("#")[0].strip().rstrip("/")
            raw = row["text_content"] or ""
            body = re.sub(
                r"https?://\S+|[\w.+-]+@[\w.-]+|0\d{1,2}[ -]?\d{3,4}[ -]?\d{4}|\d{6}-\d{7}",
                " ",
                raw,
            )
            return (
                str(row["id"]),
                hashlib.sha256((url or str(row["id"])).encode()).hexdigest(),
                row["captured_at"],
                body[:35000],
            )

        with db:
            db.executemany(
                "insert or replace into captures values(?,?,?,?)",
                (clean(r) for r in rows if r["text_content"].strip()),
            )
            last = (str(rows[-1]["id"]),)
            db.execute("delete from cursor")
            db.execute("insert into cursor values(?)", last)
        print(db.execute("select count(*) from captures").fetchone()[0], flush=True)


if __name__ == "__main__":
    os.umask(0o077)
    {"positions": positions, "profiles": profiles}[sys.argv[1]]()
