"""Human-readable, board-aware chess move explanations."""
from typing import List, Optional, Tuple

import chess

import classify as C
import i18n

PIECE_NAMES = {
    chess.PAWN: "pawn",
    chess.KNIGHT: "knight",
    chess.BISHOP: "bishop",
    chess.ROOK: "rook",
    chess.QUEEN: "queen",
    chess.KING: "king",
}

_CENTER_SQUARES = (chess.D4, chess.E4, chess.D5, chess.E5)
_EXT_CENTER_SQUARES = (chess.C4, chess.C5, chess.D4, chess.E4, chess.D5, chess.E5, chess.F4, chess.F5)
_SLIDER_DIRS = {
    chess.BISHOP: ((-1, -1), (-1, 1), (1, -1), (1, 1)),
    chess.ROOK: ((-1, 0), (1, 0), (0, -1), (0, 1)),
    chess.QUEEN: ((-1, -1), (-1, 1), (1, -1), (1, 1), (-1, 0), (1, 0), (0, -1), (0, 1)),
}


def _mover_cp(white_cp: Optional[int], color: bool) -> Optional[int]:
    if white_cp is None:
        return None
    return int(white_cp) if color == chess.WHITE else -int(white_cp)


def _sq_name(sq: int) -> str:
    return chess.square_name(sq)


def _piece_name(pt: Optional[int]) -> str:
    key = PIECE_NAMES.get(pt, "piece")
    return i18n.tr(f"ex.piece.{key}")


def _fmt_pawns(cp: Optional[int]) -> str:
    if cp is None:
        return ""
    if abs(cp) >= 9000:
        return "Mate" if cp > 0 else "-Mate"
    return f"{cp / 100.0:+.1f}"


def _mat_val(pt: Optional[int]) -> int:
    return C.PIECE_VAL.get(pt, 0) if pt is not None else 0


def _ray_between_clear(board: chess.Board, sq1: int, sq2: int) -> bool:
    between = chess.SquareSet.between(sq1, sq2)
    return not any(board.piece_at(s) is not None for s in between)


def _is_passed_pawn(board: chess.Board, sq: int, color: bool) -> bool:
    pc = board.piece_at(sq)
    if pc is None or pc.piece_type != chess.PAWN or pc.color != color:
        return False
    f0 = chess.square_file(sq)
    r0 = chess.square_rank(sq)
    opp = not color
    for df in (-1, 0, 1):
        nf = f0 + df
        if not (0 <= nf <= 7):
            continue
        rng = range(r0 + 1, 8) if color == chess.WHITE else range(0, r0)
        for nr in rng:
            epc = board.piece_at(chess.square(nf, nr))
            if epc is not None and epc.piece_type == chess.PAWN and epc.color == opp:
                return False
    return True


def _is_protected_passed_pawn(board: chess.Board, sq: int, color: bool) -> bool:
    if not _is_passed_pawn(board, sq, color):
        return False
    f0 = chess.square_file(sq)
    r0 = chess.square_rank(sq)
    def_r = r0 - 1 if color == chess.WHITE else r0 + 1
    if not (0 <= def_r <= 7):
        return False
    for df in (-1, 1):
        nf = f0 + df
        if 0 <= nf <= 7:
            pc = board.piece_at(chess.square(nf, def_r))
            if pc is not None and pc.piece_type == chess.PAWN and pc.color == color:
                return True
    return False


def _count_passed_pawns(board: chess.Board, color: bool) -> Tuple[int, int]:
    total = 0
    protected = 0
    for sq in board.pieces(chess.PAWN, color):
        if _is_passed_pawn(board, sq, color):
            total += 1
            if _is_protected_passed_pawn(board, sq, color):
                protected += 1
    return total, protected


def _has_mate_in_one(board: chess.Board, side: bool) -> bool:
    """True when `side` would have a mate-in-one if it were their turn cleanly."""
    if board.turn == side:
        probe = board
    else:
        if board.is_check():
            return False
        probe = board.copy(stack=False)
        probe.turn = side
    for mv in probe.legal_moves:
        if "#" in probe.san(mv):
            return True
    return False


def _piece_is_trapped(board_after: chess.Board, target_sq: int, mover: bool) -> bool:
    opp = not mover
    victim = board_after.piece_at(target_sq)
    if victim is None or victim.color != opp or victim.piece_type not in (
        chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN
    ):
        return False
    v_val = _mat_val(victim.piece_type)
    attackers = board_after.attackers(mover, target_sq)
    if not attackers:
        return False
    min_att_val = min(_mat_val(board_after.piece_type_at(a)) for a in attackers)
    is_undefended = not board_after.is_attacked_by(opp, target_sq)
    if not (is_undefended or min_att_val < v_val):
        return False

    probe = board_after.copy(stack=False)
    probe.turn = opp
    if probe.is_check():
        return False
    for reply in probe.legal_moves:
        if reply.from_square != target_sq:
            continue
        b_esc = probe.copy(stack=False)
        cap_val = _mat_val(probe.piece_type_at(reply.to_square)) if probe.is_capture(reply) else 0
        b_esc.push(reply)
        if b_esc.is_checkmate():
            return False
        if not b_esc.is_attacked_by(mover, reply.to_square):
            return False
        esc_att_val = min(_mat_val(b_esc.piece_type_at(a)) for a in b_esc.attackers(mover, reply.to_square))
        if (not b_esc.is_attacked_by(opp, reply.to_square) and cap_val >= v_val) or (
            b_esc.is_attacked_by(opp, reply.to_square) and esc_att_val >= v_val and cap_val >= 1
        ):
            return False
    return True


def _is_outpost(board: chess.Board, sq: int, color: bool) -> bool:
    pc = board.piece_at(sq)
    if pc is None or pc.color != color or pc.piece_type not in (chess.KNIGHT, chess.BISHOP):
        return False
    f = chess.square_file(sq)
    r = chess.square_rank(sq)
    if color == chess.WHITE and r not in (4, 5):
        return False
    if color == chess.BLACK and r not in (2, 3):
        return False
    def_r = r - 1 if color == chess.WHITE else r + 1
    pawn_def = any(
        0 <= f + df <= 7
        and board.piece_at(chess.square(f + df, def_r)) == chess.Piece(chess.PAWN, color)
        for df in (-1, 1)
    )
    if not pawn_def:
        return False
    opp = not color
    ahead_rng = range(r + 1, 8) if color == chess.WHITE else range(0, r)
    for df in (-1, 1):
        nf = f + df
        if not (0 <= nf <= 7):
            continue
        for nr in ahead_rng:
            epc = board.piece_at(chess.square(nf, nr))
            if epc is not None and epc.piece_type == chess.PAWN and epc.color == opp:
                return False
    return True


def _connected_rooks_on_backrank(board: chess.Board, color: bool) -> bool:
    back_r = 0 if color == chess.WHITE else 7
    rooks = [sq for sq in board.pieces(chess.ROOK, color) if chess.square_rank(sq) == back_r]
    if len(rooks) < 2:
        return False
    return _ray_between_clear(board, rooks[0], rooks[1])


