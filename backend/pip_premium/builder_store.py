"""Private, durable storage of verified builder definitions. Never import stored Python."""

import json
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path
from uuid import uuid4

from .research import _words


class BuilderStore:
    def __init__(self, directory: Path):
        self.directory = directory

    @contextmanager
    def _connection(self):
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.directory / "builders-v1.sqlite", timeout=2)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS builders (id TEXT PRIMARY KEY, card TEXT, definition TEXT)")
            db.execute("CREATE TABLE IF NOT EXISTS systems (query TEXT PRIMARY KEY, definition TEXT)")
            yield db

    @staticmethod
    def _key(feature):
        return json.dumps([sorted(_words(feature[k])) for k in ("set", "feature")])

    def system(self, feature):
        with self._connection() as db:
            row = db.execute("SELECT definition FROM systems WHERE query = ?", (self._key(feature),)).fetchone()
        return json.loads(row[0]) if row else None

    def save_system(self, feature, definition):
        with self._connection() as db:
            db.execute("INSERT OR REPLACE INTO systems VALUES (?, ?)", (self._key(feature), json.dumps(definition)))

    def save(self, definition):
        spec = definition["spec"]
        card = {k: spec[k] for k in ("feature", "unit", "size", "other_size", "color", "other_color", "scope")}
        key = uuid4().hex
        with self._connection() as db:
            db.execute("INSERT INTO builders VALUES (?, ?, ?)", (key, json.dumps(card), json.dumps(definition)))
        return key

    def shortlist(self, prompt):
        """Send metadata only to the observer. Neither stored code nor original prompts are needed."""
        text = prompt if isinstance(prompt, str) else " ".join(p["text"] for p in prompt if p["type"] == "text")
        terms = _words(text)
        with self._connection() as db:
            cards = {key: json.loads(card) for key, card in db.execute("SELECT id, card FROM builders ORDER BY rowid DESC")}
        ranked = sorted(cards, key=lambda k: -len(terms & _words(cards[k]["feature"] + " " + cards[k]["unit"])))
        return {k: cards[k] for k in ranked[:12]}

    def load(self, key):
        with self._connection() as db:
            row = db.execute("SELECT definition FROM builders WHERE id = ?", (key,)).fetchone()
        if not row:
            raise ValueError("Builder unavailable")
        return json.loads(row[0])


STORE_ERRORS = (OSError, sqlite3.Error, ValueError, KeyError, TypeError)
