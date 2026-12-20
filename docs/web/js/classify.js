import { Chess } from '../vendor/chess.js';
import { trWeb } from './web_i18n.js?v=1.17.1';

export const PIECE_VAL = { p: 1, n: 3, b: 3, r: 5, q: 9, k: 0 };
export const BRILLIANT_CATEGORIES = ['queen', 'rook', 'bishop', 'knight', 'underpromotion'];
export const TRICKY_CATEGORIES = ['mate_threat', 'sacrifice', 'fork', 'trap'];
export const MOVE_STAT_KEYS = ['!!', '!', '!?', '+++', '++', '+', 'miss', '?!', '?', '??', 'forced'];

export const SYMBOL_INFO = {
  '!!': { name: 'Brilliant', color: '#1baca6', stem: 'brilliant' },
  '!': { name: 'Great', color: '#5c8bb0', stem: 'great_find' },
  '!?': { name: 'Tricky', color: '#7a66f4', stem: 'tricky' },
  '+++': { name: 'Best', color: '#4caf50', stem: 'best' },
  '++': { name: 'Excellent', color: '#6fa84d', stem: 'excellent' },
  '+': { name: 'Good', color: '#8fa86a', stem: 'good' },
  '/': { name: 'Book', color: '#a58d6d', stem: 'book' },
  miss: { name: 'Miss', color: '#ff6b6b', stem: 'incorrect' },
  '?!': { name: 'Inaccuracy', color: '#e6c619', stem: 'inaccuracy' },
  '?': { name: 'Mistake', color: '#e58f2a', stem: 'mistake' },
  '??': { name: 'Blunder', color: '#ca3431', stem: 'blunder' },
  forced: { name: 'Forced', color: '#78909c', stem: 'forced' },
};

export const ECO_BOOK = {
  'e2e4': ['B00', "King's Pawn Opening"],
  'e2e4 e7e5': ['C20', "King's Pawn Game"],
  'e2e4 e7e5 g1f3': ['C40', "King's Knight Opening"],
  'e2e4 e7e5 g1f3 b8c6': ['C44', "King's Knight Game"],
  'e2e4 e7e5 g1f3 b8c6 f1b5': ['C60', 'Ruy Lopez'],
  'e2e4 e7e5 g1f3 b8c6 f1b5 a7a6': ['C70', 'Ruy Lopez: Morphy Defense'],
  'e2e4 e7e5 g1f3 b8c6 f1c4': ['C50', 'Italian Game'],
  'e2e4 e7e5 g1f3 b8c6 f1c4 f8c5': ['C50', 'Giuoco Piano'],
  'e2e4 e7e5 g1f3 b8c6 f1c4 g8f6': ['C55', 'Two Knights Defense'],
  'e2e4 e7e5 g1f3 b8c6 f1c4 c6d4': ['C50', 'Blackburne Shilling Gambit'],
  'e2e4 e7e5 g1f3 b8c6 d2d4': ['C45', 'Scotch Game'],
  'e2e4 e7e5 g1f3 g8f6': ['C42', "Petrov's Defense"],
  'e2e4 e7e5 f1c4': ['C23', "Bishop's Opening"],
  'e2e4 e7e5 f2f4': ['C30', "King's Gambit"],
  'e2e4 c7c5': ['B20', 'Sicilian Defense'],
  'e2e4 c7c5 g1f3': ['B27', 'Sicilian Defense: Open'],
  'e2e4 c7c5 g1f3 d7d6 d2d4 c5d4 f3d4 g8f6 b1c3': ['B56', 'Sicilian Classical'],
  'e2e4 c7c5 g1f3 d7d6 d2d4 c5d4 f3d4 g8f6 b1c3 a7a6': ['B90', 'Sicilian Najdorf'],
  'e2e4 c7c5 c2c3': ['B22', 'Sicilian Alapin'],
  'e2e4 e7e6': ['C00', 'French Defense'],
  'e2e4 e7e6 d2d4 d7d5': ['C00', 'French Defense'],
  'e2e4 e7e6 d2d4 d7d5 b1c3': ['C11', 'French Defense: Classical'],
  'e2e4 c7c6': ['B10', 'Caro-Kann Defense'],
  'e2e4 c7c6 d2d4 d7d5': ['B12', 'Caro-Kann Defense'],
  'e2e4 d7d5': ['B01', 'Scandinavian Defense'],
  'e2e4 d7d6': ['B07', 'Pirc Defense'],
  'e2e4 g7g6': ['B06', 'Modern Defense'],
  'e2e4 g8f6': ['B02', "Alekhine's Defense"],
  'd2d4': ['A40', "Queen's Pawn Opening"],
  'd2d4 d7d5': ['D00', "Queen's Pawn Game"],
  'd2d4 d7d5 c2c4': ['D06', "Queen's Gambit"],
  'd2d4 d7d5 c2c4 e7e6': ['D30', "Queen's Gambit Declined"],
  'd2d4 d7d5 c2c4 c7c6': ['D10', 'Slav Defense'],
  'd2d4 d7d5 c2c4 d5c4': ['D20', "Queen's Gambit Accepted"],
  'd2d4 d7d5 c1f4': ['D00', 'London System'],
  'd2d4 g8f6': ['A45', 'Indian Defense'],
  'd2d4 g8f6 c2c4': ['A50', 'Indian Defense'],
  'd2d4 g8f6 c2c4 e7e6 b1c3 f8b4': ['E20', 'Nimzo-Indian Defense'],
  'd2d4 g8f6 c2c4 g7g6': ['E60', "King's Indian Defense"],
  'd2d4 g8f6 c2c4 g7g6 b1c3 f8g7': ['E60', "King's Indian Defense"],
  'd2d4 g8f6 c2c4 e7e6 g1f3 b7b6': ['E12', "Queen's Indian Defense"],
  'd2d4 g8f6 c2c4 c7c5': ['A56', 'Benoni Defense'],
  'c2c4': ['A10', 'English Opening'],
  'c2c4 e7e5': ['A20', 'English Opening: Reversed Sicilian'],
  'g1f3': ['A04', 'Réti Opening'],
  'g1f3 d7d5': ['A06', 'Réti Opening'],
  'b2b3': ['A01', 'Nimzo-Larsen Attack'],
  'f2f4': ['A02', "Bird's Opening"],
};

export function lookupOpening(uciMoves) {
  let best = null;
  const seq = [];
  for (let i = 0; i < Math.min(uciMoves.length, 12); i++) {
    seq.push(uciMoves[i]);
    const key = seq.join(' ');
    if (ECO_BOOK[key]) {
      best = { eco: ECO_BOOK[key][0], name: ECO_BOOK[key][1], ply: i + 1 };
    }
  }
  return best;
}

export function calibrateCp(rawCp) {
  if (rawCp == null) return 0;
  if (Math.abs(rawCp) >= 9000) return Math.trunc(rawCp);
  const sign = rawCp >= 0 ? 1 : -1;
  const a = Math.abs(Number(rawCp));
  return Math.round(sign * ((a * 0.82) / (1.0 + a / 2400.0)));
}

export function winPct(cp) {
  if (cp == null) return 50.0;
  const clamped = Math.max(-10000, Math.min(10000, cp));
  return 50.0 + 50.0 * (2.0 / (1.0 + Math.exp(-0.00368208 * clamped)) - 1.0);
}