def _is_battery_pair(board: chess.Board, color: bool) -> int:
    """Count aligned Q+B or Q+R battery pairs with clear squares between."""
    queens = list(board.pieces(chess.QUEEN, color))
    if not queens:
        return 0
    cnt = 0
    q_sq = queens[0]
    qf, qr = chess.square_file(q_sq), chess.square_rank(q_sq)
    for b_sq in board.pieces(chess.BISHOP, color):
        bf, br = chess.square_file(b_sq), chess.square_rank(b_sq)
        if abs(qf - bf) == abs(qr - br) and _ray_between_clear(board, q_sq, b_sq):
            cnt += 1
    for r_sq in board.pieces(chess.ROOK, color):
        rf, rr = chess.square_file(r_sq), chess.square_rank(r_sq)
        if (qf == rf or qr == rr) and _ray_between_clear(board, q_sq, r_sq):
            cnt += 1
    return cnt


def _doubled_rooks_count(board: chess.Board, color: bool) -> int:
    rooks = list(board.pieces(chess.ROOK, color))
    if len(rooks) < 2:
        return 0
    r1, r2 = rooks[0], rooks[1]
    if (
        chess.square_file(r1) == chess.square_file(r2)
        or chess.square_rank(r1) == chess.square_rank(r2)
    ) and _ray_between_clear(board, r1, r2):
        back_r = 0 if color == chess.WHITE else 7
        if chess.square_rank(r1) == back_r and chess.square_rank(r2) == back_r and board.fullmove_number <= 16:
            return 0
        return 1
    return 0


def _fork_target_squares(board_after: chess.Board, sq: int, mover: bool) -> List[Tuple[int, int]]:
    """Return prioritized [(tsq, piece_type), ...] for valuable/undefended enemy pieces attacked from `sq`."""
    attacker = board_after.piece_at(sq)
    if attacker is None or attacker.color != mover:
        return []
    opp = not mover
    att_val = C.PIECE_VAL.get(attacker.piece_type, 0)
    targets = []
    for tsq in board_after.attacks(sq):
        pc = board_after.piece_at(tsq)
        if pc is None or pc.color != opp:
            continue
        tval = C.PIECE_VAL.get(pc.piece_type, 0)
        is_king = pc.piece_type == chess.KING
        undefended = not board_after.is_attacked_by(opp, tsq)
        if is_king or (tval >= 5 and (att_val < tval or undefended or attacker.piece_type == chess.KNIGHT)) or (
            tval >= 3 and (undefended or attacker.piece_type == chess.PAWN)
        ):
            prio = 100 if is_king else tval * 10 + (1 if undefended else 0)
            targets.append((prio, tsq, pc.piece_type))
    if len(targets) < 2:
        return []
    targets.sort(reverse=True)
    return [(tsq, pt) for _prio, tsq, pt in targets]


def _find_fork(board_after: chess.Board, sq: int, mover: bool) -> Optional[Tuple[str, str]]:
    """Return top two enemy piece names forked from `sq`, or None."""
    targets = _fork_target_squares(board_after, sq, mover)
    if len(targets) < 2:
        return None
    return _piece_name(targets[0][1]), _piece_name(targets[1][1])


def _find_pin_or_skewer_info(
    board_after: chess.Board, sq: int, mover: bool
) -> Optional[Tuple[str, str, int, int]]:
    """Inspect sliding rays from `sq`: return (kind, phrase, first_sq, second_sq) or None."""
    pc = board_after.piece_at(sq)
    if pc is None or pc.color != mover or pc.piece_type not in _SLIDER_DIRS:
        return None
    opp = not mover
    f0, r0 = chess.square_file(sq), chess.square_rank(sq)
    best_item = None
    best_prio = -1
    for df, dr in _SLIDER_DIRS[pc.piece_type]:
        f, r = f0 + df, r0 + dr
        first_sq = None
        first_pc = None
        while 0 <= f <= 7 and 0 <= r <= 7:
            cur_sq = chess.square(f, r)
            cur_pc = board_after.piece_at(cur_sq)
            if cur_pc is not None:
                first_sq = cur_sq
                first_pc = cur_pc
                break
            f += df
            r += dr
        if first_pc is None or first_pc.color != opp:
            continue
        f += df
        r += dr
        second_sq = None
        second_pc = None
        while 0 <= f <= 7 and 0 <= r <= 7:
            cur_sq = chess.square(f, r)
            cur_pc = board_after.piece_at(cur_sq)
            if cur_pc is not None:
                second_sq = cur_sq
                second_pc = cur_pc
                break
            f += df
            r += dr
        if second_pc is None or second_pc.color != opp:
            continue

        v1 = C.PIECE_VAL.get(first_pc.piece_type, 0)
        v2 = C.PIECE_VAL.get(second_pc.piece_type, 0)
        n1 = _piece_name(first_pc.piece_type)
        n2 = _piece_name(second_pc.piece_type)
        s1 = _sq_name(first_sq)
        s2 = _sq_name(second_sq)

        # Absolute pin (only highlight if front piece is minor/major >= 3, or undefended)
        if first_pc.piece_type != chess.KING and second_pc.piece_type == chess.KING and v1 >= 3:
            prio = 90 + v1
            if prio > best_prio:
                best_prio = prio
                best_item = ("abs_pin", i18n.tr("ex.pin_abs", n1=n1, s1=s1), first_sq, second_sq)
        # Relative pin (front piece >= 3 pinned to more valuable piece behind)
        elif first_pc.piece_type != chess.KING and v1 >= 3 and v2 > v1:
            prio = 70 + v2
            if prio > best_prio:
                best_prio = prio
                best_item = ("pin", i18n.tr("ex.pin_rel", n1=n1, s1=s1, n2=n2, s2=s2), first_sq, second_sq)
        # Skewer
        elif first_pc.piece_type == chess.KING and (
            v2 >= 5 or (v2 >= 3 and not board_after.is_attacked_by(opp, second_sq))
        ):
            prio = 95 + v2
            if prio > best_prio:
                best_prio = prio
                best_item = ("skewer_king", i18n.tr("ex.skewer_king", s1=s1, n2=n2, s2=s2), first_sq, second_sq)
        elif v1 >= 5 and v1 > v2 and v2 >= 3:
            prio = 75 + v1
            if prio > best_prio:
                best_prio = prio
                best_item = ("skewer", i18n.tr("ex.skewer_piece", n1=n1, s1=s1, n2=n2, s2=s2), first_sq, second_sq)
    return best_item


def _find_pin_or_skewer_detail(board_after: chess.Board, sq: int, mover: bool) -> Optional[Tuple[str, str]]:
    """Inspect sliding rays from `sq`: return (kind, phrase) for absolute pin, relative pin, or skewer."""
    info = _find_pin_or_skewer_info(board_after, sq, mover)
    return (info[0], info[1]) if info is not None else None


