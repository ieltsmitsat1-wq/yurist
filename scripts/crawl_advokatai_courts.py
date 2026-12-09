"""One-off: walk @AdvokatAi_bot's «🏛 Sudlar» menu from YOUR Telegram account and save every court to CSV.

Run it yourself (it logs in as you; the login code is typed by you in this terminal):

    .\\.venv\\Scripts\\python.exe -m pip install telethon
    $env:TG_API_ID = "<api_id>"; $env:TG_API_HASH = "<api_hash>"   # from https://my.telegram.org -> API development tools
    .\\.venv\\Scripts\\python.exe scripts\\crawl_advokatai_courts.py

Output (folder ``courts_export``, git-ignored):
- ``sudlar.csv``   turi, viloyat, nomi, manzil, telefon, email, jadval_url, lat, lon  (the bot's sheet format)
- ``xodimlar.csv`` yo'l, matn  ("Xodimlar telefon raqamlari" pages as raw text)

The session file is kept in your home folder, not in the repo. Delete it when you are done.
"""

import asyncio
import csv
import os
import re
import sys
from pathlib import Path
from typing import Any

from telethon import TelegramClient  # type: ignore[import-not-found]
from telethon.tl.custom.message import Message  # type: ignore[import-not-found]

BOT = "AdvokatAi_bot"
SECTION_BUTTON = "🏛 Sudlar"
INFO_BUTTON = "Sud haqida"
STAFF_BUTTON = "Xodimlar telefon"
SKIP_WORDS = ("orqaga", "sudlar bo'limi", "asosiy menyu", "назад")
CLICK_PAUSE = 1.2
WAIT_STEPS = 24  # x 0.5 s
MAX_DEPTH = 6

OUT_DIR = Path("courts_export")
SESSION = str(Path.home() / ".advokatai_crawler")
COURT_FIELDS = ["turi", "viloyat", "nomi", "manzil", "telefon", "email", "jadval_url", "lat", "lon"]


def buttons(msg: Message) -> list[tuple[int, int, Any]]:
    out: list[tuple[int, int, Any]] = []
    for r, row in enumerate(msg.buttons or []):
        for c, btn in enumerate(row):
            out.append((r, c, btn))
    return out


def is_nav(text: str) -> bool:
    low = text.lower()
    return any(w in low for w in SKIP_WORDS)


def parse_card(text: str) -> dict[str, str]:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    card = {"nomi": re.sub(r"^[^\w«\"']+", "", lines[0]) if lines else ""}
    for ln in lines[1:]:
        key, _, value = ln.partition(":")
        k = key.strip().lower()
        if k.startswith("manzil"):
            card["manzil"] = value.strip()
        elif k.startswith("tel"):
            card["telefon"] = value.strip()
        elif "mail" in k:
            card["email"] = value.strip()
    return card


