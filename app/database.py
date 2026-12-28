from __future__ import annotations

import csv
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from app.config import DB_PATH

ENTRY_TYPE_WORD = "word"
ENTRY_TYPE_SENTENCE = "sentence"


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def normalize_text(text: str) -> str:
    """Collapse whitespace and lowercase for deduplication."""
    return " ".join(text.strip().split()).lower()


def classify_entry_type(text: str) -> str:
    """Classify cleaned text as a single word or a multi-word sentence/phrase."""
    cleaned = " ".join(text.strip().split())
    if len(cleaned.split()) <= 1:
        return ENTRY_TYPE_WORD
    return ENTRY_TYPE_SENTENCE


@dataclass
class DictionaryEntry:
    id: int
    english_text: str
    normalized_text: str
    turkish_meaning: str
    english_definition: str
    phonetic: str
    example_sentence: str
    notes: str
    lookup_count: int
    mastered: bool
    created_at: str
    updated_at: str
    entry_type: str = ENTRY_TYPE_WORD


class DictionaryDB:
    """SQLite persistence layer for the personal dictionary."""

    def __init__(self, db_path: Path = DB_PATH) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.init_db()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path, timeout=10.0)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS entries (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    english_text TEXT NOT NULL,
                    normalized_text TEXT NOT NULL UNIQUE,
                    turkish_meaning TEXT NOT NULL DEFAULT '',
                    english_definition TEXT NOT NULL DEFAULT '',
                    phonetic TEXT NOT NULL DEFAULT '',
                    example_sentence TEXT NOT NULL DEFAULT '',
                    notes TEXT NOT NULL DEFAULT '',
                    entry_type TEXT NOT NULL DEFAULT 'word',
                    lookup_count INTEGER NOT NULL DEFAULT 1,
                    mastered INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            columns = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(entries)").fetchall()
            }
            if "entry_type" not in columns:
                conn.execute(
                    "ALTER TABLE entries ADD COLUMN entry_type TEXT NOT NULL DEFAULT 'word'"
                )
                rows = conn.execute("SELECT id, english_text FROM entries").fetchall()
                for row in rows:
                    inferred = classify_entry_type(row["english_text"])
                    conn.execute(
                        "UPDATE entries SET entry_type = ? WHERE id = ?",
                        (inferred, row["id"]),
                    )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_entries_updated_at ON entries(updated_at DESC)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_entries_type ON entries(entry_type)"
            )

    @staticmethod
    def _row_to_entry(row: sqlite3.Row) -> DictionaryEntry:
        return DictionaryEntry(
            id=row["id"],
            english_text=row["english_text"],
            normalized_text=row["normalized_text"],
            turkish_meaning=row["turkish_meaning"],
            english_definition=row["english_definition"],
            phonetic=row["phonetic"],
            example_sentence=row["example_sentence"],
            notes=row["notes"],
            lookup_count=row["lookup_count"],
            mastered=bool(row["mastered"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            entry_type=row["entry_type"],
        )

    def add_or_update_entry(
        self,
        english_text: str,
        turkish_meaning: str = "",
        english_definition: str = "",
        phonetic: str = "",
        example_sentence: str = "",
        notes: str = "",
        entry_type: str | None = None,
    ) -> tuple[DictionaryEntry, bool]:
        cleaned = " ".join(english_text.strip().split())
        if not cleaned:
            raise ValueError("English text cannot be empty.")

        norm = normalize_text(cleaned)
        resolved_type = entry_type or classify_entry_type(cleaned)
        now = _utc_now_iso()

        with self._connect() as conn:
            existing = conn.execute(
                "SELECT * FROM entries WHERE normalized_text = ?", (norm,)
            ).fetchone()

            if existing is not None:
                new_tr = existing["turkish_meaning"] or turkish_meaning.strip()
                new_def = existing["english_definition"] or english_definition.strip()
                new_phonetic = existing["phonetic"] or phonetic.strip()
                new_example = existing["example_sentence"] or example_sentence.strip()
                new_notes = existing["notes"] or notes.strip()
                conn.execute(
                    """
                    UPDATE entries
                    SET lookup_count = lookup_count + 1,
                        turkish_meaning = ?,
                        english_definition = ?,
                        phonetic = ?,
                        example_sentence = ?,
                        notes = ?,
                        updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        new_tr,
                        new_def,
                        new_phonetic,
                        new_example,
                        new_notes,
                        now,
                        existing["id"],
                    ),
                )
                row = conn.execute(
                    "SELECT * FROM entries WHERE id = ?", (existing["id"],)
                ).fetchone()
                return self._row_to_entry(row), False

            cursor = conn.execute(
                """
                INSERT INTO entries (
                    english_text, normalized_text, turkish_meaning,
                    english_definition, phonetic, example_sentence,
                    notes, entry_type, lookup_count, mastered, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, 0, ?, ?)
                """,
                (
                    cleaned,
                    norm,
                    turkish_meaning.strip(),
                    english_definition.strip(),
                    phonetic.strip(),
                    example_sentence.strip(),
                    notes.strip(),
                    resolved_type,
                    now,
                    now,
                ),
            )
            row = conn.execute(
                "SELECT * FROM entries WHERE id = ?", (cursor.lastrowid,)
            ).fetchone()
            return self._row_to_entry(row), True

    def get_entry(self, entry_id: int) -> DictionaryEntry | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM entries WHERE id = ?", (entry_id,)
            ).fetchone()
            return self._row_to_entry(row) if row else None

    def list_entries(
        self,
        search: str = "",
        filter_mode: str = "all",
        entry_type: str | None = None,
    ) -> list[DictionaryEntry]:
        clauses: list[str] = []
        params: list[object] = []

        if entry_type in (ENTRY_TYPE_WORD, ENTRY_TYPE_SENTENCE):
            clauses.append("entry_type = ?")
            params.append(entry_type)

        if filter_mode == "learning":
            clauses.append("mastered = 0")
        elif filter_mode == "mastered":
            clauses.append("mastered = 1")

        term = search.strip().lower()
        if term:
            like = f"%{term}%"
            clauses.append(
                "(LOWER(english_text) LIKE ? OR LOWER(turkish_meaning) LIKE ? "
                "OR LOWER(notes) LIKE ? OR LOWER(english_definition) LIKE ?)"
            )
            params.extend([like, like, like, like])

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"SELECT * FROM entries {where_sql} ORDER BY updated_at DESC, id DESC"

        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
            return [self._row_to_entry(r) for r in rows]

    def update_entry(
        self,
        entry_id: int,
        english_text: str,
        turkish_meaning: str,
        english_definition: str = "",
        phonetic: str = "",
        example_sentence: str = "",
        notes: str = "",
        mastered: bool = False,
        entry_type: str | None = None,
    ) -> DictionaryEntry | None:
        cleaned = " ".join(english_text.strip().split())
        if not cleaned:
            raise ValueError("English text cannot be empty.")
        norm = normalize_text(cleaned)
        now = _utc_now_iso()

        with self._connect() as conn:
            existing = conn.execute(
                "SELECT entry_type FROM entries WHERE id = ?", (entry_id,)
            ).fetchone()
            if existing is None:
                return None

            resolved_type = entry_type or existing["entry_type"]
            conn.execute(
                """
                UPDATE entries
                SET english_text = ?,
                    normalized_text = ?,
                    turkish_meaning = ?,
                    english_definition = ?,
                    phonetic = ?,
                    example_sentence = ?,
                    notes = ?,
                    entry_type = ?,
                    mastered = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    cleaned,
                    norm,
                    turkish_meaning.strip(),
                    english_definition.strip(),
                    phonetic.strip(),
                    example_sentence.strip(),
                    notes.strip(),
                    resolved_type,
                    int(mastered),
                    now,
                    entry_id,
                ),
            )
            row = conn.execute(
                "SELECT * FROM entries WHERE id = ?", (entry_id,)
            ).fetchone()
            return self._row_to_entry(row) if row else None

    def toggle_mastered(self, entry_id: int) -> DictionaryEntry | None:
        now = _utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE entries
                SET mastered = CASE WHEN mastered = 0 THEN 1 ELSE 0 END,
                    updated_at = ?
                WHERE id = ?
                """,
                (now, entry_id),
            )
            row = conn.execute(
                "SELECT * FROM entries WHERE id = ?", (entry_id,)
            ).fetchone()
            return self._row_to_entry(row) if row else None

    def delete_entry(self, entry_id: int) -> bool:
        with self._connect() as conn:
            cursor = conn.execute("DELETE FROM entries WHERE id = ?", (entry_id,))
            return cursor.rowcount > 0

    def get_stats(self) -> dict[str, int]:
        today_prefix = datetime.now().astimezone().date().isoformat()
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT
                    COUNT(*) AS total,
                    COALESCE(SUM(CASE WHEN entry_type = 'word' THEN 1 ELSE 0 END), 0) AS words,
                    COALESCE(SUM(CASE WHEN entry_type = 'sentence' THEN 1 ELSE 0 END), 0) AS sentences,
                    COALESCE(SUM(CASE WHEN mastered = 1 THEN 1 ELSE 0 END), 0) AS mastered,
                    COALESCE(SUM(CASE WHEN mastered = 0 THEN 1 ELSE 0 END), 0) AS learning,
                    COALESCE(SUM(CASE WHEN created_at LIKE ? THEN 1 ELSE 0 END), 0) AS added_today
                FROM entries
                """,
                (f"{today_prefix}%",),
            ).fetchone()
            return {
                "total": int(row["total"]),
                "words": int(row["words"]),
                "sentences": int(row["sentences"]),
                "mastered": int(row["mastered"]),
                "learning": int(row["learning"]),
                "added_today": int(row["added_today"]),
            }

    def export_csv(
        self, destination: Path, entry_type: str | None = None
    ) -> int:
        entries = self.list_entries(entry_type=entry_type)
        destination.parent.mkdir(parents=True, exist_ok=True)
        with destination.open("w", newline="", encoding="utf-8-sig") as f:
            writer = csv.writer(f)
            writer.writerow(
                [
                    "Type",
                    "English",
                    "Turkish Meaning",
                    "Phonetic",
                    "English Definition",
                    "Example Sentence",
                    "Notes",
                    "Lookup Count",
                    "Mastered",
                    "Created At",
                    "Updated At",
                ]
            )
            for e in entries:
                writer.writerow(
                    [
                        "Kelime" if e.entry_type == ENTRY_TYPE_WORD else "Cümle",
                        e.english_text,
                        e.turkish_meaning,
                        e.phonetic,
                        e.english_definition,
                        e.example_sentence,
                        e.notes,
                        e.lookup_count,
                        "Yes" if e.mastered else "No",
                        e.created_at,
                        e.updated_at,
                    ]
                )
        return len(entries)