def _find_discovered_attack(
    board_before: chess.Board, move: chess.Move, board_after: chess.Board
) -> Optional[Tuple[int, int]]:
    """Return `(target_pt, target_sq)` if vacating `move.from_square` uncovered a friendly slider attack."""
    mover = board_before.turn
    opp = not mover
    best = None
    best_val = 0
    for s_sq in chess.SQUARES:
        if s_sq == move.to_square:
            continue
        spc = board_after.piece_at(s_sq)
        if spc is None or spc.color != mover or spc.piece_type not in (chess.BISHOP, chess.ROOK, chess.QUEEN):
            continue
        before_att = board_before.attacks(s_sq)
        after_att = board_after.attacks(s_sq)
        s_val = C.PIECE_VAL.get(spc.piece_type, 0)
        for t_sq in after_att & ~before_att:
            if move.from_square not in chess.SquareSet.between(s_sq, t_sq):
                continue
            tpc = board_after.piece_at(t_sq)
            if tpc is None or tpc.color != opp or tpc.piece_type in (chess.PAWN, chess.KING):
                continue
            t_val = C.PIECE_VAL.get(tpc.piece_type, 0)
            undefended = not board_after.is_attacked_by(opp, t_sq)
            if t_val >= 3 and (undefended or t_val > s_val):
                score = t_val * 10 + (4 if undefended else 0)
                if score > best_val:
                    best_val = score
                    best = (tpc.piece_type, t_sq)
    return best


def _find_newly_trapped_piece(
    board_before: chess.Board, board_after: chess.Board, mover: bool
) -> Optional[Tuple[int, int]]:
    opp = not mover
    best = None
    best_val = 0
    for sq, pc in board_after.piece_map().items():
        if pc.color != opp or pc.piece_type not in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN):
            continue
        if _piece_is_trapped(board_after, sq, mover) and not _piece_is_trapped(board_before, sq, mover):
            val = C.PIECE_VAL.get(pc.piece_type, 0)
            if val > best_val:
                best_val = val
                best = (pc.piece_type, sq)
    return best


def _find_removed_defender_target(
    board_before: chess.Board, move: chess.Move, board_after: chess.Board
) -> Optional[Tuple[int, int]]:
    """When `move` captures an enemy defender, return `(other_pt, other_sq)` left undefended and attacked."""
    if not board_before.is_capture(move) or board_before.is_en_passant(move):
        return None
    mover = board_before.turn
    opp = not mover
    cap_sq = move.to_square
    victim = board_before.piece_at(cap_sq)
    if victim is None or victim.color != opp:
        return None
    defended_before = board_before.attacks(cap_sq)
    best = None
    best_val = 0
    for other_sq in defended_before:
        if other_sq == cap_sq:
            continue
        opc = board_after.piece_at(other_sq)
        if opc is None or opc.color != opp or opc.piece_type in (chess.PAWN, chess.KING):
            continue
        oval = C.PIECE_VAL.get(opc.piece_type, 0)
        if oval >= 3 and board_after.is_attacked_by(mover, other_sq) and not board_after.is_attacked_by(opp, other_sq):
            if oval > best_val:
                best_val = oval
                best = (opc.piece_type, other_sq)
    return best


def _find_hanging_pieces(board_after: chess.Board, side: bool) -> List[Tuple[int, int]]:
    """Return [(piece_type, sq), ...] of `side` pieces that can be profitably captured on `board_after`."""
    opp = not side
    if board_after.turn != opp:
        return []
    found = {}
    for mv in board_after.legal_moves:
        if not board_after.is_capture(mv):
            continue
        victim = board_after.piece_at(mv.to_square)
        attacker = board_after.piece_at(mv.from_square)
        if victim is None or attacker is None or victim.color != side:
            continue
        v_val = C.PIECE_VAL.get(victim.piece_type, 0)
        a_val = C.PIECE_VAL.get(attacker.piece_type, 0)
        if v_val < 3:
            continue
        undefended = not board_after.is_attacked_by(side, mv.to_square)
        if undefended or a_val < v_val:
            prev = found.get(mv.to_square)
            if prev is None or v_val > C.PIECE_VAL.get(prev, 0):
                found[mv.to_square] = victim.piece_type
    out = [(pt, sq) for sq, pt in found.items()]
    out.sort(key=lambda item: C.PIECE_VAL.get(item[0], 0), reverse=True)
    return out


def _newly_attacked_target(
    board_before: chess.Board, move: chess.Move, board_after: chess.Board
) -> Optional[Tuple[int, int]]:
    mover = board_before.turn
    opp = not mover
    moved = board_before.piece_at(move.from_square)
    moved_val = C.PIECE_VAL.get(moved.piece_type, 0) if moved else 0
    best = None
    best_prio = -1
    for tsq in board_after.attacks(move.to_square):
        pc = board_after.piece_at(tsq)
        if pc is None or pc.color != opp or pc.piece_type in (chess.PAWN, chess.KING):
            continue
        tval = C.PIECE_VAL.get(pc.piece_type, 0)
        undefended = not board_after.is_attacked_by(opp, tsq)
        if tval > moved_val or undefended or moved_val == 1:
            prio = tval * 10 + (3 if undefended else 0)
            if prio > best_prio:
                best_prio = prio
                best = (pc.piece_type, tsq)
    return best


def _newly_defended_piece(
    board_before: chess.Board, move: chess.Move, board_after: chess.Board
) -> Optional[Tuple[int, int]]:
    mover = board_before.turn
    opp = not mover
    best = None
    best_val = 0
    for sq, pc in board_before.piece_map().items():
        if sq == move.from_square or pc.color != mover:
            continue
        val = C.PIECE_VAL.get(pc.piece_type, 0)
        if val < 3 or not board_before.is_attacked_by(opp, sq):
            continue
        def_b = len(board_before.attackers(mover, sq))
        def_a = len(board_after.attackers(mover, sq))
        if def_b == 0 and def_a >= 1 and sq in board_after.attacks(move.to_square):
            if val > best_val:
                best_val = val
                best = (pc.piece_type, sq)
    return best


def _file_pawn_status(board: chess.Board, file_idx: int, mover: bool) -> str:
    """Return 'open', 'semi_open', or 'closed' for `file_idx` from `mover` POV."""
    own_p = False
    opp_p = False
    for r in range(8):
        pc = board.piece_at(chess.square(file_idx, r))
        if pc is not None and pc.piece_type == chess.PAWN:
            if pc.color == mover:
                own_p = True
            else:
                opp_p = True
    if not own_p and not opp_p:
        return "open"
    if not own_p and opp_p:
        return "semi_open"
    return "closed"


