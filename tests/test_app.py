import json
from urllib.parse import urlparse

from fastapi.testclient import TestClient

from app import games as game_catalog
from app import llm
from app import storage
from app.config import Settings
from app.main import app

client = TestClient(app)


def test_real_providers_receive_direct_response_policy(monkeypatch):
    monkeypatch.setattr(llm, "GeminiProvider", lambda *args: args)
    monkeypatch.setattr(llm, "OpenAIProvider", lambda *args: args)
    monkeypatch.setattr(llm, "AnthropicProvider", lambda *args: args)
    monkeypatch.setattr(llm, "OllamaProvider", lambda *args: args)

    for provider_name in ("gemini", "openai", "anthropic", "ollama"):
        provider_args = llm.create_provider(
            Settings(
                provider=provider_name,
                system_prompt="Behave like you're living in the 80s.",
                max_history_messages=40,
                gemini_api_key="test-key",
                openai_api_key="test-key",
                anthropic_api_key="test-key",
            )
        )
        system_prompt = provider_args[-1]
        assert "Behave like you're living in the 80s." in system_prompt
        assert "do not roleplay a BASIC interpreter" in system_prompt
        assert "a casual question like 'ready?' is not such a request" in system_prompt


def test_index():
    response = client.get("/")
    assert response.status_code == 200
    assert "COMMODORE 64 BASIC V2" not in response.text
    assert "c64-viewport" in response.text
    assert "settings-dialog" in response.text
    assert "chat-form" not in response.text
    assert "api-link" in response.text
    assert "sidebar" in response.text
    assert "token-label" in response.text
    assert 'id="emulator-player"' in response.text
    assert "/static/emulatorjs/loader.js" in response.text
    assert "/static/js/basic.js" in response.text


def test_status():
    response = client.get("/api/status")
    assert response.status_code == 200
    data = response.json()
    assert "provider" in data
    assert "model" in data
    assert "available" in data


def test_settings():
    response = client.get("/api/settings")
    assert response.status_code == 200
    data = response.json()
    assert data["provider"] in data["providers"]
    assert "gemini" in data
    assert "openai" in data
    assert "anthropic" in data
    assert "ollama" in data


def test_sessions_crud():
    created = client.post("/api/sessions", json={"title": "Test chat"}).json()
    session_id = created["id"]
    assert created["title"] == "Test chat"
    assert any(item["id"] == session_id for item in client.get("/api/sessions").json())

    updated = client.put(
        f"/api/sessions/{session_id}",
        json={
            "title": "Renamed chat",
            "messages": [{"role": "user", "content": "hello"}],
            "tokens": 123,
        },
    ).json()
    assert updated["tokens"] == 123

    loaded = client.get(f"/api/sessions/{session_id}").json()
    assert loaded["title"] == "Renamed chat"
    assert loaded["messages"][0]["content"] == "hello"

    assert client.delete(f"/api/sessions/{session_id}").status_code == 200
    assert client.get(f"/api/sessions/{session_id}").status_code == 404


def test_chat_stream():
    response = client.post(
        "/api/chat",
        json={
            "messages": [{"role": "user", "content": "hello"}],
            "session_id": "test-session",
        },
    )
    assert response.status_code == 200
    assert "EVENT DELTA" in response.text
    usage_line = next(line for line in response.text.splitlines() if line.startswith("EVENT USAGE "))
    usage = json.loads(usage_line.removeprefix("EVENT USAGE "))
    assert usage["total"] > 0
    assert "EVENT DONE" in response.text


def test_games_catalog():
    games = client.get("/api/games").json()["games"]
    assert any(item["slug"] == "batman-1986-isometric" for item in games)
    assert next(item for item in games if item["slug"] == "pac-man")["file"] == "Pac-Man (1983)(Atari).zip"
    assert next(item for item in games if item["slug"] == "rick-dangerous-ii")["file"] == "rickdangerous2_magicdesk.crt"
    assert game_catalog.build_file_url("c64online", "Pac-Man (1983)(Atari).zip").endswith(
        "Pac-Man%20%281983%29%28Atari%29.zip"
    )

    resolved = client.get("/api/games/resolve", params={"q": "batman"})
    assert resolved.status_code == 200
    assert resolved.json()["game"]["file"] == "batman-1986-isometric.prg"

    assert client.get("/api/games/resolve", params={"q": "definitely-not-a-game"}).status_code == 404

    assert client.get("/api/games/resolve", params={"q": "rick dangerous ii"}).json()["game"]["file"] == "rickdangerous2_magicdesk.crt"