export function expectedPoints(cp, elo = 2000) {
  if (cp == null) return 0.5;
  const cpVal = Number(cp);
  if (Math.abs(cpVal) >= 9000) return cpVal > 0 ? 1.0 : 0.0;
  const eloC = Math.max(1000, Math.min(3000, Number(elo ?? 2000)));
  const eloScale = 1.0 + 0.000548 * (eloC - 2000.0);
  const x = Math.abs(cpVal);
  let fx;
  if (x <= 80.0) fx = 0.0054375 * x;
  else if (x <= 200.0) fx = 0.435 + 0.0085 * (x - 80.0);
  else if (x <= 500.0) fx = 1.455 + (1.78 / 300.0) * (x - 200.0);
  else fx = 3.235 + 0.0099 * (x - 500.0);
  const signed = (cpVal >= 0 ? 1 : -1) * eloScale * fx;
  const z = Math.max(-40.0, Math.min(40.0, signed));
  return 1.0 / (1.0 + Math.exp(-z));
}

export function expectedPointsPct(cp, elo = 2000) {
  return 100.0 * expectedPoints(cp, elo);
}

export function evalBarPct(cp, mode = 'improved', isStart = false) {
  if (isStart || cp == null || cp === 0) return 50.0;
  if (mode === 'win_prob') return winPct(cp);
  if (Math.abs(cp) >= 9000) return cp > 0 ? 100.0 : 0.0;
  const a = Math.abs(Number(cp));
  if (a <= 15) return 50.0;
  const effPawns = (Math.sign(Number(cp)) * (a - 15)) / 100.0;
  if (Math.abs(effPawns) <= 4.0) return 50.0 + (effPawns / 4.0) * 40.0;
  const excess = Math.abs(effPawns) - 4.0;
  const bonus = 5.0 * (1.0 - Math.exp(-excess / 4.5));
  return effPawns > 0 ? 90.0 + bonus : 10.0 - bonus;
}

export function formatEvalText(cp, mate = null) {
  if (mate != null && mate !== 0) return mate > 0 ? `M${mate}` : `-M${Math.abs(mate)}`;
  if (cp == null) return '0.0';
  if (Math.abs(cp) >= 9000) return cp > 0 ? 'M' : '-M';
  if (Math.abs(cp) <= 12) return '0.0';
  const val = cp / 100.0;
  return val >= 0 ? `+${val.toFixed(1)}` : val.toFixed(1);
}

const RAW_ACC_ANCHORS = [
  [0.0, 100.0], [2.0, 94.3], [5.0, 84.5], [10.0, 63.0],
  [15.0, 41.0], [20.0, 18.0], [30.0, -15.0], [45.0, -60.0], [100.0, -150.0],
];

export function rawMoveAccuracy(lossPct, epBefore = null, epAfter = null, isBook = false) {
  if (isBook) return 100.0;
  const loss = Math.max(0.0, Math.min(100.0, Number(lossPct || 0)));
  let score = RAW_ACC_ANCHORS[RAW_ACC_ANCHORS.length - 1][1];
  for (let i = 0; i < RAW_ACC_ANCHORS.length - 1; i++) {
    const [x0, y0] = RAW_ACC_ANCHORS[i];
    const [x1, y1] = RAW_ACC_ANCHORS[i + 1];
    if (loss <= x1) {
      const t = (loss - x0) / Math.max(1e-9, x1 - x0);
      score = y0 + (y1 - y0) * t;
      break;
    }
  }
  const alreadyWon =
    (epAfter != null && epAfter >= 95.0) ||
    (epBefore != null && epBefore >= 95.0 && epAfter != null && epAfter >= 85.0);
  if (alreadyWon) score = Math.max(80.0, score);
  return score;
}

const RATING_ANCHORS = [
  [0, 100], [40, 250], [50, 400], [60, 550], [68, 650], [70.7, 700], [71.4, 750],
  [75, 1100], [80, 1350], [85, 1550], [90, 1900], [93, 2200], [95, 2400], [98, 2800], [100, 3000],
];

export function ratingFromAccuracy(acc) {
  for (let i = 0; i < RATING_ANCHORS.length - 1; i++) {
    const [a0, r0] = RATING_ANCHORS[i];
    const [a1, r1] = RATING_ANCHORS[i + 1];
    if (acc <= a1) {
      const raw = r0 + ((r1 - r0) * (acc - a0)) / (a1 - a0);
      return Math.round(raw / 50) * 50;
    }
  }
  return RATING_ANCHORS[RATING_ANCHORS.length - 1][1];
}

export function summarizeAccuracy(results) {
  const buckets = { w: [], b: [] };
  for (const r of results) {
    if (!r || (!r.analysed && !r.book)) continue;
    buckets[r.color === 'w' ? 'w' : 'b'].push(rawMoveAccuracy(r.loss || 0, r.epBefore, r.epAfter, !!r.book));
  }
  const meanClamped = (arr) =>
    arr.length ? Math.max(0.0, Math.min(100.0, arr.reduce((a, b) => a + b, 0) / arr.length)) : null;
  const wAcc = meanClamped(buckets.w);
  const bAcc = meanClamped(buckets.b);
  return {
    w: { overall: wAcc, rating: wAcc != null ? ratingFromAccuracy(wAcc) : null },
    b: { overall: bAcc, rating: bAcc != null ? ratingFromAccuracy(bAcc) : null },
  };
}

export function materialFor(board, color) {
  let tot = 0;
  for (const row of board.board()) {
    for (const pc of row) {
      if (pc && pc.color === color) tot += PIECE_VAL[pc.type] || 0;
    }
  }
  return tot;
}

function nonPawnMaterialFor(board, color) {
  let tot = 0;
  for (const row of board.board()) {
    for (const pc of row) {
      if (pc && pc.color === color && pc.type !== 'p' && pc.type !== 'k') {
        tot += PIECE_VAL[pc.type] || 0;
      }
    }
  }
  return tot;
}

function recaptureAdjustedNet(boardAfterReply, color) {
  const opp = color === 'w' ? 'b' : 'w';
  let bestTot = materialFor(boardAfterReply, color) - materialFor(boardAfterReply, opp);
  let bestPc = nonPawnMaterialFor(boardAfterReply, color) - nonPawnMaterialFor(boardAfterReply, opp);
  for (const rec of boardAfterReply.moves({ verbose: true })) {
    if (!rec.captured) continue;
    const b3 = new Chess(boardAfterReply.fen());
    b3.move({ from: rec.from, to: rec.to, promotion: rec.promotion });
    let recNet = materialFor(b3, color) - materialFor(b3, opp);
    let recPcNet = nonPawnMaterialFor(b3, color) - nonPawnMaterialFor(b3, opp);
    if (!b3.isCheckmate()) {
      const oppRecaps = b3.moves({ verbose: true }).filter((m4) => m4.to === rec.to && m4.captured);
      if (oppRecaps.length) {
        const pt = b3.get(rec.to)?.type;
        const val = PIECE_VAL[pt] || 0;
        recNet -= val;
        if (pt && pt !== 'p' && pt !== 'k') recPcNet -= val;
      }
    }
    if (recNet > bestTot || (recNet === bestTot && recPcNet > bestPc)) {
      bestTot = recNet;
      bestPc = recPcNet;
    }
  }
  return [bestTot, bestPc];
}