def _checkmate_flavor(board_after: chess.Board, move: chess.Move, mover: bool) -> str:
    opp = not mover
    opp_king = board_after.king(opp)
    moved_pt = board_after.piece_type_at(move.to_square)
    if opp_king is not None:
        kf, kr = chess.square_file(opp_king), chess.square_rank(opp_king)
        if moved_pt == chess.KNIGHT:
            # Smothered mate: all king-adjacent squares occupied by opponent's own pieces
            adj_own = 0
            adj_tot = 0
            for df in (-1, 0, 1):
                for dr in (-1, 0, 1):
                    if df == 0 and dr == 0:
                        continue
                    nf, nr = kf + df, kr + dr
                    if 0 <= nf <= 7 and 0 <= nr <= 7:
                        adj_tot += 1
                        apc = board_after.piece_at(chess.square(nf, nr))
                        if apc is not None and apc.color == opp:
                            adj_own += 1
            if adj_tot > 0 and adj_own == adj_tot:
                return i18n.tr("ex.mate.smothered")
        back_r = 7 if mover == chess.WHITE else 0
        front_r = 6 if mover == chess.WHITE else 1
        if kr == back_r and moved_pt in (chess.ROOK, chess.QUEEN) and chess.square_rank(move.to_square) == back_r:
            blocked = sum(
                1 for df in (-1, 0, 1)
                if 0 <= kf + df <= 7
                and board_after.piece_at(chess.square(kf + df, front_r)) is not None
                and board_after.piece_at(chess.square(kf + df, front_r)).color == opp
            )
            if blocked >= 2:
                return i18n.tr("ex.mate.backrank")
    return i18n.tr("ex.mate.plain")


