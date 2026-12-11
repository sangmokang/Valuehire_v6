from hashlib import sha256
from uuid import uuid4

import httpx
import pytest

from review.api import create_app
from review.auth import Sessions

_ORIGIN = "http://127.0.0.1:8751"
_FIRST_KEY = "a" * 48
_SECOND_KEY = "b" * 48


class AssignedStore:
    def __init__(self, owner):
        self.owner = owner
        self.id = uuid4()
        self.revoked = False
        self.decisions = []
        self.row = {
            "id": str(self.id),
            "candidate_id": str(uuid4()),
            "job_version_id": str(uuid4()),
            "release_id": str(uuid4()),
            "profile_version_id": str(uuid4()),
            "status": "HOLD",
            "score_min": 10,
            "score_max": 20,
            "condition_min": 0,
            "condition_max": 10,
            "as_of_date": "2026-01-01",
            "segments": [
                {
                    "local_id": "e1",
                    "canonical_text": "<script>untrusted</script>",
                    "page": 1,
                    "block": 0,
                    "section_id": "s1",
                },
            ],
        }

    def results(self, actor, _offset, _discovery):
        return [self.row] if actor == self.owner and not self.revoked else []

    def result(self, actor, result):
        return self.row if self.results(actor, 0, False) and result == self.id else None

    def record(self, actor, result, decision):
        if self.result(actor, result) is None:
            return None
        self.decisions.append((actor, decision))
        return uuid4()


def _client(app, address="127.0.0.1"):
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, client=(address, 8000)), base_url=_ORIGIN
    )


async def _login(client, credential):
    response = await client.post(
        "/login",
        headers={"Origin": _ORIGIN},
        data={"credential": credential},
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert "HttpOnly" in response.headers["Set-Cookie"]
    assert "SameSite=strict" in response.headers["Set-Cookie"]


@pytest.mark.asyncio
async def test_actor_assignment_expiry_and_stale_cached_result():
    now = [100.0]
    owner, other = uuid4(), uuid4()
    sessions = Sessions(
        {
            owner: sha256(_FIRST_KEY.encode()).hexdigest(),
            other: sha256(_SECOND_KEY.encode()).hexdigest(),
        },
        clock=lambda: now[0],
    )
    store = AssignedStore(owner)
    app = create_app(store, sessions, origin=_ORIGIN)
    result_url = f"/api/results/{store.id}"
    async with _client(app) as authorized, _client(app) as unauthorized:
        assert (await unauthorized.get(result_url)).status_code == 401
        await _login(authorized, _FIRST_KEY)
        await _login(unauthorized, _SECOND_KEY)
        assert (await authorized.get(result_url)).status_code == 200
        assert (await unauthorized.get("/api/results")).json() == []
        denied = await unauthorized.get(result_url)
        missing = await unauthorized.get(f"/api/results/{uuid4()}")
        assert denied.status_code == 404 and missing.json() == denied.json()

        rendered = await authorized.get(f"/results/{store.id}")
        assert "<script>" not in rendered.text and "&lt;script&gt;" in rendered.text
        assert rendered.headers["Cache-Control"] == "no-store"

        store.revoked = True
        assert (await authorized.get(result_url)).status_code == 404
        store.revoked = False
        now[0] += 1800
        assert (await authorized.get(result_url)).status_code == 401


@pytest.mark.asyncio
async def test_feedback_requires_same_origin_csrf_and_override_reason():
    actor = uuid4()
    sessions = Sessions({actor: sha256(_FIRST_KEY.encode()).hexdigest()})
    store = AssignedStore(actor)
    app = create_app(store, sessions, origin=_ORIGIN)
    url = f"/results/{store.id}/feedback"
    async with _client(app) as client:
        await _login(client, _FIRST_KEY)
        csrf = sessions.get(client.cookies["vc_review"]).csrf
        feedback = {
            "csrf": csrf,
            "verdict": "FOLLOW_UP",
            "reason_code": "RUBRIC_CORRECTION",
            "adjustment": "3",
            "rationale": "합성 근거 재검토",
        }
        wrong_origin = await client.post(
            url, data=feedback, headers={"Origin": "https://example.test"}
        )
        wrong_csrf = await client.post(
            url, data={**feedback, "csrf": "wrong"}, headers={"Origin": _ORIGIN}
        )
        missing_rationale = await client.post(
            url, data={**feedback, "rationale": ""}, headers={"Origin": _ORIGIN}
        )
        accepted = await client.post(url, data=feedback, headers={"Origin": _ORIGIN})
        assert wrong_origin.status_code == wrong_csrf.status_code == 403
        assert missing_rationale.status_code == 422
        assert accepted.status_code == 303
        assert len(store.decisions) == 1 and store.decisions[0][1].adjustment == 3
        assert (await client.get("/", headers={"Host": "other.test"})).status_code == 403
    async with _client(app, "192.0.2.1") as external:
        assert (await external.get("/")).status_code == 403