// 1:1 SEE-aware port of classify.py:is_sacrifice
export function isSacrifice(fenBefore, moveUci, threshold = 2) {
  const b = new Chess(fenBefore);
  const color = b.turn();
  const opp = color === 'w' ? 'b' : 'w';
  const start = materialFor(b, color) - materialFor(b, opp);
  const pieceStart = nonPawnMaterialFor(b, color) - nonPawnMaterialFor(b, opp);
  try {
    b.move({ from: moveUci.slice(0, 2), to: moveUci.slice(2, 4), promotion: moveUci.length > 4 ? moveUci[4] : undefined });
  } catch {
    return false;
  }
  if (b.isCheckmate()) return false;

  let worst = start;
  let worstPieceLoss = 0;
  let pieceInvolved = false;

  const replies = b.moves({ verbose: true });
  let anyCapture = false;
  for (const reply of replies) {
    if (!reply.captured) continue;
    anyCapture = true;
    const victim = b.get(reply.to);
    const b2 = new Chess(b.fen());
    b2.move({ from: reply.from, to: reply.to, promotion: reply.promotion });
    const [best, bestPc] = recaptureAdjustedNet(b2, color);
    if (best < worst) worst = best;
    const pcLoss = pieceStart - bestPc;
    if (best <= start - 1 && pcLoss > worstPieceLoss) worstPieceLoss = pcLoss;
    if (
      (start - best >= threshold || (start - best >= 1 && pcLoss >= 3)) &&
      victim &&
      victim.color === color &&
      victim.type !== 'p'
    ) {
      pieceInvolved = true;
    }
  }
  if (!anyCapture) {
    worst = Math.min(worst, materialFor(b, color) - materialFor(b, opp));
  }
  if (start - worst < threshold) {
    if (!(threshold === 2 && (start - worst) >= 1 && worstPieceLoss >= 3 && pieceInvolved)) {
      return false;
    }
  }
  return threshold < 2 ? true : pieceInvolved;
}

export function isBrilliantUnderpromotion(fenBefore, moveUci, isBest = true, loss = 0, maxLoss = 2.5, secondWp = null, bestWp = null) {
  const promo = moveUci.length > 4 ? moveUci[4] : '';
  if (!['n', 'b', 'r'].includes(promo) || loss > maxLoss) return false;
  const bAfter = new Chess(fenBefore);
  const from = moveUci.slice(0, 2);
  const to = moveUci.slice(2, 4);
  const color = bAfter.turn();
  try {
    bAfter.move({ from, to, promotion: promo });
  } catch {
    return false;
  }

  let queenDraws = false, queenGivesCheck = false, queenMates = false;
  try {
    const bq = new Chess(fenBefore);
    bq.move({ from, to, promotion: 'q' });
    queenDraws = bq.isStalemate() || bq.isInsufficientMaterial();
    queenGivesCheck = bq.inCheck();
    queenMates = bq.isCheckmate();
  } catch { /* ignore */ }

  if (queenDraws) return true;
  if (promo === 'n') {
    if (bAfter.isCheckmate() && !queenMates) return true;
    if (bAfter.inCheck() && !queenGivesCheck) return true;
    const forks = findForkTargets(bAfter, to, color);
    if (forks.length >= 2) return true;
    if (isBest && (secondWp == null || bestWp == null || (bestWp - secondWp) >= 2.0)) return true;
    return false;
  }
  if (secondWp != null && bestWp != null) return Boolean(isBest && (bestWp - secondWp) >= 3.0);
  return Boolean(isBest || bAfter.inCheck());
}

export function brilliantCategory(fenBefore, moveUci) {
  const promo = moveUci.length > 4 ? moveUci[4] : '';
  if (['n', 'b', 'r'].includes(promo)) return 'underpromotion';
  const b = new Chess(fenBefore);
  const color = b.turn();
  const opp = color === 'w' ? 'b' : 'w';
  const start = materialFor(b, color) - materialFor(b, opp);
  try {
    b.move({ from: moveUci.slice(0, 2), to: moveUci.slice(2, 4), promotion: promo || undefined });
  } catch {
    return 'knight';
  }
  const catMap = { q: 'queen', r: 'rook', b: 'bishop', n: 'knight' };
  let worstNet = start;
  let sacPt = null;
  for (const reply of b.moves({ verbose: true })) {
    if (!reply.captured) continue;
    const victim = b.get(reply.to);
    const b2 = new Chess(b.fen());
    b2.move({ from: reply.from, to: reply.to, promotion: reply.promotion });
    const [best] = recaptureAdjustedNet(b2, color);
    if (victim && victim.color === color && catMap[victim.type]) {
      if (best < worstNet || (best === worstNet && (!sacPt || PIECE_VAL[victim.type] > PIECE_VAL[sacPt]))) {
        worstNet = best;
        sacPt = victim.type;
      }
    }
  }
  if (sacPt && catMap[sacPt]) return catMap[sacPt];
  const movedBefore = new Chess(fenBefore).get(moveUci.slice(0, 2));
  if (movedBefore && catMap[movedBefore.type]) return catMap[movedBefore.type];
  return 'knight';
}

const SLIDER_DIRS = {
  b: [[1, 1], [1, -1], [-1, 1], [-1, -1]],
  r: [[1, 0], [-1, 0], [0, 1], [0, -1]],
  q: [[1, 1], [1, -1], [-1, 1], [-1, -1], [1, 0], [-1, 0], [0, 1], [0, -1]],
};

export function getPieceAttackedSquares(board, sq) {
  const pc = board.get(sq);
  if (!pc) return [];
  const f0 = 'abcdefgh'.indexOf(sq[0]);
  const r0 = Number(sq[1]) - 1;
  if (f0 < 0 || r0 < 0 || r0 > 7) return [];
  const out = [];
  const pushCoord = (f, r) => {
    if (f >= 0 && f <= 7 && r >= 0 && r <= 7) out.push(`${'abcdefgh'[f]}${r + 1}`);
  };
  if (pc.type === 'p') {
    const dr = pc.color === 'w' ? 1 : -1;
    pushCoord(f0 - 1, r0 + dr);
    pushCoord(f0 + 1, r0 + dr);
    return out;
  }
  if (pc.type === 'n') {
    for (const [df, dr] of [[1, 2], [2, 1], [2, -1], [1, -2], [-1, -2], [-2, -1], [-2, 1], [-1, 2]]) {
      pushCoord(f0 + df, r0 + dr);
    }
    return out;
  }
  if (pc.type === 'k') {
    for (const [df, dr] of [[1, 1], [1, 0], [1, -1], [0, 1], [0, -1], [-1, 1], [-1, 0], [-1, -1]]) {
      pushCoord(f0 + df, r0 + dr);
    }
    return out;
  }
  const dirs = SLIDER_DIRS[pc.type] || [];
  for (const [df, dr] of dirs) {
    let f = f0 + df;
    let r = r0 + dr;
    while (f >= 0 && f <= 7 && r >= 0 && r <= 7) {
      const tsq = `${'abcdefgh'[f]}${r + 1}`;
      out.push(tsq);
      if (board.get(tsq)) break;
      f += df;
      r += dr;
    }
  }
  return out;
}

export function findForkTargets(board, sq, mover) {
  const opp = mover === 'w' ? 'b' : 'w';
  const pc = board.get(sq);
  if (!pc || pc.color !== mover) return [];
  const attVal = PIECE_VAL[pc.type] || 0;
  const targets = [];
  for (const tsq of getPieceAttackedSquares(board, sq)) {
    const tpc = board.get(tsq);
    if (!tpc || tpc.color !== opp) continue;
    const tVal = PIECE_VAL[tpc.type] || 0;
    const isKing = tpc.type === 'k';
    const undef = !board.isAttacked(tsq, opp);
    if (
      isKing ||
      (tVal >= 5 && (attVal < tVal || undef || pc.type === 'n')) ||
      (tVal >= 3 && (undef || pc.type === 'p'))
    ) {
      const prio = isKing ? 100 : tVal * 10 + (undef ? 1 : 0);
      targets.push({ prio, sq: tsq });
    }
  }
  if (targets.length < 2) return [];
  targets.sort((a, b) => b.prio - a.prio);
  return targets.map((t) => t.sq);
}