def _move_motif_phrase(board_before: chess.Board, move: chess.Move, board_after: chess.Board) -> str:
    """Return a concise, insightful verb phrase describing what `move` achieves on the board."""
    mover = board_before.turn
    opp = not mover
    moved_pc = board_before.piece_at(move.from_square)
    moved_pt = moved_pc.piece_type if moved_pc else chess.PAWN
    moved_val = C.PIECE_VAL.get(moved_pt, 0)
    to_s = _sq_name(move.to_square)
    to_f = chess.square_file(move.to_square)
    to_r = chess.square_rank(move.to_square)
    file_letter = chess.FILE_NAMES[to_f]
    gives_check = board_after.is_check()

    if board_after.is_checkmate():
        return _checkmate_flavor(board_after, move, mover)

    if move.promotion:
        promo_name = _piece_name(move.promotion)
        fork = _find_fork(board_after, move.to_square, mover)
        if fork:
            return i18n.tr("ex.promo.fork", pname=promo_name, t1=fork[0], t2=fork[1])
        base = i18n.tr("ex.promo.plain", pname=promo_name)
        return i18n.tr("ex.with_check", phrase=base) if gives_check else base

    if board_before.is_castling(move):
        if board_before.is_kingside_castling(move):
            return i18n.tr("ex.motif.castle_k")
        return i18n.tr("ex.motif.castle_q")

    # Double check
    if gives_check and len(board_after.checkers()) >= 2:
        return i18n.tr("ex.motif.double_check", piece=_piece_name(moved_pt), sq=to_s)

    # Tactical fork
    fork = _find_fork(board_after, move.to_square, mover)
    if fork:
        t1, t2 = fork
        phrase = i18n.tr("ex.motif.fork", t1=t1, t2=t2)
        if gives_check and _piece_name(chess.KING) not in (t1, t2):
            return i18n.tr("ex.with_check", phrase=phrase)
        return phrase

    # Discovered check
    if gives_check and board_after.king(opp) not in board_after.attacks(move.to_square):
        if board_before.is_capture(move):
            victim = board_before.piece_at(move.to_square)
            v_name = _piece_name(victim.piece_type if victim else chess.PAWN)
            return i18n.tr("ex.motif.disc_cap", vname=v_name, sq=to_s)
        target = _newly_attacked_target(board_before, move, board_after)
        if target:
            return i18n.tr("ex.motif.disc_att", piece=_piece_name(target[0]), sq=_sq_name(target[1]))
        return i18n.tr("ex.motif.disc_chk", piece=_piece_name(moved_pt), sq=to_s)

    # Captures (including removing defender, simplifying trades, pawn structure damage)
    if board_before.is_capture(move):
        if board_before.is_en_passant(move):
            phrase = i18n.tr("ex.motif.ep", sq=to_s)
        else:
            victim = board_before.piece_at(move.to_square)
            v_pt = victim.piece_type if victim else chess.PAWN
            v_val = C.PIECE_VAL.get(v_pt, 0)
            v_name = _piece_name(v_pt)
            rem_def = _find_removed_defender_target(board_before, move, board_after)
            if rem_def and not gives_check:
                phrase = i18n.tr(
                    "ex.motif.rem_def",
                    vname=v_name, sq=to_s, tname=_piece_name(rem_def[0]), tsq=_sq_name(rem_def[1]),
                )
            elif v_val >= 3 and not board_before.is_attacked_by(opp, move.to_square):
                phrase = i18n.tr("ex.motif.win_free", vname=v_name, sq=to_s)
            elif v_pt == chess.ROOK and moved_pt in (chess.KNIGHT, chess.BISHOP):
                phrase = i18n.tr("ex.motif.win_exch", sq=to_s)
            elif v_val > moved_val and moved_val >= 1:
                phrase = i18n.tr("ex.motif.win_piece", vname=v_name, sq=to_s)
            elif v_val == moved_val and v_val >= 3:
                mat_lead = C.material(board_before, mover) - C.material(board_before, opp)
                if mat_lead >= 3:
                    phrase = i18n.tr("ex.motif.trade_ahead", vname=v_name, sq=to_s)
                else:
                    phrase = i18n.tr("ex.motif.trade", vname=v_name, sq=to_s)
            else:
                pp_b, _ = _count_passed_pawns(board_before, mover)
                pp_a, _ = _count_passed_pawns(board_after, mover)
                if pp_a > pp_b:
                    phrase = i18n.tr("ex.motif.cap_passed", vname=v_name, sq=to_s)
                else:
                    phrase = i18n.tr("ex.motif.capture", vname=v_name, sq=to_s)
        return i18n.tr("ex.with_check", phrase=phrase) if gives_check else phrase

    # Skewer or Pin created by moved slider
    pin_skewer = _find_pin_or_skewer_detail(board_after, move.to_square, mover)
    if pin_skewer:
        kind, ps_phrase = pin_skewer
        if gives_check and kind != "skewer_king":
            return i18n.tr("ex.with_check", phrase=ps_phrase)
        return ps_phrase

    def _maybe_chk(p: str) -> str:
        return i18n.tr("ex.with_check", phrase=p) if gives_check else p

    # Discovered attack (non-check)
    disc = _find_discovered_attack(board_before, move, board_after)
    if disc:
        return _maybe_chk(i18n.tr("ex.motif.disc_attack", tname=_piece_name(disc[0]), tsq=_sq_name(disc[1])))

    # Trapped piece
    trapped = _find_newly_trapped_piece(board_before, board_after, mover)
    if trapped:
        return _maybe_chk(i18n.tr("ex.motif.traps", tname=_piece_name(trapped[0]), tsq=_sq_name(trapped[1])))

    # Evading an attack on our piece
    if (
        moved_val >= 3
        and board_before.is_attacked_by(opp, move.from_square)
        and not board_after.is_attacked_by(opp, move.to_square)
        and not gives_check
    ):
        return i18n.tr("ex.motif.evades", piece=_piece_name(moved_pt), sq=to_s)

    # Pawn kick with tempo vs generic piece attack
    target = _newly_attacked_target(board_before, move, board_after)
    if target and not gives_check:
        t_pt, t_sq = target
        if moved_pt == chess.PAWN:
            return i18n.tr("ex.motif.kicks", tname=_piece_name(t_pt), tsq=_sq_name(t_sq))
        if _has_mate_in_one(board_after, mover) and not _has_mate_in_one(board_before, mover):
            return i18n.tr("ex.motif.att_mate", tname=_piece_name(t_pt), tsq=_sq_name(t_sq))
        return i18n.tr("ex.motif.attacks", tname=_piece_name(t_pt), tsq=_sq_name(t_sq))

    # Direct mate-in-1 threat
    if not gives_check and _has_mate_in_one(board_after, mover) and not _has_mate_in_one(board_before, mover):
        return i18n.tr("ex.motif.mate_threat", piece=_piece_name(moved_pt), sq=to_s)

    # Defending an undefended friendly piece
    defended = _newly_defended_piece(board_before, move, board_after)
    if defended and not gives_check:
        return i18n.tr("ex.motif.defends", tname=_piece_name(defended[0]), tsq=_sq_name(defended[1]))

    # Outpost (Knight or Bishop)
    if _is_outpost(board_after, move.to_square, mover):
        return _maybe_chk(i18n.tr("ex.motif.outpost", piece=_piece_name(moved_pt), sq=to_s))

    # Rook strategic & endgame motifs
    if moved_pt == chess.ROOK:
        seventh_r = 6 if mover == chess.WHITE else 1
        if to_r == seventh_r and chess.square_rank(move.from_square) != seventh_r:
            other_7th = any(
                s != move.to_square and chess.square_rank(s) == seventh_r
                for s in board_after.pieces(chess.ROOK, mover)
            )
            if other_7th:
                return _maybe_chk(i18n.tr("ex.motif.rook_7th_dbl", sq=to_s))
            return _maybe_chk(i18n.tr("ex.motif.rook_7th", sq=to_s))
        for p_sq in board_after.pieces(chess.PAWN, mover):
            if chess.square_file(p_sq) == to_f and _is_passed_pawn(board_after, p_sq, mover):
                pr = chess.square_rank(p_sq)
                if ((mover == chess.WHITE and to_r < pr) or (mover == chess.BLACK and to_r > pr)) and _ray_between_clear(board_after, move.to_square, p_sq):
                    return _maybe_chk(i18n.tr("ex.motif.rook_behind_pp", file=file_letter))
        if _doubled_rooks_count(board_after, mover) > _doubled_rooks_count(board_before, mover):
            if any(s != move.to_square and chess.square_file(s) == to_f for s in board_after.pieces(chess.ROOK, mover)):
                return _maybe_chk(i18n.tr("ex.motif.rook_dbl_file", file=file_letter))
            return _maybe_chk(i18n.tr("ex.motif.rook_dbl_rank", rank=to_r + 1))
        f_stat = _file_pawn_status(board_after, to_f, mover)
        if f_stat == "open" and chess.square_file(move.from_square) != to_f:
            return _maybe_chk(i18n.tr("ex.motif.rook_open", file=file_letter))
        if f_stat == "semi_open" and chess.square_file(move.from_square) != to_f:
            return _maybe_chk(i18n.tr("ex.motif.rook_semi", file=file_letter))

    if gives_check:
        return i18n.tr("ex.motif.gives_check", sq=to_s)

    # Battery formation (Q+B or Q+R)
    if moved_pt in (chess.QUEEN, chess.BISHOP, chess.ROOK):
        if _is_battery_pair(board_after, mover) > _is_battery_pair(board_before, mover):
            return i18n.tr("ex.motif.battery", piece=_piece_name(moved_pt), sq=to_s)

    # Fianchetto & piece development / connecting rooks
    home_rank = 0 if mover == chess.WHITE else 7
    fian_sqs = (chess.B2, chess.G2) if mover == chess.WHITE else (chess.B7, chess.G7)
    if moved_pt == chess.BISHOP and chess.square_rank(move.from_square) == home_rank and move.to_square in fian_sqs:
        return i18n.tr("ex.motif.fianchetto", sq=to_s)

    connected_now = (
        board_before.fullmove_number <= 22
        and _connected_rooks_on_backrank(board_after, mover)
        and not _connected_rooks_on_backrank(board_before, mover)
    )
    if moved_pt in (chess.KNIGHT, chess.BISHOP):
        if chess.square_rank(move.from_square) == home_rank and to_r != home_rank:
            if connected_now:
                return i18n.tr("ex.motif.dev_conn", piece=_piece_name(moved_pt), sq=to_s)
            return i18n.tr("ex.motif.develops", piece=_piece_name(moved_pt), sq=to_s)
    if connected_now and moved_pt == chess.QUEEN:
        return i18n.tr("ex.motif.queen_conn", sq=to_s)

    # Passed pawn & central pawn pushes
    if moved_pt == chess.PAWN:
        if _is_passed_pawn(board_after, move.to_square, mover):
            penult_r = 6 if mover == chess.WHITE else 1
            if to_r == penult_r:
                return i18n.tr("ex.motif.pp_7th", file=file_letter, sq=to_s)
            return i18n.tr("ex.motif.pp_adv", file=file_letter, sq=to_s)
        if move.to_square in _EXT_CENTER_SQUARES and board_before.fullmove_number <= 14:
            return i18n.tr("ex.motif.center", sq=to_s)
        return i18n.tr("ex.motif.pawn_adv", sq=to_s)

    # Endgame king opposition & centralization
    if moved_pt == chess.KING:
        non_pk = sum(
            1 for p in board_after.piece_map().values()
            if p.piece_type not in (chess.PAWN, chess.KING)
        )
        if non_pk <= 2:
            opp_k = board_after.king(opp)
            if opp_k is not None:
                okf, okr = chess.square_file(opp_k), chess.square_rank(opp_k)
                if (to_f == okf and abs(to_r - okr) == 2) or (to_r == okr and abs(to_f - okf) == 2):
                    return i18n.tr("ex.motif.king_opp", sq=to_s)
            dist_b = abs(chess.square_file(move.from_square) - 3.5) + abs(chess.square_rank(move.from_square) - 3.5)
            dist_a = abs(to_f - 3.5) + abs(to_r - 3.5)
            if dist_a < dist_b:
                return i18n.tr("ex.motif.king_center", sq=to_s)
        return i18n.tr("ex.motif.king_step", sq=to_s)

    return i18n.tr("ex.motif.places", piece=_piece_name(moved_pt), sq=to_s)


def _parse_move(board: chess.Board, uci: str = "", san: str = "") -> Optional[chess.Move]:
    if uci:
        try:
            mv = chess.Move.from_uci(uci.strip())
            if mv in board.legal_moves:
                return mv
        except Exception:
            pass
    if san:
        try:
            return board.parse_san(san.strip())
        except Exception:
            pass
    return None


