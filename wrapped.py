"""Hidden annual game tracker and Christmas Chess Wrapped analytics engine."""
from contextlib import closing
from datetime import datetime
import json
import os
import sqlite3
from typing import Dict, List, Optional

import chess
import chess.pgn

import accuracy as ACC
import analysis as A
import classify as C
import library as LIB
import themes

MOVE_BUCKETS = (
    "brilliant",
    "great",
    "best",
    "excellent",
    "good",
    "book",
    "inaccuracy",
    "mistake",
    "miss",
    "blunder",
)

SYMBOL_TO_BUCKET = {
    "!!": "brilliant",
    "!": "great",
    "+++": "best",
    "++": "excellent",
    "+": "good",
    "/": "book",
    "?!": "inaccuracy",
    "?": "mistake",
    "miss": "miss",
    "??": "blunder",
}

_MONTH_NAMES = (
    "",
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)
_WEEKDAY_NAMES = (
    "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday",
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS wrapped_meta (
    key TEXT PRIMARY KEY,
    value TEXT
);

CREATE TABLE IF NOT EXISTS hidden_games (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    year INTEGER NOT NULL,
    game_key TEXT NOT NULL,
    recorded_at TEXT NOT NULL,
    month INTEGER NOT NULL DEFAULT 1,
    weekday INTEGER NOT NULL DEFAULT 0,
    hour INTEGER NOT NULL DEFAULT 12,
    title TEXT DEFAULT '',
    white TEXT DEFAULT '',
    black TEXT DEFAULT '',
    result TEXT DEFAULT '*',
    user_color TEXT DEFAULT 'white',
    outcome TEXT DEFAULT 'unknown',
    eco TEXT DEFAULT '',
    opening TEXT DEFAULT '',
    moves INTEGER DEFAULT 0,
    total_plies INTEGER DEFAULT 0,
    user_acc REAL,
    user_rating INTEGER,
    counts_json TEXT DEFAULT '{}',
    brilliant_cats_json TEXT DEFAULT '{}',
    worst_blunder_json TEXT DEFAULT '',
    best_move_json TEXT DEFAULT '',
    UNIQUE(year, game_key)
);

CREATE TABLE IF NOT EXISTS past_wraps (
    year INTEGER PRIMARY KEY,
    archived_at TEXT NOT NULL,
    summary_json TEXT NOT NULL
);
"""


def default_wrapped_db_path() -> str:
    """Return path to %APPDATA%\\ChessAnalyzer\\wrapped.db."""
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    folder = os.path.join(base, "ChessAnalyzer")
    os.makedirs(folder, exist_ok=True)
    return os.path.join(folder, "wrapped.db")


def is_wrapped_season(now: Optional[datetime] = None) -> bool:
    """Return True during the Christmas season (December) or active holiday override."""
    dt = now or datetime.now()
    if dt.month == 12:
        return True
    if now is None:
        ev = themes.active_holiday_event(disabled=False)
        if ev in ("christmas", "new_year"):
            return True
    return False


def _empty_counts() -> Dict[str, int]:
    return {k: 0 for k in MOVE_BUCKETS}


def _empty_brilliant_cats() -> Dict[str, int]:
    return {k: 0 for k in C.BRILLIANT_CATEGORIES}


def _format_cp_white_pov(cp: Optional[int]) -> str:
    """Format a White-POV centipawn score into a compact eval string."""
    if cp is None:
        return "0.0"
    val = int(cp)
    if abs(val) >= 9000:
        sign = "+" if val > 0 else "-"
        mate_n = max(1, (10000 - abs(val) + 1) // 2)
        return f"{sign}M{mate_n}" if mate_n < 100 else f"{sign}M"
    return f"{val / 100.0:+.1f}"


def _game_outcome(result: str, user_color: str) -> str:
    res = (result or "*").strip()
    if res == "1-0":
        return "win" if user_color == "white" else "loss"
    if res == "0-1":
        return "win" if user_color == "black" else "loss"
    if res in ("1/2-1/2", "½-½"):
        return "draw"
    return "unknown"


def _resolve_color_for_game(
    white: str,
    black: str,
    settings: Optional[A.Settings] = None,
    explicit_color: Optional[str] = None,
    player_name: str = "",
) -> str:
    if explicit_color in ("white", "black"):
        return explicit_color
    pname = (player_name or (getattr(settings, "player_name", "") if settings else "") or "").strip()
    if pname:
        uc, matched = LIB.resolve_user_color(white, black, pname, "")
        if matched:
            return uc
    side = (getattr(settings, "side", "") if settings else "").strip().lower()
    if side in ("white", "black"):
        return side
    return "white"


def _compute_persona(report: dict) -> dict:
    """Assign a distinctive Chess Persona card based on aggregate yearly stats."""
    games = int(report.get("games_count") or 0)
    if games <= 0:
        return {
            "title": "The Blank Canvas",
            "badge": "❄️",
            "subtitle": "Ready for the next board",
            "accent": "#26c6da",
            "tagline": "Analyze a few games this year to unlock your personalized Chess Persona!",
        }

    counts = report.get("counts") or {}
    total_moves = max(1, int(report.get("total_moves") or 1))
    avg_acc = float(report.get("avg_accuracy") or 0.0)
    bril = int(counts.get("brilliant") or 0)
    great = int(counts.get("great") or 0)
    blund = int(counts.get("blunder") or 0)
    book = int(counts.get("book") or 0)
    avg_moves = float(report.get("total_moves") or 0) / max(1, games)
    bril_rate = (bril * 100.0) / total_moves
    tactic_rate = ((bril + great) * 100.0) / total_moves
    blunder_rate = (blund * 100.0) / total_moves
    book_rate = (book * 100.0) / total_moves
    tod = (report.get("time_of_day") or {}).get("bucket", "")

    if avg_acc >= 88.0 and blunder_rate <= 2.2:
        return {
            "title": "The Silicon Grandmaster",
            "badge": "💎",
            "subtitle": f"{avg_acc:.1f}% precision across {games} game{'s' if games != 1 else ''}",
            "accent": "#26c6da",
            "tagline": "Ice in your veins. You treated every position like an engine tablebase.",
        }
    if bril >= 3 and (tactic_rate >= 4.0 or bril_rate >= 1.2):
        return {
            "title": "The Sacrifice Architect",
            "badge": "⚡",
            "subtitle": f"{bril} Brilliant & {great} Great moves crafted",
            "accent": "#20d6cb",
            "tagline": "Material is merely a suggestion when your attack lands on the king.",
        }
    if blund >= 5 and (bril >= 2 or great >= 4):
        return {
            "title": "The Agent of Chaos",
            "badge": "🎆",
            "subtitle": f"{bril} Brilliant highs · {blund} dramatic blunders",
            "accent": "#f59e0b",
            "tagline": "Pure fireworks on every rank. Nobody left your board bored.",
        }
    if avg_moves >= 44.0:
        return {
            "title": "The Endgame Grinder",
            "badge": "🏰",
            "subtitle": f"Averaging {avg_moves:.0f} moves per battle",
            "accent": "#8b5cf6",
            "tagline": "Patient, relentless, and never resigning before the king marches.",
        }
    if book_rate >= 18.0:
        return {
            "title": "The Opening Theorist",
            "badge": "📖",
            "subtitle": f"{book} book moves mastered in preparation",
            "accent": "#a78bfa",
            "tagline": "You showed up armed with deep prep before move ten even started.",
        }
    if tod == "Night Owl":
        return {
            "title": "The Midnight Tactician",
            "badge": "🌙",
            "subtitle": f"Peak chess hours after dark · {avg_acc:.1f}% avg accuracy",
            "accent": "#60a5fa",
            "tagline": "While the world slept, you hunted tactics under starry skies.",
        }
    if avg_acc >= 79.0:
        return {
            "title": "The Positional Maestro",
            "badge": "♟️",
            "subtitle": f"{avg_acc:.1f}% average accuracy · {report.get('clean_games', 0)} clean games",
            "accent": "#10b981",
            "tagline": "Steady hands, crisp plans, and quiet squeeze victories.",
        }
    return {
        "title": "The Fearless Explorer",
        "badge": "🧭",
        "subtitle": f"{games} games · {total_moves:,} moves played",
        "accent": "#ef4444",
        "tagline": "Always chasing complications, learning from every swing, and coming back sharper.",
    }


def _build_fun_facts(report: dict) -> List[str]:
    games = int(report.get("games_count") or 0)
    if games <= 0:
        return ["Analyze a game with Stockfish to start filling your hidden yearly Wrapped library."]

    facts: List[str] = []
    counts = report.get("counts") or {}
    clean = int(report.get("clean_games") or 0)
    clean_pct = (clean * 100.0) / max(1, games)
    facts.append(
        f"You played {clean} blunder-free game{'s' if clean != 1 else ''} ({clean_pct:.0f}% of your year)."
    )

    w_acc = report.get("white_acc")
    b_acc = report.get("black_acc")
    if w_acc is not None and b_acc is not None:
        if w_acc >= b_acc + 1.0:
            facts.append(f"You thrived with the White pieces ({w_acc:.1f}% vs {b_acc:.1f}% accuracy).")
        elif b_acc >= w_acc + 1.0:
            facts.append(f"Counter-attacking with Black was your superpower ({b_acc:.1f}% vs {w_acc:.1f}% accuracy).")
        else:
            facts.append(f"Remarkably balanced as both colors ({w_acc:.1f}% White / {b_acc:.1f}% Black).")

    sparks = int(counts.get("brilliant") or 0) + int(counts.get("great") or 0)
    if sparks > 0:
        facts.append(f"You unleashed {sparks} unforgettable tactical spark{'s' if sparks != 1 else ''} (!! + !).")

    longest = report.get("longest_game")
    if longest and longest.get("moves"):
        facts.append(f"Your marathon battle lasted {longest['moves']} moves in \"{longest['title']}\".")

    tod = report.get("time_of_day") or {}
    b_day = report.get("busiest_day") or {}
    if b_day.get("name"):
        facts.append(f"{b_day['name']} was your top chess day, mostly as a {tod.get('bucket', 'Daytime')} player.")
    return facts[:4]


class WrappedStore:
    """Manages hidden annual stats tracking, yearly rollover, and archived Past Wraps."""

    def __init__(self, db_path: Optional[str] = None):
        self.db_path = db_path or default_wrapped_db_path()
        with self._conn() as conn:
            with conn:
                conn.executescript(SCHEMA)
                if self._get_meta(conn, "enabled") is None:
                    self._set_meta(conn, "enabled", "1")
                if self._get_meta(conn, "active_year") is None:
                    self._set_meta(conn, "active_year", str(datetime.now().year))
                if self._get_meta(conn, "last_prompted_year") is None:
                    self._set_meta(conn, "last_prompted_year", "0")

    def _conn(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return closing(conn)

    @staticmethod
    def _get_meta(conn: sqlite3.Connection, key: str) -> Optional[str]:
        row = conn.execute("SELECT value FROM wrapped_meta WHERE key = ?", (key,)).fetchone()
        return row["value"] if row is not None else None

    @staticmethod
    def _set_meta(conn: sqlite3.Connection, key: str, value: str) -> None:
        conn.execute(
            "INSERT INTO wrapped_meta (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, str(value)),
        )

    def is_enabled(self) -> bool:
        with self._conn() as conn:
            val = self._get_meta(conn, "enabled")
            return val != "0"

    def set_enabled(self, enabled: bool) -> None:
        with self._conn() as conn:
            with conn:
                self._set_meta(conn, "enabled", "1" if enabled else "0")

    def get_last_prompted_year(self) -> int:
        with self._conn() as conn:
            val = self._get_meta(conn, "last_prompted_year") or "0"
            try:
                return int(val)
            except ValueError:
                return 0

    def set_last_prompted_year(self, year: int) -> None:
        with self._conn() as conn:
            with conn:
                self._set_meta(conn, "last_prompted_year", str(int(year)))

    def ensure_year_rollover(self, now: Optional[datetime] = None) -> List[int]:
        """Archive any prior years in hidden_games into past_wraps and reset hidden_games for the new year."""
        cur_year = (now or datetime.now()).year
        archived_years: List[int] = []
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT DISTINCT year FROM hidden_games WHERE year < ? ORDER BY year ASC",
                (cur_year,),
            ).fetchall()
            old_years = [int(r["year"]) for r in rows]
            for yr in old_years:
                report = self._aggregate_hidden_year(conn, yr)
                if report["games_count"] > 0:
                    report["is_archived"] = True
                    archived_at = (now or datetime.now()).strftime("%Y-%m-%d %H:%M")
                    conn.execute(
                        "INSERT INTO past_wraps (year, archived_at, summary_json) VALUES (?, ?, ?) "
                        "ON CONFLICT(year) DO UPDATE SET archived_at = excluded.archived_at, "
                        "summary_json = excluded.summary_json",
                        (yr, archived_at, json.dumps(report)),
                    )
                    archived_years.append(yr)
            with conn:
                if old_years:
                    conn.execute("DELETE FROM hidden_games WHERE year < ?", (cur_year,))
                self._set_meta(conn, "active_year", str(cur_year))
        return archived_years

    def record_game(
        self,
        game: chess.pgn.Game,
        results: List[A.MoveResult],
        settings: Optional[A.Settings] = None,
        user_color: Optional[str] = None,
        now: Optional[datetime] = None,
        title: Optional[str] = None,
        player_name: str = "",
    ) -> bool:
        """Record an analyzed game into the hidden yearly library if Wrapped is enabled."""
        if not self.is_enabled() or game is None or not results:
            return False

        dt = now or datetime.now()
        self.ensure_year_rollover(now=dt)

        h = game.headers
        white = (h.get("White", "?") or "?").strip()
        black = (h.get("Black", "?") or "?").strip()
        result = (h.get("Result", "*") or "*").strip()
        date_str = (h.get("Date", "") or "").strip()
        game_title = (title or "").strip() or f"{white} vs {black}"

        uc = _resolve_color_for_game(
            white, black, settings=settings, explicit_color=user_color, player_name=player_name
        )
        target_bool = chess.WHITE if uc == "white" else chess.BLACK
        opponent = black if uc == "white" else white

        eco = h.get("ECO", "") or ""
        opening = h.get("Opening", "") or ""
        for r in results:
            if r.opening:
                eco, opening = r.eco, r.opening

        counts = _empty_counts()
        brilliant_cats = _empty_brilliant_cats()
        worst_blunder = None
        worst_key = (-1.0, -1)
        best_moment = None
        best_key = (-1, -1.0)
        user_moves = 0

        for r in results:
            if r.color != target_bool:
                continue
            sym = (r.symbol or "").strip()
            if not r.analysed and not r.book and not sym:
                continue

            if r.book or sym == "/":
                bucket = "book"
            else:
                bucket = SYMBOL_TO_BUCKET.get(sym, "")
            if bucket:
                counts[bucket] += 1
                user_moves += 1
            elif r.analysed:
                user_moves += 1

            move_num = (int(r.ply) + 1) // 2 if r.ply else 1

            if sym == "!!":
                cat = (r.brilliant_type or "").strip().lower()
                if cat not in C.BRILLIANT_CATEGORIES and r.fen_before and r.uci:
                    try:
                        cat = C.brilliant_category(chess.Board(r.fen_before), chess.Move.from_uci(r.uci))
                    except Exception:
                        cat = "knight"
                if cat in brilliant_cats:
                    brilliant_cats[cat] += 1

            if sym == "??":
                eb_m = r.eval_before if (r.eval_before is not None) else None
                ea_m = r.eval_after if (r.eval_after is not None) else None
                if eb_m is not None and not target_bool:
                    eb_m = -eb_m
                if ea_m is not None and not target_bool:
                    ea_m = -ea_m
                cp_drop = max(0, (eb_m - ea_m)) if (eb_m is not None and ea_m is not None) else 0
                loss_val = float(r.loss or 0.0)
                cand_key = (loss_val, cp_drop)
                if cand_key > worst_key:
                    worst_key = cand_key
                    best_uci = (r.pv_uci[0] if getattr(r, "pv_uci", None) else "") or ""
                    worst_blunder = {
                        "san": r.san,
                        "uci": r.uci,
                        "ply": int(r.ply),
                        "move_num": move_num,
                        "color": uc,
                        "fen_before": r.fen_before,
                        "fen_after": r.fen_after,
                        "best_san": r.best_san or (r.pv[0] if getattr(r, "pv", None) else ""),
                        "best_uci": best_uci,
                        "loss": round(loss_val, 1),
                        "eval_before": r.eval_before,
                        "eval_before_text": _format_cp_white_pov(r.eval_before),
                        "eval_after": r.eval_after,
                        "eval_after_text": r.eval_after_text or _format_cp_white_pov(r.eval_after),
                        "cp_drop": int(cp_drop),
                        "game_title": game_title,
                        "opponent": opponent,
                        "date": date_str,
                        "opening": f"{eco} {opening}".strip(),
                    }

            if sym in ("!!", "!"):
                tier = 2 if sym == "!!" else 1
                eb_m = r.eval_before if (r.eval_before is not None) else 0
                ea_m = r.eval_after if (r.eval_after is not None) else 0
                if not target_bool:
                    eb_m, ea_m = -eb_m, -ea_m
                impact = float(max(0, ea_m - eb_m)) + (1000.0 if sym == "!!" else 0.0)
                cand_best = (tier, impact)
                if cand_best > best_key:
                    best_key = cand_best
                    best_moment = {
                        "san": r.san,
                        "uci": r.uci,
                        "ply": int(r.ply),
                        "move_num": move_num,
                        "color": uc,
                        "symbol": sym,
                        "brilliant_type": getattr(r, "brilliant_type", "") or "",
                        "fen_before": r.fen_before,
                        "fen_after": r.fen_after,
                        "eval_after_text": r.eval_after_text or _format_cp_white_pov(r.eval_after),
                        "game_title": game_title,
                        "opponent": opponent,
                        "date": date_str,
                        "opening": f"{eco} {opening}".strip(),
                    }

        summ = ACC.summarize(results)
        u_acc = summ[target_bool]["overall"]
        u_rat = summ[target_bool]["rating"]
        gkey = LIB.game_key(game)
        outcome = _game_outcome(result, uc)
        full_moves = (len(results) + 1) // 2

        with self._conn() as conn:
            with conn:
                conn.execute(
                    """
                    INSERT INTO hidden_games (
                        year, game_key, recorded_at, month, weekday, hour,
                        title, white, black, result, user_color, outcome,
                        eco, opening, moves, total_plies, user_acc, user_rating,
                        counts_json, brilliant_cats_json, worst_blunder_json, best_move_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(year, game_key) DO UPDATE SET
                        recorded_at = excluded.recorded_at,
                        month = excluded.month,
                        weekday = excluded.weekday,
                        hour = excluded.hour,
                        title = excluded.title,
                        white = excluded.white,
                        black = excluded.black,
                        result = excluded.result,
                        user_color = excluded.user_color,
                        outcome = excluded.outcome,
                        eco = excluded.eco,
                        opening = excluded.opening,
                        moves = excluded.moves,
                        total_plies = excluded.total_plies,
                        user_acc = excluded.user_acc,
                        user_rating = excluded.user_rating,
                        counts_json = excluded.counts_json,
                        brilliant_cats_json = excluded.brilliant_cats_json,
                        worst_blunder_json = excluded.worst_blunder_json,
                        best_move_json = excluded.best_move_json
                    """,
                    (
                        dt.year, gkey, dt.strftime("%Y-%m-%d %H:%M"),
                        dt.month, dt.weekday(), dt.hour,
                        game_title, white, black, result, uc, outcome,
                        eco, opening, full_moves, user_moves, u_acc, u_rat,
                        json.dumps(counts),
                        json.dumps(brilliant_cats),
                        json.dumps(worst_blunder) if worst_blunder else "",
                        json.dumps(best_moment) if best_moment else "",
                    ),
                )
        return True

    def list_hidden_games(self, year: Optional[int] = None) -> List[dict]:
        yr = year if year is not None else datetime.now().year
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM hidden_games WHERE year = ? ORDER BY recorded_at DESC, id DESC",
                (int(yr),),
            ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            try:
                d["counts"] = json.loads(d.get("counts_json") or "{}")
            except Exception:
                d["counts"] = _empty_counts()
            try:
                d["brilliant_cats"] = json.loads(d.get("brilliant_cats_json") or "{}")
            except Exception:
                d["brilliant_cats"] = _empty_brilliant_cats()
            out.append(d)
        return out

    def delete_hidden_game(self, row_id: int) -> None:
        with self._conn() as conn:
            with conn:
                conn.execute("DELETE FROM hidden_games WHERE id = ?", (int(row_id),))

    def clear_year(self, year: Optional[int] = None) -> int:
        yr = int(year if year is not None else datetime.now().year)
        with self._conn() as conn:
            with conn:
                cur = conn.execute("DELETE FROM hidden_games WHERE year = ?", (yr,))
                return int(cur.rowcount or 0)

    def import_from_library(
        self,
        lib: LIB.GameLibrary,
        player_name: str = "",
        year: Optional[int] = None,
    ) -> int:
        """Import saved library games matching `year` into the hidden Wrapped tracker."""
        if not self.is_enabled():
            return 0
        target_year = int(year if year is not None else datetime.now().year)
        imported = 0
        rows = lib.list(player_name=player_name)
        for row in rows:
            saved_at = (row.get("saved_at") or "").strip()
            dt = datetime(target_year, datetime.now().month, datetime.now().day, 12, 0)
            if saved_at:
                try:
                    parsed = datetime.strptime(saved_at[:16], "%Y-%m-%d %H:%M")
                    if parsed.year != target_year:
                        continue
                    dt = parsed
                except ValueError:
                    pass
            try:
                game, results = lib.load(row["id"])
            except Exception:
                continue
            if self.record_game(
                game,
                results,
                user_color=row.get("user_color"),
                now=dt,
                title=row.get("title"),
                player_name=player_name,
            ):
                imported += 1
        return imported

    def list_past_wraps(self) -> List[dict]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT year, archived_at, summary_json FROM past_wraps ORDER BY year DESC"
            ).fetchall()
        out = []
        for r in rows:
            try:
                rep = json.loads(r["summary_json"] or "{}")
            except Exception:
                rep = {"year": r["year"], "games_count": 0}
            rep["year"] = int(r["year"])
            rep["archived_at"] = r["archived_at"]
            rep["is_archived"] = True
            out.append(rep)
        return out

    def delete_past_wrap(self, year: int) -> None:
        with self._conn() as conn:
            with conn:
                conn.execute("DELETE FROM past_wraps WHERE year = ?", (int(year),))

    def available_years(self, now: Optional[datetime] = None) -> List[int]:
        cur_year = (now or datetime.now()).year
        years = set()
        with self._conn() as conn:
            if conn.execute("SELECT 1 FROM hidden_games WHERE year = ? LIMIT 1", (cur_year,)).fetchone():
                years.add(cur_year)
            for r in conn.execute("SELECT year FROM past_wraps").fetchall():
                years.add(int(r["year"]))
        if not years:
            years.add(cur_year)
        return sorted(years, reverse=True)

    def _aggregate_hidden_year(self, conn: sqlite3.Connection, year: int) -> dict:
        rows = conn.execute(
            "SELECT * FROM hidden_games WHERE year = ? ORDER BY recorded_at ASC, id ASC",
            (int(year),),
        ).fetchall()

        counts = _empty_counts()
        bril_bd = _empty_brilliant_cats()
        total_moves = 0
        accs: List[float] = []
        white_accs: List[float] = []
        black_accs: List[float] = []
        white_games = 0
        black_games = 0
        wins = 0
        losses = 0
        draws = 0
        peak_rating = None
        best_acc_game = None
        longest_game = None
        worst_blunder = None
        worst_key = (-1.0, -1)
        best_moment = None
        best_key = (-1, -1.0)
        clean_games = 0
        opening_stats: Dict[str, dict] = {}
        month_counts: Dict[int, int] = {}
        weekday_counts: Dict[int, int] = {}
        hour_buckets = {"Morning": 0, "Afternoon": 0, "Evening": 0, "Night Owl": 0}

        for r in rows:
            try:
                gc = json.loads(r["counts_json"] or "{}")
            except Exception:
                gc = {}
            for k in MOVE_BUCKETS:
                v = int(gc.get(k) or 0)
                counts[k] += v
                total_moves += v

            if int(gc.get("blunder") or 0) == 0 and int(r["total_plies"] or 0) > 0:
                clean_games += 1

            try:
                bc = json.loads(r["brilliant_cats_json"] or "{}")
            except Exception:
                bc = {}
            for cat in C.BRILLIANT_CATEGORIES:
                bril_bd[cat] += int(bc.get(cat) or 0)

            uc = (r["user_color"] or "white").lower()
            if uc == "black":
                black_games += 1
            else:
                white_games += 1

            u_acc = r["user_acc"]
            if u_acc is not None:
                val = float(u_acc)
                accs.append(val)
                if uc == "black":
                    black_accs.append(val)
                else:
                    white_accs.append(val)
                if best_acc_game is None or val > best_acc_game["accuracy"]:
                    best_acc_game = {
                        "title": r["title"],
                        "accuracy": round(val, 1),
                        "result": r["result"],
                        "color": uc,
                        "moves": int(r["moves"] or 0),
                    }

            u_rat = r["user_rating"]
            if u_rat is not None:
                ir = int(u_rat)
                if peak_rating is None or ir > peak_rating:
                    peak_rating = ir

            outc = r["outcome"]
            if outc == "win":
                wins += 1
            elif outc == "loss":
                losses += 1
            elif outc == "draw":
                draws += 1

            mv = int(r["moves"] or 0)
            if longest_game is None or mv > longest_game["moves"]:
                longest_game = {
                    "title": r["title"],
                    "moves": mv,
                    "result": r["result"],
                }

            op_name = (r["opening"] or "").strip()
            eco = (r["eco"] or "").strip()
            if op_name:
                label = f"{eco} · {op_name}" if eco else op_name
                st = opening_stats.setdefault(label, {"name": label, "games": 0, "wins": 0, "accs": []})
                st["games"] += 1
                if outc == "win":
                    st["wins"] += 1
                if u_acc is not None:
                    st["accs"].append(float(u_acc))

            wb_raw = (r["worst_blunder_json"] or "").strip()
            if wb_raw:
                try:
                    wb = json.loads(wb_raw)
                    cand = (float(wb.get("loss") or 0.0), int(wb.get("cp_drop") or 0))
                    if cand > worst_key:
                        worst_key = cand
                        worst_blunder = wb
                except Exception:
                    pass

            bm_raw = (r["best_move_json"] or "").strip()
            if bm_raw:
                try:
                    bm = json.loads(bm_raw)
                    tier = 2 if bm.get("symbol") == "!!" else 1
                    eb = bm.get("eval_before") or 0
                    ea = bm.get("eval_after") or 0
                    cand_b = (tier, float(abs(int(ea) - int(eb))) if isinstance(ea, int) and isinstance(eb, int) else 0.0)
                    if cand_b > best_key:
                        best_key = cand_b
                        best_moment = bm
                except Exception:
                    pass

            m_idx = int(r["month"] or 1)
            w_idx = int(r["weekday"] or 0)
            h_idx = int(r["hour"] or 12)
            month_counts[m_idx] = month_counts.get(m_idx, 0) + 1
            weekday_counts[w_idx] = weekday_counts.get(w_idx, 0) + 1
            if 5 <= h_idx < 12:
                hour_buckets["Morning"] += 1
            elif 12 <= h_idx < 17:
                hour_buckets["Afternoon"] += 1
            elif 17 <= h_idx < 22:
                hour_buckets["Evening"] += 1
            else:
                hour_buckets["Night Owl"] += 1

        top_openings = []
        for st in sorted(opening_stats.values(), key=lambda x: (x["games"], x["wins"]), reverse=True)[:3]:
            avg_o = round(sum(st["accs"]) / len(st["accs"]), 1) if st["accs"] else None
            top_openings.append({
                "name": st["name"],
                "games": st["games"],
                "wins": st["wins"],
                "avg_acc": avg_o,
            })

        decisive = wins + losses + draws
        win_rate = round((wins * 100.0) / decisive, 1) if decisive > 0 else None

        bm_name, bm_cnt = ("", 0)
        if month_counts:
            top_m = max(month_counts.items(), key=lambda kv: kv[1])
            bm_name = _MONTH_NAMES[top_m[0]] if 1 <= top_m[0] <= 12 else ""
            bm_cnt = top_m[1]

        bd_name, bd_cnt = ("", 0)
        if weekday_counts:
            top_w = max(weekday_counts.items(), key=lambda kv: kv[1])
            bd_name = _WEEKDAY_NAMES[top_w[0]] if 0 <= top_w[0] <= 6 else ""
            bd_cnt = top_w[1]

        tod_bucket = max(hour_buckets.items(), key=lambda kv: kv[1])[0] if rows else "Daytime"
        fav_color = "White" if white_games >= black_games else "Black"

        report = {
            "year": int(year),
            "is_archived": False,
            "games_count": len(rows),
            "total_moves": total_moves,
            "counts": counts,
            "avg_accuracy": round(sum(accs) / len(accs), 1) if accs else None,
            "best_accuracy_game": best_acc_game,
            "peak_rating": peak_rating,
            "wins": wins,
            "losses": losses,
            "draws": draws,
            "win_rate": win_rate,
            "white_games": white_games,
            "black_games": black_games,
            "white_acc": round(sum(white_accs) / len(white_accs), 1) if white_accs else None,
            "black_acc": round(sum(black_accs) / len(black_accs), 1) if black_accs else None,
            "favorite_color": fav_color,
            "worst_blunder": worst_blunder,
            "best_moment": best_moment,
            "brilliant_breakdown": bril_bd,
            "top_openings": top_openings,
            "clean_games": clean_games,
            "longest_game": longest_game,
            "busiest_month": {"name": bm_name, "games": bm_cnt},
            "busiest_day": {"name": bd_name, "games": bd_cnt},
            "time_of_day": {"bucket": tod_bucket, "breakdown": hour_buckets},
        }
        report["persona"] = _compute_persona(report)
        report["fun_facts"] = _build_fun_facts(report)
        return report

    def build_report(self, year: Optional[int] = None, now: Optional[datetime] = None) -> dict:
        """Return the full Wrapped summary report for `year` (from archive or live hidden library)."""
        dt = now or datetime.now()
        self.ensure_year_rollover(now=dt)
        yr = int(year if year is not None else dt.year)
        with self._conn() as conn:
            arch = conn.execute(
                "SELECT archived_at, summary_json FROM past_wraps WHERE year = ?", (yr,)
            ).fetchone()
            if arch is not None:
                try:
                    rep = json.loads(arch["summary_json"] or "{}")
                    rep["year"] = yr
                    rep["is_archived"] = True
                    rep["archived_at"] = arch["archived_at"]
                    return rep
                except Exception:
                    pass
            return self._aggregate_hidden_year(conn, yr)

    @staticmethod
    def format_share_text(report: dict) -> str:
        yr = report.get("year", datetime.now().year)
        counts = report.get("counts") or {}
        persona = (report.get("persona") or {}).get("title", "")
        acc = report.get("avg_accuracy")
        acc_str = f"{acc:.1f}%" if acc is not None else "–"
        lines = [
            f"Holly's Chess Analyzer — {yr} Chess Wrapped",
            f"Persona: {persona}" if persona else "Persona: Chess Explorer",
            f"Games Analyzed: {report.get('games_count', 0)} | Moves: {report.get('total_moves', 0)} | Avg Accuracy: {acc_str}",
            (
                f"Brilliants (!!): {counts.get('brilliant', 0)} | Greats (!): {counts.get('great', 0)} | "
                f"Best: {counts.get('best', 0)} | Excellent: {counts.get('excellent', 0)} | Good: {counts.get('good', 0)}"
            ),
            (
                f"Inaccuracies: {counts.get('inaccuracy', 0)} | Mistakes: {counts.get('mistake', 0)} | "
                f"Misses: {counts.get('miss', 0)} | Blunders (??): {counts.get('blunder', 0)}"
            ),
        ]
        wb = report.get("worst_blunder")
        if wb:
            lines.append(
                f"Worst Blunder: {wb.get('move_num', '?')}. {wb.get('san', '?')}?? "
                f"(-{wb.get('loss', 0):.1f}% exp pts; Best was {wb.get('best_san') or '?'})"
            )
        return "\n".join(lines)