export function findPinOrSkewerTarget(board, sq, mover) {
  const pc = board.get(sq);
  if (!pc || pc.color !== mover || !SLIDER_DIRS[pc.type]) return null;
  const opp = mover === 'w' ? 'b' : 'w';
  const f0 = 'abcdefgh'.indexOf(sq[0]);
  const r0 = Number(sq[1]) - 1;
  let bestTarget = null;
  let bestPrio = -1;
  for (const [df, dr] of SLIDER_DIRS[pc.type]) {
    let f = f0 + df;
    let r = r0 + dr;
    let firstSq = null;
    let firstPc = null;
    while (f >= 0 && f <= 7 && r >= 0 && r <= 7) {
      const curSq = `${'abcdefgh'[f]}${r + 1}`;
      const curPc = board.get(curSq);
      if (curPc) {
        firstSq = curSq;
        firstPc = curPc;
        break;
      }
      f += df;
      r += dr;
    }
    if (!firstPc || firstPc.color !== opp) continue;
    f += df;
    r += dr;
    let secondPc = null;
    while (f >= 0 && f <= 7 && r >= 0 && r <= 7) {
      const curSq = `${'abcdefgh'[f]}${r + 1}`;
      const curPc = board.get(curSq);
      if (curPc) {
        secondPc = curPc;
        break;
      }
      f += df;
      r += dr;
    }
    if (!secondPc || secondPc.color !== opp) continue;
    const v1 = PIECE_VAL[firstPc.type] || 0;
    const v2 = PIECE_VAL[secondPc.type] || 0;
    let prio = -1;
    if (firstPc.type !== 'k' && secondPc.type === 'k' && v1 >= 3) prio = 90 + v1;
    else if (firstPc.type !== 'k' && v1 >= 3 && v2 > v1) prio = 70 + v2;
    else if (firstPc.type !== 'k' && v1 > v2 && v1 >= 5 && v2 >= 3) prio = 60 + v1;
    if (prio > bestPrio) {
      bestPrio = prio;
      bestTarget = firstSq;
    }
  }
  return bestTarget;
}

export function detectTrickyGeometry(fenBefore, moveUci, {
  nullCp = null,
  nullSan = '',
  afterCp = null,
  bestNullCp = null,
  oppSecondDropWp = 0.0,
  oppThirdDropWp = 0.0,
  oppCapturesMoved = false,
  elo = 2000,
} = {}) {
  const bBefore = new Chess(fenBefore);
  const bAfter = new Chess(fenBefore);
  const mover = bBefore.turn();
  const toSq = moveUci.slice(2, 4);
  try {
    bAfter.move({ from: moveUci.slice(0, 2), to: toSq, promotion: moveUci.length > 4 ? moveUci[4] : undefined });
  } catch {
    return '';
  }

  const sacPiece = isSacrifice(fenBefore, moveUci, 2);
  let pawnGambit = false;
  if (!sacPiece) {
    const mp = bBefore.get(moveUci.slice(0, 2));
    if (mp && mp.type === 'p' && isSacrifice(fenBefore, moveUci, 1)) pawnGambit = true;
    else {
      // Check if an uncaptured non-pawn piece is left attacked on a high-value square
      for (const reply of bAfter.moves({ verbose: true })) {
        if (reply.captured) {
          const v = bAfter.get(reply.to);
          if (v && v.color === mover && v.type !== 'p' && (isSacrifice(fenBefore, moveUci, 1) || oppCapturesMoved)) {
            pawnGambit = true;
            break;
          }
        }
      }
    }
  }
  const sacHere = sacPiece || pawnGambit;
  const isMateThreat = nullCp != null && nullCp >= 9000;
  if (!sacHere && !isMateThreat && (nullCp == null || afterCp == null || nullCp - afterCp < 120)) return '';
  if (!sacHere && !isMateThreat && nullCp < 40) return '';

  const eloVal = Math.trunc(elo ?? 2000);
  const minDelta = eloVal <= 1500 ? 180 : eloVal <= 2000 ? 230 : 320;
  const minOppDrop = eloVal <= 1600 ? 3.0 : eloVal <= 2000 ? 5.2 : 8.5;
  const threatDelta = nullCp != null && afterCp != null ? nullCp - afterCp : 0;
  const oppPressure = Math.max(Number(oppSecondDropWp || 0), 0.75 * Number(oppThirdDropWp || 0));

  if (bestNullCp != null && nullCp != null && !sacHere) {
    if (isMateThreat && bestNullCp >= 9000) {
      const narrows = oppPressure >= Math.max(minOppDrop, 4.0) && (afterCp == null || afterCp <= 100);
      if (!narrows) return '';
    } else if (!isMateThreat && bestNullCp >= nullCp - 45) {
      return '';
    }
  }

  if (eloVal >= 2200 && !isMateThreat && !sacHere) {
    if (oppPressure < 8.5 || threatDelta < 340) return '';
  }

  if (isMateThreat) {
    if (eloVal >= 2200 && oppPressure < 6.0 && afterCp != null && afterCp > 250) return '';
    if (oppPressure >= Math.max(2.5, minOppDrop * 0.85)) return 'mate_threat';
  }

  if (sacPiece && (threatDelta >= minDelta * 0.8 || oppPressure >= minOppDrop || bAfter.inCheck())) return 'sacrifice';
  if (pawnGambit && oppPressure >= minOppDrop && threatDelta >= minDelta) return 'sacrifice';

  const crushing = threatDelta >= 420 && (bestNullCp == null || (nullCp != null && nullCp - bestNullCp >= 250));
  const effMinOppDrop = crushing ? (eloVal <= 1600 ? 1.8 : eloVal <= 2000 ? 3.5 : 7.0) : minOppDrop;
  if (oppPressure < effMinOppDrop) return '';

  let directForks = findForkTargets(bAfter, toSq, mover).length >= 2;
  let followupForks = false;
  if (nullSan && !directForks) {
    try {
      const bnParts = bAfter.fen().split(' ');
      bnParts[1] = mover;
      bnParts[3] = '-';
      const bn = new Chess(bnParts.join(' '));
      const nmv = bn.move(nullSan);
      if (nmv) followupForks = findForkTargets(bn, nmv.to, mover).length >= 2;
    } catch { /* ignore */ }
  }
  if ((directForks || followupForks) && threatDelta >= minDelta && (nullCp == null || nullCp >= 60)) return 'fork';
  if (threatDelta >= minDelta && ((nullCp != null && nullCp >= 150) || threatDelta >= minDelta + 120)) return 'trap';
  return '';
}

export function ratingThresholdScale(elo = 2000) {
  const eloC = Math.max(400.0, Math.min(3000.0, Number(elo ?? 2000)));
  if (eloC <= 2000.0) {
    return 1.0 + 0.45 * ((2000.0 - eloC) / 1600.0);
  }
  return 1.0 - 0.25 * ((eloC - 2000.0) / 1000.0);
}