def _best_move_clause(board_before: chess.Board, best_san: str, best_uci: str) -> str:
    mv_best = _parse_move(board_before, best_uci, best_san)
    if mv_best is None:
        return i18n.tr("ex.best.simple", san=best_san) if best_san else ""
    san_b = best_san or board_before.san(mv_best)
    b_best = board_before.copy()
    b_best.push(mv_best)
    hint = _move_motif_phrase(board_before, mv_best, b_best)
    return i18n.tr("ex.best.detail", san=san_b, hint=hint)


def _refutation_clause(board_after: chess.Board, after_pv_uci: Optional[List[str]]) -> str:
    """Explain the concrete opponent refutation across up to 3 plies of `after_pv_uci`."""
    if not after_pv_uci:
        return ""
    opp = board_after.turn
    mover = not opp
    ref_mv = _parse_move(board_after, after_pv_uci[0])
    if ref_mv is None:
        return ""
    ref_san = board_after.san(ref_mv)
    b_ref = board_after.copy()
    b_ref.push(ref_mv)

    if b_ref.is_checkmate():
        return i18n.tr("ex.ref.mate", san=ref_san)
    if ref_mv.promotion:
        return i18n.tr("ex.ref.promo", san=ref_san)
    if board_after.is_capture(ref_mv):
        v = board_after.piece_at(ref_mv.to_square)
        if v and C.PIECE_VAL.get(v.piece_type, 0) >= 3:
            v_val = C.PIECE_VAL.get(v.piece_type, 0)
            a_pt = board_after.piece_type_at(ref_mv.from_square)
            a_val = C.PIECE_VAL.get(a_pt, 0)
            if v.piece_type == chess.ROOK and a_pt in (chess.KNIGHT, chess.BISHOP):
                return i18n.tr("ex.ref.exch", san=ref_san)
            if not board_after.is_attacked_by(mover, ref_mv.to_square) or a_val < v_val:
                return i18n.tr("ex.ref.win_piece", san=ref_san, piece=_piece_name(v.piece_type))

    fork = _find_fork(b_ref, ref_mv.to_square, opp)
    if fork:
        return i18n.tr("ex.ref.fork", san=ref_san, t1=fork[0], t2=fork[1])

    pin_skewer = _find_pin_or_skewer_detail(b_ref, ref_mv.to_square, opp)
    if pin_skewer:
        return i18n.tr("ex.ref.pin", san=ref_san, phrase=pin_skewer[1])

    trapped = _find_newly_trapped_piece(board_after, b_ref, opp)
    if trapped:
        return i18n.tr("ex.ref.trap", san=ref_san, piece=_piece_name(trapped[0]), sq=_sq_name(trapped[1]))

    # Look 2 plies deeper (mover reply -> opponent follow-up) for forced tactical gain or mate
    if len(after_pv_uci) >= 3:
        mv2 = _parse_move(b_ref, after_pv_uci[1])
        if mv2 is not None:
            san2 = b_ref.san(mv2)
            b2 = b_ref.copy()
            b2.push(mv2)
            mv3 = _parse_move(b2, after_pv_uci[2])
            if mv3 is not None:
                san3 = b2.san(mv3)
                b3 = b2.copy()
                b3.push(mv3)
                if b3.is_checkmate():
                    return i18n.tr("ex.ref.mate3", s1=ref_san, s2=san2, s3=san3)
                if b2.is_capture(mv3):
                    v3 = b2.piece_at(mv3.to_square)
                    a3_val = C.PIECE_VAL.get(b2.piece_type_at(mv3.from_square), 0)
                    v3_val = C.PIECE_VAL.get(v3.piece_type, 0) if v3 else 0
                    if v3 and v3.color == mover and v3_val >= 3 and (not b2.is_attacked_by(mover, mv3.to_square) or a3_val < v3_val):
                        return i18n.tr("ex.ref.win3", s1=ref_san, s3=san3, piece=_piece_name(v3.piece_type))

    if b_ref.is_check():
        return i18n.tr("ex.ref.check", san=ref_san)
    return i18n.tr("ex.ref.init", san=ref_san)


def _pick_key(seed_text: str, keys: Tuple[str, ...]) -> str:
    """Deterministically rotate coach commentary templates while staying stable per position+move."""
    if not keys:
        return ""
    acc = sum((idx + 1) * ord(ch) for idx, ch in enumerate(seed_text))
    return keys[acc % len(keys)]


