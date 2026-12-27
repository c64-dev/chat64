"""Curated and user-added C64 game catalog entries."""

from __future__ import annotations

import re
import socket
import sqlite3
import ssl
from html.parser import HTMLParser
from ipaddress import ip_address
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, unquote, urljoin, urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen

from .config import BASE_DIR
from .storage import _connect

GAMES_DIR = BASE_DIR / "static" / "games"
C64ONLINE_PAGE_HOST = "c64online.com"
C64ONLINE_PAGE_PREFIX = "/c64-games/"
C64ONLINE_GAME_BASE = "https://c64online.com/wp-content/c64/games/"
SUPPORTED_MEDIA_EXTENSIONS = {
    ".prg", ".p00", ".crt", ".zip", ".7z", ".d64", ".d71", ".d81",
    ".d80", ".d82", ".g64", ".g41", ".x64", ".t64", ".tap", ".s64",
    ".nib", ".m3u", ".vsf", ".bin", ".cmd",
}

CATALOG: list[dict[str, str]] = [
    {
        "slug": "batman-1986-isometric",
        "title": "Batman (1986 Isometric)",
        "file": "batman-1986-isometric.prg",
        "source": "c64online",
        "source_name": "c64online.com",
        "page": "https://c64online.com/c64-games/batman-1986-isometric/",
    },
    {
        "slug": "pac-man",
        "title": "Pac-Man",
        "file": "Pac-Man (1983)(Atari).zip",
        "source": "c64online",
        "source_name": "c64online.com",
        "page": "https://c64online.com/c64-games/pac-man/",
    },
    {
        "slug": "rick-dangerous-ii",
        "title": "Rick Dangerous II",
        "file": "rickdangerous2_magicdesk.crt",
        "source": "c64online",
        "source_name": "c64online.com",
        "page": "https://c64online.com/c64-games/rick-dangerous-ii/",
    },
]


class GameCatalogError(ValueError):
    """A user-facing error while validating or adding a game page."""


class _MediaLinkParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title = ""
        self.links: list[str] = []
        self._in_title = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if tag == "title":
            self._in_title = True
        if tag in {"a", "source"}:
            link = attributes.get("href") or attributes.get("src")
            if link:
                self.links.append(link.strip())

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self._in_title = False

    def handle_data(self, data: str) -> None:
        if self._in_title and not self.title:
            self.title = data.strip()


def _validate_public_https_url(url: str) -> str:
    parsed = urlparse(url.strip())
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise GameCatalogError("Use a public HTTPS page or game-image URL.")
    host = parsed.hostname.rstrip(".").lower()
    if host == "localhost" or host.endswith(".localhost") or host.endswith(".local"):
        raise GameCatalogError("Local and private network URLs are not supported.")
    try:
        addresses = {ip_address(info[4][0]) for info in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)}
    except (OSError, ValueError):
        raise GameCatalogError("That URL host could not be reached.") from None
    if not addresses or any(not address.is_global for address in addresses):
        raise GameCatalogError("Local and private network URLs are not supported.")
    return url.strip()


class _PublicRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _validate_public_https_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open_public_url(request: Request, timeout: int = 20):
    _validate_public_https_url(request.full_url)
    context = ssl.create_default_context()
    try:
        import certifi
        context = ssl.create_default_context(cafile=certifi.where())
    except Exception:
        pass
    from urllib.request import HTTPSHandler
    opener = build_opener(_PublicRedirectHandler(), HTTPSHandler(context=context))
    return opener.open(request, timeout=timeout)


def _open_c64online(request: Request, timeout: int = 20):
    context = ssl.create_default_context()
    try:
        import certifi

        context = ssl.create_default_context(cafile=certifi.where())
    except Exception:
        pass
    return urlopen(request, timeout=timeout, context=context)


class _StartButtonParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title = ""
        self.filename = ""
        self._in_title = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if tag == "title":
            self._in_title = True
        if attributes.get("id") != "startgame":
            return
        title = attributes.get("title", "")
        if title.lower().startswith("start "):
            self.title = title[6:].strip()
        onclick = attributes.get("onclick", "")
        match = re.search(r"LoadGame\s*\(\s*(['\"])(.*?)\1", onclick, re.IGNORECASE)
        if match:
            self.filename = unquote(match.group(2)).strip()

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self._in_title = False

    def handle_data(self, data: str) -> None:
        if self._in_title and not self.title:
            self.title = data.strip()