export function classifyModern({
  loss, isBest, playedWpAfter, bestWp, secondWp, sacrifice, wpBefore,
  lenient = false, underpromoBrilliant = false,
  cpBefore = null, cpAfter = null, bestCp = null,
  isRecapture = false, inCheck = false, givesCheck = false,
  phase = 'middlegame', repeatsPosition = false,
  isCapture = false, preAttackedFreePiece = false,
  pendulumReturn = false, attacksPiece = false,
  prevCritical = false, alreadyOverwhelming = false,
  isTricky = false, trickyType = '',
  matDiffBefore = 0, elo = 2000, isCheckmate = false,
  secondCp = null, ratingAdjusted = false,
}) {
  let effLoss = Math.max(0.0, Number(loss || 0));
  const s = ratingAdjusted ? ratingThresholdScale(elo) : 1.0;
  const excT = 2.0 * s;
  const inaccT = 5.0 * s;
  const mistT = 10.0 * s;
  const blunT = 20.0 * s;

  const maxBrilLoss = (lenient ? 5.0 : 2.5) * (ratingAdjusted ? s : 1.0);
  let minBrilAfter = lenient ? 38.0 : 46.5;
  if (ratingAdjusted) minBrilAfter = Math.max(30.0, Math.min(56.0, minBrilAfter - (s - 1.0) * 16.0));
  const minBrilCp = lenient ? -100 : -35;
  const maxBrilBefore = lenient ? 95.0 : 90.0;
  const maxBrilCpBefore = lenient ? 900 : 600;

  if ((sacrifice || underpromoBrilliant) && effLoss <= maxBrilLoss) {
    const notWorse = playedWpAfter >= minBrilAfter && (cpAfter == null || cpAfter >= minBrilCp);
    const onlyWinningTry = secondWp != null && (bestWp - secondWp) >= 15.0 && secondWp < 65.0;
    const bestClearSac = Boolean(isBest && matDiffBefore < 5 && secondCp != null && bestCp != null && (bestCp - secondCp) >= 40);
    const notOverwhelming = (((wpBefore < maxBrilBefore || bestClearSac) && (cpBefore == null || cpBefore < maxBrilCpBefore) && !alreadyOverwhelming) || onlyWinningTry);
    const isCritical = wpBefore < 75.0 || (cpBefore != null && cpBefore < 250) || secondWp == null || secondWp < 82.0 || (bestWp - secondWp) >= 5.0 || bestClearSac;
    if (notWorse && notOverwhelming && isCritical) return '!!';
  }

  const missedForcedMate = bestCp != null && bestCp >= 9000 && (cpAfter == null || cpAfter < 650);
  if (!missedForcedMate && playedWpAfter >= 82.0 && bestWp >= 86.0 && (cpAfter == null || cpAfter >= 400) && effLoss < 12.0) {
    effLoss = Math.min(effLoss, 3.5);
  }

  if (cpAfter != null && cpAfter <= -9000 && bestWp >= 22.0 && (bestCp == null || bestCp > -8000)) return '??';

  if (missedForcedMate && effLoss >= 3.5 && playedWpAfter >= 42.0) return 'miss';
  const oppGift = (bestWp - wpBefore) >= 12.0 && bestWp >= 72.0 && (bestCp == null || bestCp >= 175);
  if (oppGift && effLoss >= 10.0 && (playedWpAfter >= wpBefore - 8.0 || playedWpAfter >= 32.0)) return 'miss';
  if (effLoss > 8.0 && effLoss <= 22.0 && playedWpAfter >= 30.0 && playedWpAfter < 60.0 && bestWp >= 72.0 && (bestCp == null || bestCp >= 175)) return 'miss';

  if (effLoss > blunT) {
    const stillAheadMid = playedWpAfter >= 50.8 && (cpAfter == null || cpAfter >= 10) && phase !== 'endgame' && effLoss <= blunT + 8.0 * s;
    const alreadyWorseEvasion = inCheck && bestWp < 43.0 && effLoss <= blunT + 6.0 * s;
    const moderateConcession = effLoss <= blunT + 2.8 * s && playedWpAfter >= 20.0 && !sacrifice;
    if (stillAheadMid || alreadyWorseEvasion || moderateConcession) return '?';
    return '??';
  }

  const trickyMax = (playedWpAfter >= 22.0 ? 11.0 : 9.0) * (ratingAdjusted ? s : 1.0);
  if (isTricky && !isBest && !isRecapture && !repeatsPosition && !pendulumReturn && effLoss >= 1.0 && effLoss <= trickyMax && (effLoss >= 1.2 || sacrifice) && playedWpAfter >= 20.0 && playedWpAfter <= 84.0) {
    return '!?';
  }

  if (effLoss > mistT) return '?';
  if (effLoss > inaccT || ((bestWp - wpBefore) >= 7.0 && givesCheck && effLoss >= 1.45)) return '?!';

  if (isBest && !isRecapture && !repeatsPosition && !preAttackedFreePiece && !pendulumReturn && !isCheckmate && (bestCp == null || bestCp < 9000)) {
    const onlyDrawingHold = playedWpAfter >= 38.0 && playedWpAfter < 52.0 && wpBefore <= 46.0 && secondWp != null && secondWp <= 22.0 && (bestWp - secondWp) >= 16.0;
    if (onlyDrawingHold) return '!';
    const onlyWinningMove = playedWpAfter >= 75.0 && secondWp != null && secondWp < 55.0 && (bestWp - secondWp) >= 20.0;
    if (onlyWinningMove) return '!';
    if (playedWpAfter >= 45.5 && playedWpAfter < 99.0) {
      const onlyGoodMove = secondWp != null && (bestWp - secondWp) >= 15.0 && bestWp >= 45.5 && bestWp <= 95.0 && wpBefore < 88.0;
      const sharpConv = secondWp != null && (bestWp - secondWp) >= 11.5 && secondWp < 56.0 && bestWp >= 50.0 && bestWp <= 92.0 && wpBefore < 76.0;
      if (onlyGoodMove || sharpConv) return '!';
      if (wpBefore < 62.0 && (secondWp == null || secondWp < 62.0 || (wpBefore <= 53.0 && !isCapture))) {
        const punished = (bestWp - wpBefore) >= 11.0 && secondWp != null && (bestWp - secondWp) >= 3.0;
        const savedLost = wpBefore < 32.0 && (bestWp - wpBefore) >= 20.0 && playedWpAfter >= 48.0;
        const defKick = attacksPiece && (bestWp - wpBefore) >= 7.0 && playedWpAfter >= 56.0 && (secondWp == null || secondWp <= bestWp);
        const critFollow = prevCritical && !isCapture && bestCp != null && bestCp >= 0 && secondWp != null && (bestWp - secondWp) >= 3.0 && secondWp < 47.5;
        const escaped = wpBefore < 44.0 && playedWpAfter >= 51.0 && secondWp != null && (bestWp - secondWp) >= 3.0;
        if (punished || savedLost || defKick || critFollow || escaped) return '!';
      }
    }
  }

  if (isBest && !repeatsPosition) return '+++';
  if (effLoss <= excT) return '++';
  return '+';
}

export function classifyLegacy({ loss, isBest, playedWpAfter, bestWp, secondWp, sacrifice, wpBefore, lenient = false, underpromoBrilliant = false, elo = 2000, ratingAdjusted = false }) {
  const s = ratingAdjusted ? ratingThresholdScale(elo) : 1.0;
  const excT = 2.0 * s;
  const inaccT = 5.0 * s;
  const mistT = 10.0 * s;
  const blunT = 20.0 * s;
  if (loss > inaccT && bestWp >= 70 && playedWpAfter >= 30 && playedWpAfter < 60) return 'miss';
  if (loss > blunT) return '??';
  if (loss > mistT) return '?';
  if (loss > inaccT) return '?!';
  let [maxL, minA, maxB] = lenient ? [5, 35, 95] : [2, 45, 90];
  if (ratingAdjusted) {
    maxL = maxL * s;
    minA = Math.max(25.0, Math.min(55.0, minA - (s - 1.0) * 18.0));
  }
  if ((sacrifice && loss <= maxL && playedWpAfter >= minA && wpBefore < maxB) || (underpromoBrilliant && loss <= maxL && playedWpAfter >= minA)) return '!!';
  if (isBest && secondWp != null && bestWp - secondWp >= 15 && wpBefore < 90) return '!';
  if (isBest) return '+++';
  if (loss <= excT) return '++';
  return '+';
}