def explain_move(
    fen_before: str,
    move_uci: str,
    symbol: str,
    eval_before: Optional[int] = None,
    eval_after: Optional[int] = None,
    best_san: str = "",
    best_uci: str = "",
    pv_san: Optional[List[str]] = None,
    pv_uci: Optional[List[str]] = None,
    after_pv_uci: Optional[List[str]] = None,
    opening: str = "",
    eco: str = "",
    brilliant_type: str = "",
    eval_after_text: str = "",
    second_cp: Optional[int] = None,
    tricky_type: str = "",
    tricky_threat: str = "",
) -> str:
    """Build a concise, coach-grade chess explanation for a single move."""
    best_u = best_uci or (pv_uci[0] if pv_uci else "")
    best_s = best_san or (pv_san[0] if pv_san else "")
    sym = symbol or ""

    if not fen_before or not move_uci:
        title = i18n.annotation_name(sym) or C.SYMBOL_NAMES.get(sym, "")
        if sym == "/" and opening:
            return i18n.tr("ex.book.nofen", opening=opening)
        if best_s and sym in ("?!", "?", "??", "miss") and best_s != best_uci:
            return i18n.tr("ex.fallback.nofen_best", title=title, san=best_s)
        return i18n.tr("ex.fallback.nofen", title=title) if title else ""

    try:
        b_before = chess.Board(fen_before)
        mv = chess.Move.from_uci(move_uci)
        if mv not in b_before.legal_moves:
            raise ValueError("illegal move for FEN")
        san = b_before.san(mv)
        b_after = b_before.copy()
        b_after.push(mv)
    except Exception:
        title = i18n.annotation_name(sym) or C.SYMBOL_NAMES.get(sym, "")
        return i18n.tr("ex.fallback.nofen", title=title) if title else ""

    mover = b_before.turn
    motif = _move_motif_phrase(b_before, mv, b_after)
    cp_b = _mover_cp(eval_before, mover)
    cp_a = _mover_cp(eval_after, mover)
    differs_from_best = bool(best_s and best_s != san)
    seed = f"{fen_before}:{move_uci}:{sym}"

    # 1. Terminal & forced-draw outcomes first
    if b_after.is_checkmate():
        return i18n.tr("ex.out.mate", san=san, motif=motif)
    if b_after.is_stalemate():
        if sym in ("?!", "?", "??", "miss") and cp_b is not None and cp_b >= 150:
            return i18n.tr("ex.out.stale_win", san=san, best=_best_move_clause(b_before, best_s, best_u))
        if cp_b is not None and cp_b <= -150:
            return i18n.tr("ex.out.stale_save", san=san)
        return i18n.tr("ex.out.stale", san=san)
    if b_after.is_insufficient_material():
        return i18n.tr("ex.out.insuff", san=san)
    if b_after.is_repetition(3):
        if cp_b is not None and cp_b >= 150 and sym in ("?!", "?", "??", "miss"):
            return i18n.tr("ex.out.threefold_win", san=san, best=_best_move_clause(b_before, best_s, best_u))
        if cp_b is not None and cp_b <= -150:
            return i18n.tr("ex.out.threefold_save", san=san)
        return i18n.tr("ex.out.threefold", san=san)
    if b_after.is_fifty_moves():
        return i18n.tr("ex.out.fifty", san=san)
    if (
        b_after.is_check()
        and b_after.is_repetition(2)
        and cp_b is not None
        and cp_b <= -120
        and cp_a is not None
        and abs(cp_a) <= 45
    ):
        return i18n.tr("ex.out.perpetual", san=san, motif=motif)
    if sym not in ("?!", "?", "??", "miss") and C.is_deadlocked_position(b_after, after_pv_uci):
        return i18n.tr("ex.out.forced_draw", san=san, motif=motif)

    # 2. Book / Forced
    if sym == "/":
        if opening:
            eco_part = f" ({eco})" if eco else ""
            return i18n.tr("ex.book.open", san=san, opening=opening, eco=eco_part, motif=motif)
        return i18n.tr("ex.book.anon", san=san, motif=motif)

    if sym == "forced":
        if b_before.is_check():
            return i18n.tr("ex.forced.chk", san=san)
        return i18n.tr("ex.forced.any", san=san)

    # 3. Brilliant (!!)
    if sym == "!!":
        bt = (brilliant_type or "").strip().lower()
        if bt == "underpromotion" or C.is_underpromotion(mv):
            promo_name = _piece_name(mv.promotion)
            q_mv = chess.Move(mv.from_square, mv.to_square, promotion=chess.QUEEN)
            if q_mv in b_before.legal_moves:
                bq = b_before.copy()
                bq.push(q_mv)
                if bq.is_stalemate():
                    return i18n.tr("ex.bril.under_stale", san=san, piece=promo_name)
            return i18n.tr("ex.bril.under", san=san, motif=motif)
        sac_key = bt if bt in ("queen", "rook", "bishop", "knight") else C.brilliant_category(b_before, mv)
        sac_name = i18n.tr(f"ex.piece.{sac_key}") if sac_key in ("queen", "rook", "bishop", "knight") else sac_key
        cont = ""
        if pv_san and len(pv_san) >= 3 and pv_san[0] == san:
            cont = i18n.tr("ex.bril.cont", s1=pv_san[1], s2=pv_san[2])
        if cp_a is not None and abs(cp_a) <= 45 and (cp_b is None or cp_b <= 45):
            return i18n.tr("ex.bril.comp", piece=sac_name, san=san, motif=motif, cont=cont)
        return i18n.tr("ex.bril.init", piece=sac_name, san=san, motif=motif, cont=cont)

    # 4. Great (!)
    if sym == "!":
        unique = (second_cp is not None and cp_a is not None and (cp_a - second_cp) >= 120)
        if unique:
            return i18n.tr("ex.great.only", san=san, motif=motif)
        if cp_b is not None and cp_b <= -80 and cp_a is not None and cp_a >= -35:
            return i18n.tr("ex.great.save", san=san, motif=motif)
        return i18n.tr(_pick_key(seed, ("ex.great.crit", "ex.great.crit_v2")), san=san, motif=motif)

    # 4b. Tricky (!?)
    if sym == "!?":
        tt = (tricky_type or "").strip().lower() or C.tricky_category(b_before, mv)
        bc = _best_move_clause(b_before, best_s, best_u) if differs_from_best else ""
        threat = f" ({tricky_threat})" if tricky_threat else ""
        key_map = {
            "mate_threat": "ex.tricky.mate",
            "sacrifice": "ex.tricky.sac",
            "fork": "ex.tricky.fork",
            "trap": "ex.tricky.trap",
        }
        return i18n.tr(key_map.get(tt, "ex.tricky.gen"), san=san, motif=motif, threat=threat, best=bc)

    # 5. Best (+++)
    if sym == "+++":
        if cp_a is not None and cp_a >= 9000:
            return i18n.tr("ex.best.mate", san=san, motif=motif)
        return i18n.tr(_pick_key(seed, ("ex.best.ok", "ex.best.ok_v2", "ex.best.ok_v3")), san=san, motif=motif)

    # 6. Excellent (++)
    if sym == "++":
        if b_after.is_repetition(2):
            return i18n.tr("ex.exc.rep", san=san, motif=motif)
        return i18n.tr(_pick_key(seed, ("ex.exc.ok", "ex.exc.ok_v2")), san=san, motif=motif)

    # 7. Good (+)
    if sym == "+":
        extra = ""
        if differs_from_best and len(best_s) <= 8:
            mv_b = _parse_move(b_before, best_u, best_s)
            if mv_b is not None:
                bb = b_before.copy()
                bb.push(mv_b)
                bh = _move_motif_phrase(b_before, mv_b, bb)
                extra = i18n.tr("ex.good.extra_detail", san=best_s, hint=bh)
            else:
                extra = i18n.tr("ex.good.extra_short", san=best_s)
        return i18n.tr(_pick_key(seed, ("ex.good.ok", "ex.good.ok_v2")), san=san, motif=motif, extra=extra)

    # 8. Diagnose bad-move concrete reason (for ?!, ?, ??, miss)
    hanging = _find_hanging_pieces(b_after, mover)
    moved_sq_hanging = any(hsq == mv.to_square for _pt, hsq in hanging)
    allows_mate = (cp_a is not None and cp_a <= -9000 and (cp_b is None or cp_b > -8000))
    ref_clause = _refutation_clause(b_after, after_pv_uci)
    best_clause = _best_move_clause(b_before, best_s, best_u) if differs_from_best else ""
    swing_tag = ""
    if cp_b is not None and cp_a is not None and abs(cp_b) < 9000 and abs(cp_a) < 9000 and abs(cp_b - cp_a) >= 90:
        swing_tag = f" ({_fmt_pawns(cp_b)} → {_fmt_pawns(cp_a)})"

    if sym == "?!":
        if hanging:
            hpt, hsq = hanging[0]
            issue = i18n.tr("ex.inacc.vuln", piece=_piece_name(hpt), sq=_sq_name(hsq))
        elif cp_b is not None and cp_a is not None and (cp_b - cp_a) >= 40:
            issue = i18n.tr("ex.inacc.adv", swing=swing_tag)
        else:
            issue = i18n.tr("ex.inacc.prec", motif=motif)
        return i18n.tr(_pick_key(seed, ("ex.inacc.ok", "ex.inacc.ok_v2")), san=san, issue=issue, ref=ref_clause, best=best_clause)

    if sym == "miss":
        mv_best = _parse_move(b_before, best_u, best_s)
        if mv_best is not None:
            b_best = b_before.copy()
            b_best.push(mv_best)
            best_hint = _move_motif_phrase(b_before, mv_best, b_best)
            b_san_disp = best_s or b_before.san(mv_best)
            if cp_b is not None and cp_b >= 9000:
                return i18n.tr("ex.miss.mate", san=san, bsan=b_san_disp, hint=best_hint)
            return i18n.tr("ex.miss.adv", san=san, bsan=b_san_disp, hint=best_hint)
        return i18n.tr("ex.miss.gen", san=san, best=best_clause)

    if sym in ("?", "??"):
        severity = i18n.tr("ex.sev.blunder") if sym == "??" else i18n.tr("ex.sev.mistake")
        if allows_mate:
            return i18n.tr("ex.bad.mate", san=san, sev=severity, ref=ref_clause, best=best_clause)
        if moved_sq_hanging:
            mpc = b_after.piece_at(mv.to_square)
            mname = _piece_name(mpc.piece_type if mpc else None)
            return i18n.tr(
                "ex.bad.hang_moved", san=san, sev=severity, piece=mname,
                sq=_sq_name(mv.to_square), ref=ref_clause, swing=swing_tag, best=best_clause,
            )
        if hanging:
            hpt, hsq = hanging[0]
            return i18n.tr(
                "ex.bad.hang_other", san=san, sev=severity, piece=_piece_name(hpt),
                sq=_sq_name(hsq), ref=ref_clause, swing=swing_tag, best=best_clause,
            )
        if ref_clause:
            return i18n.tr("ex.bad.ref", san=san, sev=severity, ref=ref_clause, swing=swing_tag, best=best_clause)
        if cp_b is not None and cp_a is not None:
            if cp_b >= 150 and cp_a <= -150:
                return i18n.tr("ex.bad.win_to_lose", san=san, sev=severity, swing=swing_tag, best=best_clause)
            if cp_b >= 150 and abs(cp_a) < 80:
                return i18n.tr("ex.bad.throw_win", san=san, sev=severity, swing=swing_tag, best=best_clause)
            if sym == "??":
                return i18n.tr("ex.bad.severe", san=san, swing=swing_tag, best=best_clause)
        return i18n.tr(_pick_key(seed, ("ex.bad.gen", "ex.bad.gen_v2")), san=san, sev=severity, best=best_clause)

    return i18n.tr("ex.fallback.generic", san=san, motif=motif)


