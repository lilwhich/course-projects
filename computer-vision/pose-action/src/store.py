"""训练记录存储（SQLite）。

只存分析结果，不存原始视频与关键点——那些体积大且可从视频重算。
库文件默认落在 data/records.db。

两张表：
  sessions  一次分析（一段视频跑一轮）的汇总
  reps      该次分析里每一次动作的明细
"""

from __future__ import annotations

import os
import sqlite3
from datetime import datetime
from typing import Iterable

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at    TEXT    NOT NULL,
    video_name    TEXT    NOT NULL,
    video_path    TEXT    NOT NULL,
    exercise      TEXT    NOT NULL,
    display_name  TEXT,
    adaptive      INTEGER NOT NULL DEFAULT 0,
    count         INTEGER NOT NULL DEFAULT 0,
    segments      INTEGER NOT NULL DEFAULT 0,
    valid_reps    INTEGER NOT NULL DEFAULT 0,
    mean_score    REAL,
    fps           REAL,
    frames        INTEGER,
    duration_s    REAL,
    note          TEXT
);
CREATE TABLE IF NOT EXISTS reps (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id  INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    rep_no      INTEGER NOT NULL,
    bottom_s    REAL,
    score       REAL,
    grade       TEXT,
    flags       TEXT
);
CREATE INDEX IF NOT EXISTS idx_reps_session ON reps(session_id);
CREATE INDEX IF NOT EXISTS idx_sessions_created ON sessions(created_at);
"""


class Store:
    """训练记录库。每次操作独立开关连接，界面与脚本都能安全共用。"""

    def __init__(self, path: str) -> None:
        self.path = path
        parent = os.path.dirname(os.path.abspath(path))
        if parent:
            os.makedirs(parent, exist_ok=True)
        with self._connect() as conn:
            conn.executescript(SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    # ---------- 写入 ----------

    def add_session(self, *, video_name: str, video_path: str, exercise: str,
                    display_name: str = "", adaptive: bool = False,
                    count: int = 0, segments: int = 0, valid_reps: int = 0,
                    mean_score: float | None = None, fps: float | None = None,
                    frames: int | None = None, note: str = "",
                    reps: Iterable[dict] = ()) -> int:
        """写入一次分析，返回 session id。reps 为逐次明细（可空）。"""
        created = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        duration = (frames / fps) if (frames and fps) else None
        with self._connect() as conn:
            cursor = conn.execute(
                """INSERT INTO sessions
                   (created_at, video_name, video_path, exercise, display_name,
                    adaptive, count, segments, valid_reps, mean_score,
                    fps, frames, duration_s, note)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (created, video_name, video_path, exercise, display_name,
                 1 if adaptive else 0, int(count), int(segments), int(valid_reps),
                 mean_score, fps, frames, duration, note),
            )
            session_id = int(cursor.lastrowid)
            rows = [
                (session_id, int(r.get("rep") or 0), _num(r.get("bottom_s")),
                 _num(r.get("score")), str(r.get("grade") or ""), str(r.get("flags") or ""))
                for r in reps
            ]
            if rows:
                conn.executemany(
                    """INSERT INTO reps (session_id, rep_no, bottom_s, score, grade, flags)
                       VALUES (?,?,?,?,?,?)""",
                    rows,
                )
        return session_id

    def delete_sessions(self, ids: Iterable[int]) -> int:
        ids = [int(i) for i in ids]
        if not ids:
            return 0
        marks = ",".join("?" for _ in ids)
        with self._connect() as conn:
            conn.execute(f"DELETE FROM reps WHERE session_id IN ({marks})", ids)
            cursor = conn.execute(f"DELETE FROM sessions WHERE id IN ({marks})", ids)
        return int(cursor.rowcount)

    # ---------- 读取 ----------

    def list_sessions(self, exercise: str | None = None) -> list[sqlite3.Row]:
        sql = "SELECT * FROM sessions"
        args: list = []
        if exercise:
            sql += " WHERE exercise = ?"
            args.append(exercise)
        sql += " ORDER BY id DESC"
        with self._connect() as conn:
            return list(conn.execute(sql, args))

    def list_reps(self, session_id: int) -> list[sqlite3.Row]:
        with self._connect() as conn:
            return list(conn.execute(
                "SELECT * FROM reps WHERE session_id = ? ORDER BY rep_no", (session_id,)
            ))

    def summary(self) -> dict:
        """总览：次数合计、按动作分组、最近一次。"""
        with self._connect() as conn:
            total = conn.execute(
                "SELECT COUNT(*) AS n, COALESCE(SUM(count),0) AS reps FROM sessions"
            ).fetchone()
            by_exercise = list(conn.execute(
                """SELECT exercise, display_name, COUNT(*) AS sessions,
                          COALESCE(SUM(count),0) AS reps,
                          ROUND(AVG(mean_score),1) AS avg_score
                   FROM sessions GROUP BY exercise ORDER BY sessions DESC"""
            ))
            latest = conn.execute(
                "SELECT * FROM sessions ORDER BY id DESC LIMIT 1"
            ).fetchone()
        return {
            "sessions": int(total["n"]),
            "reps": int(total["reps"]),
            "by_exercise": by_exercise,
            "latest": latest,
        }


def _num(value) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number else None   # 过滤 NaN