// -----------------------------------------------------------------------------
// 1:1 port of fairplay.py: Multi-signal Cheater Probability estimator
// -----------------------------------------------------------------------------
function interpCurve(x, anchors) {
  if (x <= anchors[0][0]) return anchors[0][1];
  for (let i = 0; i < anchors.length - 1; i++) {
    const [x0, y0] = anchors[i];
    const [x1, y1] = anchors[i + 1];
    if (x <= x1) return y0 + ((y1 - y0) * (x - x0)) / Math.max(1e-9, x1 - x0);
  }
  return anchors[anchors.length - 1][1];
}

const EXP_ACC_ANCHORS = [
  [400, 52], [600, 58], [1000, 67], [1400, 74], [1800, 81], [2200, 87], [2600, 92], [2900, 94.5], [3200, 96],
];
const ACC_SD_ANCHORS = [
  [400, 12.5], [800, 11], [1200, 9.5], [1600, 8.2], [2000, 6.8], [2400, 5.5], [2800, 4.5], [3200, 4.0],
];
const EXP_TOP1_ANCHORS = [
  [400, 0.22], [600, 0.27], [1000, 0.34], [1400, 0.41], [1800, 0.48], [2200, 0.55], [2600, 0.61], [2900, 0.65], [3200, 0.68],
];

const clampFp = (v, lo, hi) => (v < lo ? lo : v > hi ? hi : v);
const sigmoidFp = (z) => 1.0 / (1.0 + Math.exp(-clampFp(z, -20, 20)));

function parseValidEloFp(val) {
  if (val == null) return null;
  const s = String(val).trim();
  if (!s || s === '?') return null;
  const n = Math.trunc(Number(s));
  return Number.isFinite(n) && n >= 100 && n <= 3500 ? n : null;
}

function isTop1MatchFp(r) {
  const sym = String(r.symbol || '').trim();
  if (sym === '+++' || sym === '!' || sym === '!!') return true;
  return Number(r.loss ?? 100) <= 0.4;
}

function decisionWeightFp(r) {
  const eb = r.cpBefore;
  if (eb == null) return 1.0;
  return Math.abs(Number(eb)) > 650 ? 0.25 : 1.0;
}

function gapCpFp(r) {
  if (r.secondCp == null || r.bestCp == null) return null;
  return Math.max(0, Number(r.bestCp) - Number(r.secondCp));
}

function analyzeTimingFp(nonBook, effectiveElo, decisionAcc) {
  const times = [];
  for (const r of nonBook) {
    const mt = r.moveTime;
    if (mt == null || !Number.isFinite(Number(mt)) || Number(mt) < 0) continue;
    times.push([r, Number(mt)]);
  }
  if (times.length < 6) {
    return {
      timingAvailable: false,
      timingCount: times.length,
      timingCv: null,
      timingAnomaly: 0,
      flatCadence: false,
      relayBand: false,
      complexityMismatch: false,
      medianTime: null,
    };
  }
  const vals = times.map(([, t]) => t);
  const mean = vals.reduce((a, b) => a + b, 0) / vals.length;
  const variance = vals.reduce((a, b) => a + (b - mean) ** 2, 0) / vals.length;
  const cv = mean > 1e-6 ? Math.sqrt(variance) / mean : 1.0;
  const sv = [...vals].sort((a, b) => a - b);
  const mid = Math.floor(sv.length / 2);
  const median = sv.length % 2 === 1 ? sv[mid] : 0.5 * (sv[mid - 1] + sv[mid]);

  const flatCadence = mean >= 2.0 && cv < 0.38;
  const cvScore = mean >= 2.0 && cv < 0.45 ? clampFp((0.45 - cv) / 0.28, 0, 1) * 1.6 : 0;

  let bandRatio = 0;
  let bandScore = 0;
  if (median >= 2.5 && median <= 12.0) {
    const lo = median * 0.75;
    const hi = median * 1.25;
    bandRatio = vals.filter((v) => v >= lo && v <= hi).length / vals.length;
    bandScore = clampFp((bandRatio - 0.58) / 0.30, 0, 1) * 1.15;
  }
  const relayBand = median >= 2.5 && median <= 12.0 && bandRatio >= 0.65;

  let forcedSlow = 0;
  let sharpFast = 0;
  let sharpTotal = 0;
  for (const [r, mt] of times) {
    if (String(r.symbol || '').trim() === 'forced' && mt >= 3.0) forcedSlow += 1;
    const gap = gapCpFp(r);
    if (gap != null && gap >= 120 && isTop1MatchFp(r)) {
      sharpTotal += 1;
      if (mt < 1.8 && effectiveElo < 1900) sharpFast += 1;
    }
  }
  const complexityMismatch = forcedSlow >= 1 || (sharpTotal >= 2 && sharpFast / sharpTotal >= 0.65);
  let mismatchScore = forcedSlow >= 1 ? Math.min(0.9, 0.55 * forcedSlow) : 0;
  if (sharpTotal >= 2 && sharpFast / sharpTotal >= 0.55) {
    mismatchScore += clampFp((sharpFast / sharpTotal - 0.45) / 0.45, 0, 1) * 1.1;
  }

  const rawAnomaly = clampFp(cvScore + bandScore + mismatchScore, 0, 3.2);
  const perfGate = clampFp((decisionAcc - 74.0) / 16.0, 0, 1);
  return {
    timingAvailable: true,
    timingCount: times.length,
    timingCv: Number(cv.toFixed(3)),
    timingAnomaly: Number((rawAnomaly * perfGate).toFixed(3)),
    flatCadence: flatCadence && perfGate > 0.25,
    relayBand: relayBand && perfGate > 0.25,
    complexityMismatch: complexityMismatch && perfGate > 0.25,
    medianTime: Number(median.toFixed(2)),
  };
}

function detectToggleStreakFp(decisions, effectiveElo) {
  const n = decisions.length;
  if (n < 10 || effectiveElo >= 2200) return [false, 0, 0];
  const flags = decisions.map((r) => (isTop1MatchFp(r) ? 1 : 0));
  const losses = decisions.map((r) => Math.max(0, Number(r.loss || 0)));
  let bestLen = 0;
  let bestMatch = 0;
  for (let s = 0; s < n; s++) {
    for (let e = s + 10; e <= n; e++) {
      const len = e - s;
      let lSum = 0;
      let mSum = 0;
      for (let k = s; k < e; k++) {
        lSum += losses[k];
        mSum += flags[k];
      }
      const avgLoss = lSum / len;
      const mRate = mSum / len;
      if (mRate >= 0.85 && avgLoss < 1.0 && (len > bestLen || (len === bestLen && mRate > bestMatch))) {
        bestLen = len;
        bestMatch = mRate;
      }
    }
  }
  return [bestLen >= 10, bestLen, Number((bestMatch * 100).toFixed(1))];
}

function riskLevelForFp(prob) {
  if (prob == null) return 'insufficient';
  if (prob >= 70) return 'high';
  if (prob >= 40) return 'elevated';
  if (prob >= 20) return 'moderate';
  return 'low';
}

