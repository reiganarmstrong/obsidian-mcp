import importlib
import os
import secrets

import pytest
from starlette.testclient import TestClient


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setenv("VAULT_ROOT", str(tmp_path))
    monkeypatch.setenv("MCP_TOKEN", secrets.token_urlsafe(32))
    monkeypatch.setenv("EXCLUDE", "restricted")
    return importlib.reload(importlib.import_module("server"))


def test_transport(api, tmp_path):
    with TestClient(api.app) as client:
        assert client.get("/healthz").status_code == 200
        assert client.post("/mcp").status_code == 401
        client.headers.update(
            {
                "X-Vault-Token": api.token,
                "Accept": "application/json, text/event-stream",
            }
        )

        def call(method, **params):
            return client.post(
                "/mcp",
                json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
            ).json()["result"]

        assert len(call("tools/list")["tools"]) >= 12
        note = call(
            "tools/call",
            name="create_note",
            arguments={"title": "Test", "content": "hi", "path": "test.md"},
        )
        assert not note["isError"]
        assert (tmp_path / "test.md").read_text() == "hi"
        del client.headers["X-Vault-Token"]
        client.headers["Authorization"] = "Bearer " + api.token
        assert "test.md" in str(call("tools/call", name="list_folder", arguments={}))
        assert (
            client.post("/mcp", headers={"Origin": "https://example.org"}).status_code
            == 401
        )


@pytest.mark.parametrize(
    "path",
    [
        "../escape.md",
        "/.md",
        "x//y.md",
        ".obsidian/plugins/x.md",
        "RESTRICTED/a.md",
        "a\\b.md",
        "a/./b.md",
    ],
)
def test_boundary(api, path):
    with pytest.raises(ValueError):
        api.create_note("x", "x", path)


def test_links(api, tmp_path):
    (tmp_path / "outside").symlink_to(tmp_path.parent)
    (tmp_path / "target.md").write_text("safe")
    os.link(tmp_path / "target.md", tmp_path / "link.md")
    for path in ("outside/test.md", "link.md"):
        with pytest.raises(ValueError):
            api.create_note("x", "unsafe", path)
    assert api.list_folder() == []


def test_concurrent(api, tmp_path):
    a = api.create_note("Test", "one two", "a.md")
    assert api.create_note("Test", "one two", "a.md") == a
    with pytest.raises(ValueError):
        api.create_note("Test", "other", "a.md")
    b = api.edit_note("a.md", a["revision"], "two", "three")
    (tmp_path / "a.md").write_text("phone")
    with pytest.raises(ValueError, match="Revision"):
        api.replace_note("a.md", "lost", b["revision"])
    assert api.read_note("a.md")["content"] == "phone"


def test_batch(api):
    a = api.create_note("A", "---\ntags: [docs]\n---\n[[B]]", "a.md")
    assert api.search(tag="docs", links_to="B")[0]["path"] == "a.md"
    e = api.Edit(path="a.md", expected_revision=a["revision"], before="B", after="C")
    assert api.batch_edit([e]) == {"preview": ["a.md"]}
    assert api.batch_edit([e], True)["completed"]
    assert api.search(links_to="C")


def test_attachment(api):
    a = api.upload_attachment("x.png", "YQ==")
    api.move_file(a["path"], "new/x.png", a["revision"])
    assert api.read_attachment("new/x.png")["base64"] == "YQ=="
    with pytest.raises(ValueError):
        api.delete("new/x.png", "other", a["revision"])
    api.delete("new/x.png", "new/x.png", a["revision"])
    api.delete("new", "new")
