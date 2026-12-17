"""Roblox game preset catalog, Top-20 most played fetcher, & live search helpers (pure stdlib)."""

from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request
import uuid
from typing import Any, Dict, List, Optional


# Offline fallback presets (used before first online Top-20 fetch completes)
POPULAR_ROBLOX_GAMES: List[Dict[str, str]] = [
    {"name": "Anime Pixel Legends", "place_id": "127888232241302"},
    {"name": "Blox Fruits", "place_id": "2753915549"},
    {"name": "99 Nights in the Forest", "place_id": "79546208627805"},
    {"name": "Fisch", "place_id": "16732694052"},
    {"name": "Grow a Garden", "place_id": "126884695634066"},
    {"name": "Pet Simulator 99!", "place_id": "8737899170"},
    {"name": "Bee Swarm Simulator", "place_id": "1537690962"},
    {"name": "Sol's RNG", "place_id": "15532962292"},
    {"name": "Dead Rails", "place_id": "116495829188952"},
    {"name": "King Legacy", "place_id": "4520749081"},
    {"name": "Anime Vanguards", "place_id": "16146832113"},
    {"name": "Anime Last Stand", "place_id": "12886143095"},
    {"name": "ARISE CROSSOVER", "place_id": "87039211657390"},
    {"name": "Blue Lock: Rivals", "place_id": "18668065416"},
    {"name": "Anime Defenders", "place_id": "17017769292"},
    {"name": "Adopt Me!", "place_id": "920587237"},
    {"name": "Brookhaven RP", "place_id": "4924922222"},
    {"name": "Murder Mystery 2", "place_id": "142823291"},
    {"name": "DOORS", "place_id": "6516141723"},
    {"name": "Dress To Impress", "place_id": "15101393044"},
]


def extract_place_id_from_text(raw: str) -> str:
    """Extract numeric Place ID from either plain digits or a Roblox game URL."""
    txt = (raw or "").strip()
    if not txt:
        return ""
    m = re.search(r"roblox\.com/games/(\d+)", txt, re.IGNORECASE)
    if m:
        return m.group(1)
    if "  |  " in txt:
        tail = txt.split("  |  ", 1)[1]
        m2 = re.match(r"(\d+)", tail.strip())
        if m2:
            return m2.group(1)
    return "".join(ch for ch in txt if ch.isdigit())


def format_game_choice(
    name: str,
    place_id: str,
    player_count: Optional[int] = None,
    rank: Optional[int] = None,
    is_custom: bool = False,
) -> str:
    clean_name = " ".join((name or "").split()).strip() or f"Place {place_id}"
    prefix = ""
    if is_custom:
        prefix = "⭐ "
    elif rank and rank > 0:
        prefix = f"🔥#{rank} "

    if player_count and player_count > 0:
        return f"{prefix}{clean_name}  |  {place_id}  ({player_count:,} คน)"
    return f"{prefix}{clean_name}  |  {place_id}"


def fetch_top_playing_games(limit: int = 20, timeout: float = 8.0) -> List[Dict[str, Any]]:
    """
    Fetch the Top-N most played Roblox games right now via Roblox Explore API,
    sorted descending by live concurrent playerCount.
    """
    url = (
        "https://apis.roblox.com/explore-api/v1/get-sort-content"
        f"?sessionId={uuid.uuid4()}&sortId=top-playing-now&device=computer&country=all"
    )
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8", errors="ignore"))

    raw_games = data.get("games") or []
    cleaned: List[Dict[str, Any]] = []
    seen = set()
    for item in raw_games:
        pid = item.get("rootPlaceId")
        name = " ".join(str(item.get("name") or "").split()).strip()
        if not pid or not name:
            continue
        pid_str = str(pid)
        if pid_str in seen:
            continue
        seen.add(pid_str)
        cleaned.append(
            {
                "name": name,
                "place_id": pid_str,
                "player_count": int(item.get("playerCount") or 0),
            }
        )

    cleaned.sort(key=lambda g: g["player_count"], reverse=True)
    results = cleaned[:limit]
    for idx, item in enumerate(results, start=1):
        item["rank"] = idx
    return results


def search_roblox_games(query: str, limit: int = 18, timeout: float = 6.0) -> List[Dict[str, Any]]:
    """Search live Roblox games by keyword via Roblox's public omni-search API."""
    kw = (query or "").strip()
    if len(kw) < 2:
        return []

    url = (
        "https://apis.roblox.com/search-api/omni-search"
        f"?searchQuery={urllib.parse.quote(kw)}&sessionId={uuid.uuid4()}&pageType=all"
    )
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8", errors="ignore"))

    results: List[Dict[str, Any]] = []
    seen_pids = set()
    for group in data.get("searchResults", []):
        if group.get("contentGroupType") != "Game":
            continue
        for item in group.get("contents", []):
            pid = item.get("rootPlaceId")
            name = (item.get("name") or "").strip()
            if not pid or not name:
                continue
            pid_str = str(pid)
            if pid_str in seen_pids:
                continue
            seen_pids.add(pid_str)
            results.append(
                {
                    "name": name,
                    "place_id": pid_str,
                    "player_count": int(item.get("playerCount") or 0),
                    "creator": (item.get("creatorName") or "").strip(),
                }
            )
            if len(results) >= limit:
                return results
    return results


def fetch_game_name_by_place_id(place_id: str, timeout: float = 5.0) -> Optional[str]:
    """Resolve official Roblox experience name from a numeric Place ID."""
    clean_pid = "".join(ch for ch in (place_id or "").strip() if ch.isdigit())
    if not clean_pid:
        return None
    u_req = urllib.request.Request(
        f"https://apis.roblox.com/universes/v1/places/{clean_pid}/universe",
        headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"},
    )
    with urllib.request.urlopen(u_req, timeout=timeout) as resp:
        u_data = json.loads(resp.read().decode("utf-8", errors="ignore"))
    universe_id = u_data.get("universeId")
    if not universe_id:
        return None

    g_req = urllib.request.Request(
        f"https://games.roblox.com/v1/games?universeIds={universe_id}",
        headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"},
    )
    with urllib.request.urlopen(g_req, timeout=timeout) as resp:
        g_data = json.loads(resp.read().decode("utf-8", errors="ignore"))
    games = g_data.get("data") or []
    if games and games[0].get("name"):
        return str(games[0]["name"]).strip()
    return None