function analyzeCheaterSide(moves, color, actualElo) {
  const mine = moves.filter((r) => r && r.color === color && r.analysed);
  const nonBook = mine.filter((r) => !r.book && String(r.symbol || '').trim() !== '/');
  const decisions = nonBook.filter((r) => String(r.symbol || '').trim() !== 'forced');
  const nDec = decisions.length;
  const effectiveElo = actualElo != null ? actualElo : 1500;
  const eloWeight = actualElo != null ? 1.0 : 0.72;

  if (nDec < 4) {
    return {
      probability: null,
      riskLevel: 'insufficient',
      actualElo,
      effectiveElo,
      decisionMoves: nDec,
      decisionAcc: null,
      top1MatchPct: null,
      expectedTop1Pct: Number((interpCurve(effectiveElo, EXP_TOP1_ANCHORS) * 100).toFixed(1)),
      ipr: null,
      timingAvailable: false,
      timingCv: null,
      timingAnomaly: 0,
      toggleDetected: false,
      toggleStreakLen: 0,
      factors: [],
    };
  }

  const weights = decisions.map(decisionWeightFp);
  const wSum = Math.max(1e-6, weights.reduce((a, b) => a + b, 0));
  const decisionAcc = clampFp(
    decisions.reduce((acc, r, idx) => acc + weights[idx] * rawMoveAccuracy(r.loss || 0, null, null, false), 0) / wSum,
    0,
    100,
  );
  const ipr = ratingFromAccuracy(decisionAcc);

  const expAcc = interpCurve(effectiveElo, EXP_ACC_ANCHORS);
  const accSd = interpCurve(effectiveElo, ACC_SD_ANCHORS);
  const zAcc = (decisionAcc - expAcc) / Math.max(3.5, accSd);
  const iprGap = ipr - effectiveElo;

  let wEff = 0;
  let matchSum = 0;
  let sharpMatches = 0;
  let sharpTotal = 0;
  decisions.forEach((r, idx) => {
    const gap = gapCpFp(r);
    const isSharp = gap != null && gap >= 80;
    const mw = weights[idx] * (isSharp ? 1.35 : 1.0);
    const matched = isTop1MatchFp(r);
    wEff += mw;
    if (matched) matchSum += mw;
    if (isSharp) {
      sharpTotal += 1;
      if (matched) sharpMatches += 1;
    }
  });
  wEff = Math.max(1e-6, wEff);
  const top1Rate = matchSum / wEff;
  const expTop1 = interpCurve(effectiveElo, EXP_TOP1_ANCHORS);
  const top1Sd = Math.sqrt(Math.max(1e-4, expTop1 * (1 - expTop1)) / Math.max(4, wEff));
  const zMatch = (top1Rate - expTop1) / Math.max(0.04, top1Sd);

  let sharpBonus = 0;
  if (sharpTotal >= 4) {
    const sharpRate = sharpMatches / sharpTotal;
    if (sharpRate > expTop1 + 0.22) sharpBonus = clampFp((sharpRate - expTop1 - 0.18) * 3.0, 0, 1.4);
  }

  const [toggleDetected, toggleLen, toggleMatchPct] = detectToggleStreakFp(decisions, effectiveElo);
  let toggleBonus = 0;
  if (toggleDetected) {
    const ef = clampFp((2200 - effectiveElo) / 900, 0.35, 1.35);
    const lf = clampFp((toggleLen - 8) / 8, 0.6, 1.5);
    toggleBonus = 2.1 * ef * lf;
  }

  const blunders = decisions.filter((r) => String(r.symbol || '').trim() === '??').length;
  const mistakes = decisions.filter((r) => String(r.symbol || '').trim() === '?').length;
  let blunderDampen = 0;
  if (!toggleDetected) {
    if (blunders >= 2) blunderDampen = Math.min(2.6, 1.15 * blunders + 0.35 * mistakes);
    else if (blunders === 1 && mistakes >= 2) blunderDampen = 1.25;
    else if (blunders === 1 && decisionAcc < 88) blunderDampen = 0.65;
  }

  const timing = analyzeTimingFp(nonBook, effectiveElo, decisionAcc);
  const sampleConf = nDec / (nDec + 14.0);
  const accContrib = Math.max(-1.6, zAcc * 1.15) * eloWeight;
  const matchContrib = Math.max(-1.4, zMatch * 0.92) * eloWeight;
  const iprBonus = iprGap >= 600 ? clampFp((iprGap - 500) / 550, 0, 2.2) * eloWeight : 0;
  const synergy = zAcc >= 2.0 && zMatch >= 1.8 && decisionAcc >= 89 ? 1.35 * eloWeight : 0;
  let rawEv = accContrib + matchContrib + iprBonus + sharpBonus + toggleBonus + timing.timingAnomaly * 1.15 + synergy - blunderDampen;
  if (effectiveElo >= 2450 && !timing.flatCadence && !timing.complexityMismatch) rawEv -= 0.75;

  const prob = clampFp(sigmoidFp(-3.4 + sampleConf * rawEv) * 100.0, 0.1, 99.5);
  const factors = [];
  if (iprGap >= 400) factors.push({ code: 'ipr_spike', ipr, elo: effectiveElo });
  if (top1Rate - expTop1 >= 0.18) factors.push({ code: 'high_match', pct: Number((top1Rate * 100).toFixed(1)), exp: Number((expTop1 * 100).toFixed(1)) });
  if (toggleDetected) factors.push({ code: 'toggle_streak', len: toggleLen, pct: toggleMatchPct });
  if (timing.flatCadence) factors.push({ code: 'flat_clock', cv: timing.timingCv });
  if (timing.relayBand) factors.push({ code: 'relay_band', med: timing.medianTime });
  if (timing.complexityMismatch) factors.push({ code: 'clock_mismatch' });
  if (blunders >= 2 && !toggleDetected) factors.push({ code: 'human_errors', n: blunders });

  return {
    probability: Number(prob.toFixed(1)),
    riskLevel: riskLevelForFp(prob),
    actualElo,
    effectiveElo,
    decisionMoves: nDec,
    decisionAcc: Number(decisionAcc.toFixed(1)),
    top1MatchPct: Number((top1Rate * 100).toFixed(1)),
    expectedTop1Pct: Number((expTop1 * 100).toFixed(1)),
    ipr,
    timingAvailable: timing.timingAvailable,
    timingCv: timing.timingCv,
    timingAnomaly: timing.timingAnomaly,
    toggleDetected,
    toggleStreakLen: toggleLen,
    factors,
  };
}

export function computeCheaterProbability(moves, headers = {}, whiteElo = null, blackElo = null) {
  const wElo = parseValidEloFp(whiteElo ?? headers?.WhiteElo ?? headers?.WhiteRating);
  const bElo = parseValidEloFp(blackElo ?? headers?.BlackElo ?? headers?.BlackRating);
  return {
    w: analyzeCheaterSide(moves || [], 'w', wElo),
    b: analyzeCheaterSide(moves || [], 'b', bElo),
  };
}

function findHangingCaptures(boardAfter, victimSide) {
  const opp = victimSide === 'w' ? 'b' : 'w';
  if (boardAfter.turn() !== opp) return [];
  const out = [];
  for (const mv of boardAfter.moves({ verbose: true })) {
    if (!mv.captured) continue;
    const vVal = PIECE_VAL[mv.captured] || 0;
    const aVal = PIECE_VAL[mv.piece] || 0;
    if (vVal < 3) continue;
    const undef = !boardAfter.isAttacked(mv.to, victimSide);
    if (undef || aVal < vVal) out.push({ from: mv.from, to: mv.to, val: vVal * 10 + (undef ? 5 : 0) });
  }
  out.sort((a, b) => b.val - a.val);
  return out;
}