def _connect_catalog() -> sqlite3.Connection:
    connection = _connect()
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS games (
            slug TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            file TEXT NOT NULL,
            source TEXT NOT NULL,
            source_name TEXT NOT NULL,
            page TEXT NOT NULL UNIQUE,
            image_url TEXT
        )
        """
    )
    columns = {row[1] for row in connection.execute("PRAGMA table_info(games)")}
    if "image_url" not in columns:
        connection.execute("ALTER TABLE games ADD COLUMN image_url TEXT")
    connection.execute(
        "CREATE TABLE IF NOT EXISTS deleted_games (slug TEXT PRIMARY KEY)"
    )
    return connection


def _user_games() -> list[dict[str, str]]:
    with _connect_catalog() as connection:
        rows = connection.execute(
            "SELECT slug, title, file, source, source_name, page, image_url FROM games ORDER BY title COLLATE NOCASE"
        ).fetchall()
    return [dict(row) for row in rows]


def list_games() -> list[dict[str, str]]:
    """Return built-in and user-added catalog items not hidden by the user."""
    with _connect_catalog() as connection:
        deleted = {row[0] for row in connection.execute("SELECT slug FROM deleted_games")}
    games_by_slug = {item["slug"]: dict(item) for item in CATALOG}
    games_by_slug.update({item["slug"]: {k: v for k, v in item.items() if v is not None} for item in _user_games()})
    for slug in deleted:
        games_by_slug.pop(slug, None)
    return sorted(games_by_slug.values(), key=lambda item: item["title"].casefold())


def resolve_game(query: str) -> dict[str, str] | None:
    q = _normalize(query)
    if not q:
        return None

    games = list_games()
    for item in games:
        if q in {_normalize(item["slug"]), _normalize(item["title"])}:
            return dict(item)

    matches = []
    for item in games:
        hay = _normalize(item["title"]) + " " + _normalize(item["slug"])
        if q in hay or hay in q:
            matches.append(item)
            continue
        q_tokens = [token for token in q.split() if token]
        if q_tokens and all(token in hay for token in q_tokens):
            matches.append(item)
    if not matches:
        return None
    matches.sort(key=lambda item: len(item["title"]))
    return dict(matches[0])


def inspect_c64online_page(page_url: str) -> dict[str, str]:
    """Read game metadata and the exact image filename from a C64Online page.

    Only the HTML page and image HEAD response are requested; the game image
    itself is not downloaded or cached by this operation.
    """
    parsed = urlparse(page_url.strip())
    if (
        parsed.scheme != "https"
        or parsed.hostname not in {C64ONLINE_PAGE_HOST, f"www.{C64ONLINE_PAGE_HOST}"}
        or not parsed.path.startswith(C64ONLINE_PAGE_PREFIX)
        or parsed.query
        or parsed.fragment
    ):
        raise GameCatalogError("Use a C64Online game page URL, such as https://c64online.com/c64-games/pac-man/.")

    canonical_page = f"https://{C64ONLINE_PAGE_HOST}{parsed.path.rstrip('/')}/"
    request = Request(canonical_page, headers={"User-Agent": "Chat64/1.0 (game catalog)"})
    try:
        with _open_c64online(request) as response:
            page_html = response.read(2_000_000).decode("utf-8", errors="replace")
    except (HTTPError, URLError, TimeoutError, OSError) as exc:
        raise GameCatalogError("Could not read that C64Online page. Check the link and try again.") from exc

    parser = _StartButtonParser()
    parser.feed(page_html)
    title = parser.title
    filename = parser.filename
    if not filename:
        raise GameCatalogError("No supported game start button was found on that page.")

    media_name = Path(filename).name
    extension = Path(media_name).suffix.lower()
    if media_name != filename or extension not in SUPPORTED_MEDIA_EXTENSIONS:
        raise GameCatalogError(f"C64Online lists an unsupported game image format: {extension or 'unknown'}.")
    if not title:
        title = Path(parsed.path.rstrip("/")).name.replace("-", " ").title()
    slug = Path(parsed.path.rstrip("/")).name.lower()
    if not slug or not re.fullmatch(r"[a-z0-9-]+", slug):
        raise GameCatalogError("Could not determine a safe game ID from that page URL.")

    # Confirm that the exact asset named by C64Online exists, without fetching
    # the game bytes. Quote spaces and punctuation as a URL path component.
    media_url = C64ONLINE_GAME_BASE + quote(media_name, safe="-._~")
    try:
        with _open_c64online(Request(media_url, method="HEAD", headers={"User-Agent": "Chat64/1.0 (game catalog)"})) as response:
            if response.status < 200 or response.status >= 300:
                raise GameCatalogError("C64Online's game image is not currently available.")
    except GameCatalogError:
        raise
    except (HTTPError, URLError, TimeoutError, OSError) as exc:
        raise GameCatalogError("C64Online's game image could not be verified. Try again later or choose another title.") from exc

    return {
        "slug": slug,
        "title": title,
        "file": media_name,
        "source": "c64online",
        "source_name": "c64online.com",
        "page": canonical_page,
    }


def add_game_from_c64online_page(page_url: str) -> dict[str, str]:
    """Validate and persist one C64Online game page as catalog metadata."""
    item = inspect_c64online_page(page_url)
    if any(game["slug"] == item["slug"] for game in list_games()):
        raise GameCatalogError(f"{item['title']} is already in the game catalog.")
    try:
        with _connect_catalog() as connection:
            connection.execute(
                "INSERT INTO games (slug, title, file, source, source_name, page) VALUES (?, ?, ?, ?, ?, ?)",
                tuple(item[key] for key in ("slug", "title", "file", "source", "source_name", "page")),
            )
            connection.execute("DELETE FROM deleted_games WHERE slug = ?", (item["slug"],))
    except sqlite3.IntegrityError as exc:
        raise GameCatalogError("That game page has already been added.") from exc
    return item


def inspect_game_url(page_url: str, title_override: str = "") -> dict[str, str]:
    """Discover one supported C64 image from a public HTTPS page or image URL."""
    cleaned = _validate_public_https_url(page_url)
    parsed = urlparse(cleaned)
    if parsed.hostname in {C64ONLINE_PAGE_HOST, f"www.{C64ONLINE_PAGE_HOST}"} and parsed.path.startswith(C64ONLINE_PAGE_PREFIX):
        return inspect_c64online_page(cleaned)

    media_url = cleaned
    media_name = Path(unquote(parsed.path)).name
    extension = Path(media_name).suffix.lower()
    page_title = ""
    if extension not in SUPPORTED_MEDIA_EXTENSIONS:
        request = Request(cleaned, headers={"User-Agent": "Chat64/1.0 (game catalog)"})
        try:
            with _open_public_url(request) as response:
                content_type = response.headers.get("Content-Type", "").lower()
                if content_type and "html" not in content_type:
                    raise GameCatalogError("That URL is not a supported C64 game image or HTML game page.")
                page_html = response.read(2_000_000).decode("utf-8", errors="replace")
        except GameCatalogError:
            raise
        except (HTTPError, URLError, TimeoutError, OSError) as exc:
            raise GameCatalogError("Could not read that game page. Check the link and try again.") from exc
        parser = _MediaLinkParser()
        parser.feed(page_html)
        page_title = parser.title
        candidates = []
        for href in parser.links:
            absolute = urljoin(cleaned, href)
            candidate = urlparse(absolute)
            name = Path(unquote(candidate.path)).name
            if candidate.scheme == "https" and Path(name).suffix.lower() in SUPPORTED_MEDIA_EXTENSIONS:
                candidates.append((absolute, name))
        if not candidates:
            raise GameCatalogError("No direct C64 game-image link was found. Try a direct .PRG, .CRT, .D64, or .ZIP URL.")
        media_url, media_name = candidates[0]
        _validate_public_https_url(media_url)
        extension = Path(media_name).suffix.lower()

    if not media_name or extension not in SUPPORTED_MEDIA_EXTENSIONS:
        raise GameCatalogError("The URL does not point to a supported C64 game-image format.")
    if len(media_name) > 180 or any(ch in media_name for ch in "/\\\x00"):
        raise GameCatalogError("The game image has an invalid filename.")
    try:
        with _open_public_url(Request(media_url, method="HEAD", headers={"User-Agent": "Chat64/1.0 (game catalog)"})) as response:
            if response.status < 200 or response.status >= 300:
                raise GameCatalogError("The game image is not currently available.")
    except GameCatalogError:
        raise
    except (HTTPError, URLError, TimeoutError, OSError) as exc:
        raise GameCatalogError("The game image could not be verified. Try again later or choose another title.") from exc

    title = title_override.strip() or page_title
    if not title:
        title = Path(media_name).stem.replace("_", " ").replace("-", " ").strip().title()
    if len(title) > 100:
        raise GameCatalogError("Game titles must be 100 characters or fewer.")
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:80].strip("-")
    if not slug:
        raise GameCatalogError("Enter a title containing letters or numbers.")
    return {
        "slug": slug,
        "title": title,
        "file": media_name,
        "source": f"remote-{slug}",
        "source_name": (urlparse(media_url).hostname or "remote source").removeprefix("www."),
        "page": cleaned,
        "image_url": media_url,
    }


def add_game_from_url(page_url: str, title: str = "") -> dict[str, str]:
    item = inspect_game_url(page_url, title)
    if any(game["slug"] == item["slug"] for game in list_games()):
        raise GameCatalogError(f"{item['title']} is already in the game catalog.")
    try:
        with _connect_catalog() as connection:
            connection.execute(
                "INSERT INTO games (slug, title, file, source, source_name, page, image_url) VALUES (?, ?, ?, ?, ?, ?, ?)",
                tuple(item[key] for key in ("slug", "title", "file", "source", "source_name", "page", "image_url")),
            )
            connection.execute("DELETE FROM deleted_games WHERE slug = ?", (item["slug"],))
    except sqlite3.IntegrityError as exc:
        raise GameCatalogError("That game page or title has already been added.") from exc
    return item


def update_game_title(slug: str, title: str) -> dict[str, str] | None:
    title = title.strip()
    if not title or len(title) > 100:
        raise GameCatalogError("Enter a title between 1 and 100 characters.")
    item = next((game for game in list_games() if game["slug"] == slug), None)
    if item is None:
        return None
    item["title"] = title
    try:
        with _connect_catalog() as connection:
            connection.execute(
                "INSERT INTO games (slug, title, file, source, source_name, page, image_url) VALUES (?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(slug) DO UPDATE SET title=excluded.title, file=excluded.file, source=excluded.source, "
                "source_name=excluded.source_name, page=excluded.page, image_url=excluded.image_url",
                tuple(item.get(key) for key in ("slug", "title", "file", "source", "source_name", "page", "image_url")),
            )
    except sqlite3.IntegrityError as exc:
        raise GameCatalogError("That game title conflicts with another catalog entry.") from exc
    return item


def delete_game(slug: str) -> bool:
    item = next((game for game in list_games() if game["slug"] == slug), None)
    if item is None:
        return False
    with _connect_catalog() as connection:
        connection.execute("DELETE FROM games WHERE slug = ?", (slug,))
        if any(game["slug"] == slug for game in CATALOG):
            connection.execute("INSERT OR IGNORE INTO deleted_games (slug) VALUES (?)", (slug,))
    return True


def build_file_url(source: str, file_name: str) -> str | None:
    if source != "c64online":
        return None
    safe = "".join(ch for ch in file_name if ch.isalnum() or ch in " .()_+-")
    if safe != file_name or Path(safe).suffix.lower() not in SUPPORTED_MEDIA_EXTENSIONS:
        return None
    return C64ONLINE_GAME_BASE + quote(safe, safe="-._~")


def game_image_url(source: str, file_name: str) -> str | None:
    """Resolve a catalog image URL; custom sources use their validated stored URL."""
    for game in list_games():
        if game["source"] == source and game["file"] == file_name:
            image_url = game.get("image_url")
            if image_url:
                try:
                    return _validate_public_https_url(image_url)
                except GameCatalogError:
                    return None
    return build_file_url(source, file_name)


def local_game_path(source: str, file_name: str) -> Path | None:
    """Path to a previously cached game image, if it is a supported item."""
    game = next((item for item in list_games() if item["source"] == source and item["file"] == file_name), None)
    if game is None or game_image_url(source, file_name) is None:
        return None
    if source == "c64online":
        return GAMES_DIR / file_name
    return GAMES_DIR / f"{game['slug']}{Path(file_name).suffix.lower()}"


def _normalize(value: str) -> str:
    out = []
    for ch in value.lower():
        out.append(ch if ch.isalnum() else " ")
    return " ".join("".join(out).split())
