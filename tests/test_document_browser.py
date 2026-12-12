"""Browser metadata, minimal picker and effective-access confirmations."""

import pytest

from app.db.models import Document, User
from tests.test_document_management import admin as admin
from tests.test_document_management import doc as doc
from tests.test_document_management import member
from tests.test_retrieval import authorized as authorized
from tests.test_retrieval import upload


def test_encoded_browser_upload_validates_the_decoded_name(authorized):
    def send(name):
        return authorized.post(
            "/documents/upload",
            headers={
                "X-Filename": name,
                "X-Filename-Encoding": "utf-8",
                "Content-Type": "text/plain",
            },
            content=b"handbook",
        )

    assert send("Caf%C3%A9.txt").json()["name"] == "Café.txt"
    for name in ["..%2Fbad.txt", "bad%0A.txt", "%FF.txt", "a" * 256 + ".txt"]:
        assert send(name).status_code == 422


def browse(client, **options):
    result = client.post("/documents/browse", json=options)
    assert result.status_code == 200
    assert result.headers["cache-control"] == "no-store"
    return result.json()


def test_visible_rows_and_totals(authorized, credentials, doc, sessions, admin):
    client = authorized
    second = upload(client)
    client.patch(f"/documents/{second}", json={"name": "A_100% Review"})
    queued = client.post(
        "/documents/upload",
        content=b"pending",
        headers={"X-Filename": "Queue.txt", "Content-Type": "text/plain"},
    ).json()["document_id"]
    assert browse(client, status="queued")["items"][0]["document_id"] == queued
    assert browse(client, search="_100%")["total"] == 1
    assert browse(client, search="%")["total"] == 1
    assert browse(client, search="READER@")["total"] == 3
    for field, direction, expected in [("name", "asc", second), ("name", "desc", doc)]:
        options = dict(sort=field, direction=direction, status="ready", limit=1)
        first = browse(client, **options)
        assert first["total"] == 2
        assert first["items"][0]["document_id"] == expected
        assert (
            browse(client, offset=1, **options)["items"][0]["document_id"] != expected
        )
    assert browse(client, offset=100)["items"] == []
    for data in [
        {"limit": 101},
        {"offset": -1},
        {"sort": "storage_key"},
        {"tenant_id": "other"},
        {"status": "deleted"},
    ]:
        assert client.post("/documents/browse", json=data).status_code == 422
    _, _, reader = member(sessions, credentials["tenant_id"], "reader")
    client.patch(
        f"/documents/{second}/classification",
        json={"classification": "internal", "confirm": True},
    )
    client.headers["Authorization"] = reader
    result = browse(client)
    assert result["total"] == 1
    (row,) = result["items"]
    assert row["can_read"] and not row["can_manage"]
    assert row["owner"] == credentials["email"]
    assert browse(client, classification="confidential")["total"] == 0
    client.headers["Authorization"] = admin[2]
    result = browse(client, classification="confidential", status="ready")
    (row,) = result["items"]
    assert row["can_manage"] and not row["can_read"] and row["document_id"] == doc
    assert "PRIVATE-42" not in str(result) and "storage_key" not in str(result)
    client.delete(f"/documents/{doc}")
    assert browse(client)["total"] == 2


@pytest.mark.parametrize("action", ["recipients", "impact", "browse"])
def test_browser_scope(authorized, sessions, doc, credentials, action):
    client = authorized
    path = "/documents/browse" if action == "browse" else f"/documents/{doc}/{action}"
    data = {
        "recipients": {"kind": "users"},
        "impact": {"kind": "delete", "value": ""},
        "browse": {},
    }[action]

    def call():
        return client.post(path, json=data, headers={"X-Role": "admin"})

    client.headers.pop("Authorization")
    assert call().status_code == 401
    _, _, client.headers["Authorization"] = member(sessions, None, "admin")
    if action == "browse":
        assert call().json()["total"] == 0
    else:
        assert call().status_code == 404
    uid, _, client.headers["Authorization"] = member(
        sessions, credentials["tenant_id"], "staff"
    )
    if action == "browse":
        assert call().json()["total"] == 0
    else:
        assert call().status_code == 403
    with sessions.begin() as db:
        db.get(User, uid).is_active = False
    assert call().status_code == 401


def test_grant_impact_counts_people_once_and_checks_for_changes(
    authorized, sessions, doc, credentials, admin
):
    client = authorized
    path = f"/documents/{doc}"
    tid = credentials["tenant_id"]
    other, _, _ = member(sessions, None, "foreign")
    uid, rid, _ = member(sessions, tid, "readers")
    pick = client.post(path + "/recipients", json={"kind": "users"}).json()
    assert all(
        set(option) == {"id", "label"} and option["id"] != other for option in pick
    )
    assert client.post(
        path + "/recipients", json={"kind": "roles", "search": "READ"}
    ).json() == [{"id": rid, "label": "readers"}]
    assert (
        client.post(
            path + "/impact", json={"kind": "users", "value": other}
        ).status_code
        == 404
    )

    def impact(kind, value="", revoke=False):
        result = client.post(
            path + "/impact", json=dict(kind=kind, value=value, revoke=revoke)
        )
        assert result.status_code == 200
        return result.json()

    assert impact("users", uid)["gained"] == 1
    assert (
        client.put(path + "/grants/users/" + uid, json={"confirm": True}).status_code
        == 200
    )
    first = impact("roles", rid)
    assert first["gained"] == 0
    member(sessions, tid, "readers")
    grant = path + "/grants/roles/" + rid
    assert (
        client.put(
            grant,
            json={"confirm": True},
            headers={"X-Access-Version": first["version"]},
        ).status_code
        == 409
    )
    current = impact("roles", rid)
    assert current["gained"] == 1
    assert (
        client.put(
            grant,
            json={"confirm": True},
            headers={"X-Access-Version": current["version"]},
        ).status_code
        == 200
    )
    assert impact("delete")["lost"] == 3
    assert impact("roles", rid, True)["lost"] == 1
    assert impact("users", uid, True)["lost"] == 0
    client.headers["Authorization"] = admin[2]
    assert impact("classification", "public")["requirement"] == "reason"
    _, _, second = member(sessions, tid, "admin")
    assert impact("users", admin[0])["requirement"] == "approval"
    approval = client.put(
        path + "/grants/users/" + admin[0],
        json={"confirm": True, "request_approval": True},
    ).json()["approval_id"]
    assert not client.get(path + "/grants").json()["pending_approvals"][0][
        "can_approve"
    ]
    client.headers["Authorization"] = second
    assert client.get(path + "/grants").json()["pending_approvals"][0]["can_approve"]
    assert impact("approval", approval)["gained"] == 1
    with sessions.begin() as db:
        db.get(Document, doc).status = "failed"
    assert impact("delete")["lost"] == 0