def explain_result(r) -> str:
    """Return `r.explanation` if English and already populated, else derive dynamically in active language."""
    if r is None:
        return ""
    existing = (getattr(r, "explanation", "") or "").strip()
    if existing and i18n.get_language() == i18n.DEFAULT_LANGUAGE:
        return existing
    pv_u = getattr(r, "pv_uci", None) or []
    pv_s = getattr(r, "pv", None) or []
    after_pv_u = getattr(r, "after_pv_uci", None) or None
    return explain_move(
        fen_before=getattr(r, "fen_before", "") or "",
        move_uci=getattr(r, "uci", "") or "",
        symbol=getattr(r, "symbol", "") or "",
        eval_before=getattr(r, "eval_before", None),
        eval_after=getattr(r, "eval_after", None),
        best_san=getattr(r, "best_san", "") or "",
        best_uci=pv_u[0] if pv_u else "",
        pv_san=pv_s,
        pv_uci=pv_u,
        after_pv_uci=after_pv_u,
        opening=getattr(r, "opening", "") or "",
        eco=getattr(r, "eco", "") or "",
        brilliant_type=getattr(r, "brilliant_type", "") or "",
        eval_after_text=getattr(r, "eval_after_text", "") or "",
        second_cp=getattr(r, "second_cp", None),
        tricky_type=getattr(r, "tricky_type", "") or "",
        tricky_threat=getattr(r, "tricky_threat", "") or "",
    )


def compute_tactical_arrows(
    fen_before: str,
    move_uci: str,
    symbol: str,
    best_uci: str = "",
    after_pv_uci: Optional[List[str]] = None,
    tricky_threat: str = "",
) -> List[Tuple[int, int, str]]:
    """Return contextual board arrows [(from_sq, to_sq, kind), ...] for the analysed position.

    `kind`:
      - 'threat': immediate opponent capture on a hanging piece or primary refutation move
      - 'threat_sub': follow-up fork/attack allowed by a mistake/blunder
      - 'idea': active fork, pin/skewer, or Tricky threat posed by the mover
    """
    if not fen_before or not move_uci:
        return []
    try:
        b_before = chess.Board(fen_before)
        mv = chess.Move.from_uci(move_uci)
        if mv not in b_before.legal_moves:
            return []
        b_after = b_before.copy()
        b_after.push(mv)
    except Exception:
        return []

    mover = b_before.turn
    sym = symbol or ""
    best_pair = None
    if best_uci and best_uci != move_uci:
        try:
            bmv = chess.Move.from_uci(best_uci)
            best_pair = (bmv.from_square, bmv.to_square)
        except Exception:
            best_pair = None

    arrows: List[Tuple[int, int, str]] = []
    seen = set()

    def _add(f_sq: int, t_sq: int, kind: str) -> None:
        if f_sq == t_sq or (f_sq, t_sq) == best_pair:
            return
        if (f_sq, t_sq) in seen or len(arrows) >= 4:
            return
        seen.add((f_sq, t_sq))
        arrows.append((f_sq, t_sq, kind))

    # 1. Mistakes / Blunders / Inaccuracies / Misses: show what the move lets the opponent do
    if sym in ("?!", "?", "??", "miss"):
        if after_pv_uci:
            ref_mv = _parse_move(b_after, after_pv_uci[0])
            if ref_mv is not None:
                _add(ref_mv.from_square, ref_mv.to_square, "threat")
                b_ref = b_after.copy()
                b_ref.push(ref_mv)
                for tgt_sq, _pt in _fork_target_squares(b_ref, ref_mv.to_square, not mover)[:2]:
                    _add(ref_mv.to_square, tgt_sq, "threat_sub")
        for _hpt, hsq in _find_hanging_pieces(b_after, mover)[:2]:
            cap_mvs = [
                cmv for cmv in b_after.legal_moves
                if cmv.to_square == hsq and b_after.is_capture(cmv)
            ]
            if cap_mvs:
                cap_mvs.sort(
                    key=lambda cm: C.PIECE_VAL.get(
                        getattr(b_after.piece_at(cm.from_square), "piece_type", chess.KING), 9
                    )
                )
                _add(cap_mvs[0].from_square, hsq, "threat")

    # 2. Tricky (!?): highlight concrete null-move threat posed by the move
    if sym == "!?" and tricky_threat:
        try:
            bn = b_after.copy(stack=False)
            bn.turn = mover
            bn.ep_square = None
            tmv = bn.parse_san(tricky_threat)
            _add(tmv.from_square, tmv.to_square, "idea")
        except Exception:
            pass

    # 3. Positive/tactical moves (or Tricky!): show active forks / pins / skewers created by the move
    if sym in ("!!", "!", "!?", "+++", "++", "+"):
        fork_tgts = _fork_target_squares(b_after, mv.to_square, mover)
        if len(fork_tgts) >= 2:
            for tgt_sq, _pt in fork_tgts[:3]:
                _add(mv.to_square, tgt_sq, "idea")
        else:
            ps = _find_pin_or_skewer_info(b_after, mv.to_square, mover)
            if ps is not None:
                _add(mv.to_square, ps[2], "idea")

    return arrows
