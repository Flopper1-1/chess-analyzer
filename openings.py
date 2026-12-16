"""Opening book lookup using the lichess chess-openings TSV files."""
import csv
import io
import os
import sys
import chess
import chess.pgn


def resource_path(rel):
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, rel)


def _key(board):
    # position key independent of move counters
    return board.epd()


class OpeningBook:
    def __init__(self, folder=None):
        self.table = {}
        folder = folder or resource_path(os.path.join("assets", "openings"))
        entries = []
        for letter in "abcde":
            path = os.path.join(folder, letter + ".tsv")
            if not os.path.exists(path):
                continue
            with open(path, encoding="utf-8") as f:
                for row in csv.DictReader(f, delimiter="\t"):
                    try:
                        game = chess.pgn.read_game(io.StringIO(row["pgn"]))
                        moves = list(game.mainline_moves())
                    except Exception:
                        continue
                    if not moves:
                        continue
                    entries.append((row["eco"], row["name"], game.board(), moves))
        # Exact terminal positions take strict precedence over prefix positions
        for eco, name, start_b, moves in entries:
            b = start_b.copy()
            for m in moves:
                b.push(m)
            self.table[_key(b)] = (eco, name)
        # Populate intermediate transposition/prefix positions (shortest lines first)
        entries.sort(key=lambda item: len(item[3]))
        for eco, name, start_b, moves in entries:
            parent_name = name.split(":")[0].strip() or name
            b = start_b.copy()
            for m in moves[:-1]:
                b.push(m)
                k = _key(b)
                if k not in self.table:
                    self.table[k] = (eco, parent_name)

    def lookup(self, board):
        """(eco, name) if the position is a known opening position else None."""
        return self.table.get(_key(board))