export function computeTacticalArrows(fenBefore, moveUci, symbol, bestUci = '', afterPvUci = [], trickyThreat = '') {
  if (!fenBefore || !moveUci) return [];
  let bBefore;
  let bAfter;
  try {
    bBefore = new Chess(fenBefore);
    bAfter = new Chess(fenBefore);
    bAfter.move({ from: moveUci.slice(0, 2), to: moveUci.slice(2, 4), promotion: moveUci.length > 4 ? moveUci[4] : undefined });
  } catch {
    return [];
  }
  const mover = bBefore.turn();
  const opp = mover === 'w' ? 'b' : 'w';
  const toSq = moveUci.slice(2, 4);
  const bestPair = bestUci && bestUci.length >= 4 && bestUci !== moveUci ? `${bestUci.slice(0, 2)}-${bestUci.slice(2, 4)}` : '';

  const arrows = [];
  const seen = new Set();
  const addArrow = (from, to, kind) => {
    if (!from || !to || from === to) return;
    const pair = `${from}-${to}`;
    if (bestPair && pair === bestPair) return;
    if (!seen.has(pair) && arrows.length < 4) {
      seen.add(pair);
      arrows.push({ from, to, kind });
    }
  };

  if (['?!', '?', '??', 'miss'].includes(symbol)) {
    if (afterPvUci && afterPvUci.length > 0 && afterPvUci[0].length >= 4) {
      const rf = afterPvUci[0].slice(0, 2);
      const rt = afterPvUci[0].slice(2, 4);
      addArrow(rf, rt, 'threat');
      try {
        const bRef = new Chess(bAfter.fen());
        bRef.move({ from: rf, to: rt, promotion: afterPvUci[0].length > 4 ? afterPvUci[0][4] : undefined });
        for (const fsq of findForkTargets(bRef, rt, opp).slice(0, 2)) {
          addArrow(rt, fsq, 'threat_sub');
        }
      } catch { /* ignore */ }
    }
    for (const hc of findHangingCaptures(bAfter, mover).slice(0, 2)) {
      addArrow(hc.from, hc.to, 'threat');
    }
  }

  if (symbol === '!?' && trickyThreat) {
    try {
      const parts = bAfter.fen().split(' ');
      parts[1] = mover;
      parts[3] = '-';
      const bn = new Chess(parts.join(' '));
      const tmv = bn.move(trickyThreat);
      if (tmv) addArrow(tmv.from, tmv.to, 'idea');
    } catch { /* ignore */ }
  }

  if (['!!', '!', '!?', '+++', '++', '+'].includes(symbol)) {
    const forks = findForkTargets(bAfter, toSq, mover);
    if (forks.length >= 2) {
      for (const fsq of forks.slice(0, 3)) addArrow(toSq, fsq, 'idea');
    } else {
      const pinSq = findPinOrSkewerTarget(bAfter, toSq, mover);
      if (pinSq) addArrow(toSq, pinSq, 'idea');
    }
  }
  return arrows;
}

function pickVariant(seedStr, list) {
  let h = 0;
  for (let i = 0; i < seedStr.length; i++) h = (h * 31 + seedStr.charCodeAt(i)) >>> 0;
  return list[h % list.length];
}

export function explainMove({ fenBefore, uci, san, symbol, bestSan, afterPvSan = [], trickyType = '', trickyThreat = '', ply = 1, openingName = '' }) {
  let bAfter;
  try {
    bAfter = new Chess(fenBefore);
    bAfter.move({ from: uci.slice(0, 2), to: uci.slice(2, 4), promotion: uci.length > 4 ? uci[4] : undefined });
  } catch {
    return trWeb('exp.played', { san });
  }
  if (bAfter.isCheckmate()) return trWeb('exp.checkmate', { san });
  if (bAfter.isStalemate()) return trWeb('exp.stalemate', { san });
  if (bAfter.isThreefoldRepetition()) return trWeb('exp.threefold', { san });
  if (bAfter.isInsufficientMaterial()) return trWeb('exp.insufficient', { san });
  if (bAfter.isDraw()) return trWeb('exp.draw', { san });
  if (symbol === '/') {
    return openingName
      ? trWeb('exp.book_named', { san, opening: openingName })
      : trWeb('exp.book', { san });
  }
  if (symbol === 'forced') return trWeb('exp.forced', { san });

  const mover = bAfter.turn() === 'w' ? 'b' : 'w';
  const oppLabel = trWeb(mover === 'w' ? 'side.black' : 'side.white');
  const forks = findForkTargets(bAfter, uci.slice(2, 4), mover);
  const hanging = findHangingCaptures(bAfter, mover);

  if (symbol === '!!') {
    return pickVariant(uci + ply, [
      trWeb('exp.brilliant_1', { san }),
      trWeb('exp.brilliant_2', { san }),
    ]);
  }
  if (symbol === '!') {
    return pickVariant(uci + ply, [
      trWeb('exp.great_1', { san }),
      trWeb('exp.great_2', { san }),
    ]);
  }
  if (symbol === '!?') {
    const why =
      trickyType === 'mate_threat'
        ? (trickyThreat ? trWeb('exp.tricky_mate_sq', { threat: trickyThreat }) : trWeb('exp.tricky_mate'))
        : trickyType === 'sacrifice'
          ? trWeb('exp.tricky_sac')
          : trickyType === 'fork'
            ? trWeb('exp.tricky_fork')
            : trWeb('exp.tricky_default');
    const topNote = bestSan && bestSan !== san ? trWeb('exp.tricky_top', { best: bestSan }) : '';
    return trWeb('exp.tricky', { san, why, top: topNote });
  }
  if (symbol === '+++' || symbol === '++' || symbol === '+') {
    const motif = forks.length >= 2
      ? trWeb('exp.motif_fork', { targets: forks.join(' / ') })
      : bAfter.inCheck()
        ? trWeb('exp.motif_check')
        : '';
    if (symbol === '+++') {
      return pickVariant(uci + ply, [
        trWeb('exp.best_1', { san, motif }),
        trWeb('exp.best_2', { san, opp: oppLabel, motif }),
        trWeb('exp.best_3', { san, motif }),
      ]);
    }
    if (symbol === '++') {
      return pickVariant(uci + ply, [
        trWeb('exp.excellent_1', { san, motif }),
        trWeb('exp.excellent_2', { san, motif }),
      ]);
    }
    const sharper = bestSan && bestSan !== san ? trWeb('exp.good_sharper', { best: bestSan }) : '';
    return pickVariant(uci + ply, [
      trWeb('exp.good_1', { san, sharper }),
      trWeb('exp.good_2', { san, alt: bestSan || trWeb('exp.another_cont') }),
    ]);
  }

  const refStr = afterPvSan && afterPvSan.length ? trWeb('exp.refutation', { pv: afterPvSan.slice(0, 3).join(' ') }) : '';
  const hangStr = hanging.length ? trWeb('exp.hanging', { sq: hanging[0].to }) : '';
  const bestNote = bestSan && bestSan !== san ? trWeb('exp.best_was', { best: bestSan }) : '';

  if (symbol === 'miss') return trWeb('exp.miss', { san, best: bestNote, hang: hangStr });
  if (symbol === '?!') {
    return pickVariant(uci + ply, [
      trWeb('exp.inacc_1', { san, hang: hangStr, best: bestNote }),
      trWeb('exp.inacc_2', { san, opp: oppLabel, best: bestNote }),
    ]);
  }
  if (symbol === '?') return trWeb('exp.mistake', { san, hang: hangStr, ref: refStr, best: bestNote });
  if (symbol === '??') return trWeb('exp.blunder', { san, hang: hangStr, ref: refStr, best: bestNote });
  return trWeb('exp.played_best', { san, best: bestNote });
}