class Crawler:
    def __init__(self, client: TelegramClient) -> None:
        self.client = client
        self.courts: list[dict[str, str]] = []
        self.staff: list[dict[str, str]] = []
        self.seen: set[tuple[str, ...]] = set()

    async def last_id(self) -> int:
        msgs = await self.client.get_messages(BOT, limit=1)
        return int(msgs[0].id) if msgs else 0

    async def click(self, msg: Message, row: int, col: int) -> tuple[Message, list[Message]]:
        """Press an inline button; return the (possibly edited) message and any new bot messages."""
        before_id = await self.last_id()
        before = (msg.raw_text, msg.edit_date)
        try:
            await msg.click(row, col)
        except Exception as e:  # noqa: BLE001 - callback answer timeouts are normal
            print(f"  (click note: {type(e).__name__})")
        current, newer = msg, []
        for _ in range(WAIT_STEPS):
            await asyncio.sleep(0.5)
            current = await self.client.get_messages(BOT, ids=msg.id)
            newer = [m for m in await self.client.get_messages(BOT, min_id=before_id, limit=5) if not m.out]
            if (current.raw_text, current.edit_date) != before or newer:
                await asyncio.sleep(0.6)  # the map/venue message follows the card
                current = await self.client.get_messages(BOT, ids=msg.id)
                newer = [m for m in await self.client.get_messages(BOT, min_id=before_id, limit=5) if not m.out]
                break
        await asyncio.sleep(CLICK_PAUSE)
        return current, newer

    async def back(self, msg: Message) -> Message:
        for r, c, btn in buttons(msg):
            if "orqaga" in btn.text.lower():
                current, _ = await self.click(msg, r, c)
                return current
        return msg

    def record_court(self, path: list[str], card_msg: Message, newer: list[Message]) -> None:
        card = parse_card(card_msg.raw_text)
        for _, _, btn in buttons(card_msg):
            if getattr(btn, "url", None):
                card["jadval_url"] = btn.url
        for m in newer:
            geo = getattr(m.media, "geo", None)
            if geo is not None:
                card["lat"], card["lon"] = str(geo.lat), str(geo.long)
        card["turi"] = path[0] if path else ""
        card["viloyat"] = path[1] if len(path) > 2 else ""
        self.courts.append(card)
        print(f"  + {card['turi']} | {card['viloyat']} | {card['nomi']}")

    async def walk(self, msg: Message, path: list[str], staff: bool) -> Message:
        """Depth-first over the menu in ``msg``; returns the message after coming back to this level."""
        if len(path) >= MAX_DEPTH:
            return msg
        labels = [btn.text for _, _, btn in buttons(msg)]
        for label in labels:
            key = (*path, label)
            if is_nav(label) or key in self.seen:
                continue
            self.seen.add(key)
            match = next(((r, c, b) for r, c, b in buttons(msg) if b.text == label), None)
            if match is None or getattr(match[2], "url", None):
                continue
            r, c, _ = match
            print("/".join([*path, label]))
            current, newer = await self.click(msg, r, c)
            card_msg = next((m for m in [current, *newer] if "Manzil" in (m.raw_text or "")), None)
            if staff and not any(not is_nav(b.text) for _, _, b in buttons(current)):
                self.staff.append({"yo'l": " / ".join([*path, label]), "matn": current.raw_text})
                msg = await self.back(current)
            elif card_msg is not None and not staff:
                self.record_court([*path, label], card_msg, newer)
                msg = await self.back(current) if card_msg.id == current.id else current
            else:
                current = await self.walk(current, [*path, label], staff)
                msg = await self.back(current)
        return msg

    async def run(self) -> None:
        await self.client.send_message(BOT, SECTION_BUTTON)
        await asyncio.sleep(3)
        root = next(m for m in await self.client.get_messages(BOT, limit=5) if not m.out and m.buttons)
        for wanted, staff in ((INFO_BUTTON, False), (STAFF_BUTTON, True)):
            match = next(((r, c) for r, c, b in buttons(root) if wanted in b.text), None)
            if match is None:
                print(f"! '{wanted}' button not found")
                continue
            current, _ = await self.click(root, *match)
            current = await self.walk(current, [], staff)
            for r, c, b in buttons(current):  # «Sudlar bo'limi» returns to the root menu
                if "sudlar bo'limi" in b.text.lower():
                    current, _ = await self.click(current, r, c)
            root = current
            self.save()

    def save(self) -> None:
        OUT_DIR.mkdir(exist_ok=True)
        with (OUT_DIR / "sudlar.csv").open("w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=COURT_FIELDS)
            writer.writeheader()
            writer.writerows({k: row.get(k, "") for k in COURT_FIELDS} for row in self.courts)
        with (OUT_DIR / "xodimlar.csv").open("w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=["yo'l", "matn"])
            writer.writeheader()
            writer.writerows(self.staff)
        print(f"Saved {len(self.courts)} courts, {len(self.staff)} staff pages to {OUT_DIR.resolve()}")


async def main() -> None:
    api_id, api_hash = os.environ.get("TG_API_ID"), os.environ.get("TG_API_HASH")
    if not api_id or not api_hash:
        sys.exit("Set TG_API_ID and TG_API_HASH first (https://my.telegram.org -> API development tools).")
    async with TelegramClient(SESSION, int(api_id), api_hash) as client:
        crawler = Crawler(client)
        try:
            await crawler.run()
        finally:
            crawler.save()


if __name__ == "__main__":
    asyncio.run(main())