def test_inspect_c64online_page_uses_embedded_filename(monkeypatch):
    requests = []

    class FakeResponse:
        status = 200

        def __init__(self, content=b""):
            self.content = content

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def read(self, _size=-1):
            return self.content

    page = b'''<html><head><title>Pac-Man - C64Online</title></head>
        <button id="startgame" title="Start Pac-Man"
        onclick="LoadGame('Pac-Man (1983)(Atari).zip');"></button></html>'''

    def fake_urlopen(request, timeout=20):
        requests.append((request.full_url, request.get_method(), timeout))
        return FakeResponse(page if request.get_method() == "GET" else b"")

    monkeypatch.setattr(game_catalog, "_open_c64online", fake_urlopen)
    item = game_catalog.inspect_c64online_page("https://c64online.com/c64-games/pac-man/")

    assert item["title"] == "Pac-Man"
    assert item["file"] == "Pac-Man (1983)(Atari).zip"
    assert item["page"] == "https://c64online.com/c64-games/pac-man/"
    assert requests[0][1] == "GET"
    assert urlparse(requests[1][0]).path.endswith("Pac-Man%20%281983%29%28Atari%29.zip")
    assert requests[1][1] == "HEAD"


def test_add_game_page_persists_metadata(monkeypatch, tmp_path):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "catalog.db")
    item = {
        "slug": "test-catalog-game",
        "title": "Test Catalog Game",
        "file": "test-catalog-game.crt",
        "source": "c64online",
        "source_name": "c64online.com",
        "page": "https://c64online.com/c64-games/test-catalog-game/",
    }
    monkeypatch.setattr(game_catalog, "inspect_c64online_page", lambda _url: item)

    added = game_catalog.add_game_from_c64online_page(item["page"])

    assert added == item
    assert game_catalog.resolve_game("Test Catalog Game") == item
    assert any(game["slug"] == item["slug"] for game in game_catalog.list_games())


def test_add_game_api(monkeypatch):
    item = {
        "slug": "new-c64-game",
        "title": "New C64 Game",
        "file": "newgame.crt",
        "source": "c64online",
        "source_name": "c64online.com",
        "page": "https://c64online.com/c64-games/new-c64-game/",
    }
    monkeypatch.setattr("app.main.add_game_from_c64online_page", lambda _url: item)

    response = client.post("/api/games/add", json={"page_url": item["page"]})

    assert response.status_code == 201
    assert response.json()["game"] == item


def test_games_file():
    params = {"source": "c64online", "file": "batman-1986-isometric.prg"}
    response = client.get("/api/games/file", params=params)
    assert response.status_code == 200
    assert response.content[:2] == b"\x01\x08"

    head = client.head("/api/games/file", params=params)
    assert head.status_code == 200
    assert head.content == b""
    assert int(head.headers["content-length"]) == len(response.content)

    emulator_response = client.get("/api/games/c64online/batman-1986-isometric.prg")
    assert emulator_response.status_code == 200
    assert emulator_response.content == response.content
    assert client.head("/api/games/c64online/batman-1986-isometric.prg").status_code == 200

    assert client.get("/api/games/file", params={"source": "evil", "file": "x.prg"}).status_code == 400


def test_emulator_compression_assets():
    for asset in (
        "extract7z.js",
        "extractzip.js",
        "libunrar.js",
        "libunrar.wasm",
    ):
        response = client.get(f"/static/emulatorjs/data/compression/{asset}")
        assert response.status_code == 200
        assert response.content


def test_emulator_vice_x64_assets():
    for asset in (
        "cores/vice_x64-wasm.data",
        "cores/vice_x64-legacy-wasm.data",
        "cores/reports/vice_x64.json",
    ):
        response = client.get(f"/static/emulatorjs/data/{asset}")
        assert response.status_code == 200
        assert response.content


def test_games_update_and_delete(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "catalog.db")
    item = {
        "slug": "editable-game",
        "title": "Editable Game",
        "file": "editable-game.prg",
        "source": "remote-editable-game",
        "source_name": "example.com",
        "page": "https://example.com/editable-game/",
        "image_url": "https://example.com/editable-game.prg",
    }
    with game_catalog._connect_catalog() as connection:
        connection.execute(
            "INSERT INTO games (slug, title, file, source, source_name, page, image_url) VALUES (?, ?, ?, ?, ?, ?, ?)",
            tuple(item[key] for key in ("slug", "title", "file", "source", "source_name", "page", "image_url")),
        )

    updated = client.put("/api/games/editable-game", json={"title": "Renamed Game"})
    assert updated.status_code == 200
    assert updated.json()["game"]["title"] == "Renamed Game"

    deleted = client.delete("/api/games/editable-game")
    assert deleted.status_code == 200
    assert game_catalog.resolve_game("Renamed Game") is None


def test_direct_remote_game_url(monkeypatch):
    parsed_item = {
        "slug": "sample-game",
        "title": "Sample Game",
        "file": "sample-game.prg",
        "source": "remote-sample-game",
        "source_name": "example.com",
        "page": "https://example.com/sample-game.prg",
        "image_url": "https://example.com/sample-game.prg",
    }
    monkeypatch.setattr(game_catalog, "inspect_game_url", lambda _url, _title="": parsed_item)
    item = game_catalog.inspect_game_url("https://example.com/sample-game.prg", "Sample Game")
    assert item["source"].startswith("remote-")
    assert item["file"].endswith(".prg")
