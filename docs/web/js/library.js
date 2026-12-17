import { Chess } from '../vendor/chess.js';
import {
  BRILLIANT_CATEGORIES,
  MOVE_STAT_KEYS,
  TRICKY_CATEGORIES,
  brilliantCategory,
  summarizeAccuracy,
} from './classify.js';

const STORAGE_KEY = 'holly_chess_analyzer_library_v1';

function djb2Hash(str) {
  let h = 5381;
  for (let i = 0; i < str.length; i++) {
    h = ((h << 5) + h + str.charCodeAt(i)) >>> 0;
  }
  return h.toString(16);
}

export function gameKey(headers, movesSan) {
  return djb2Hash(
    [
      (headers.White || '?').trim(),
      (headers.Black || '?').trim(),
      (headers.Date || '').trim(),
      (headers.FEN || '').trim(),
      movesSan.join(' '),
    ].join('|'),
  );
}

export function resolveUserColor(white, black, playerName = '', fallback = 'white') {
  const fb = String(fallback || 'white').toLowerCase() === 'black' ? 'black' : 'white';
  const pname = String(playerName || '').trim().toLowerCase();
  const w = String(white || '').trim().toLowerCase();
  const b = String(black || '').trim().toLowerCase();
  if (pname) {
    if (w === pname && b !== pname) return { color: 'white', matched: true };
    if (b === pname && w !== pname) return { color: 'black', matched: true };
    if (w.includes(pname) && !b.includes(pname)) return { color: 'white', matched: true };
    if (b.includes(pname) && !w.includes(pname)) return { color: 'black', matched: true };
  }
  return { color: fb, matched: false };
}

function extractOutcome(result, termination = '', results = []) {
  const res = String(result || '*').trim();
  const term = String(termination || '').trim().toLowerCase();
  if (res === '1-0' || res === '0-1') {
    const winner = res === '1-0' ? 'white' : 'black';
    const loser = res === '1-0' ? 'black' : 'white';
    let isMate = term.includes('checkmate');
    if (!isMate && results.length > 0) {
      const last = results[results.length - 1];
      if ((last.san || '').trim().endsWith('#')) {
        isMate = true;
      } else if (last.fenAfter) {
        try {
          isMate = new Chess(last.fenAfter).isCheckmate();
        } catch {
          isMate = false;
        }
      }
    }
    if (isMate) return { kind: 'checkmate', winner, loser };
    if (term.includes('abandon')) return { kind: 'abandon', winner, loser };
    if (term.includes('time') || term.includes('flag')) return { kind: 'timeout', winner, loser };
    return { kind: 'resign', winner, loser };
  }
  if (
    res === '1/2-1/2' ||
    ['draw', 'stalemate', 'repetition', 'insufficient', 'agreement', 'fifty', '50-move'].some((k) => term.includes(k))
  ) {
    return { kind: 'draw', winner: null, loser: null };
  }
  return { kind: 'unfinished', winner: null, loser: null };
}

export class WebGameLibrary {
  constructor() {
    this._games = this._readAll();
  }

  _readAll() {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      const parsed = raw ? JSON.parse(raw) : [];
      return Array.isArray(parsed) ? parsed : [];
    } catch {
      return [];
    }
  }

  _writeAll() {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(this._games));
    } catch {
      /* ignore quota errors */
    }
  }

  save({ headers = {}, pgn = '', results = [], title = '', userColor = null, playerName = '' }) {
    const movesSan = results.map((r) => r.san || '');
    const key = gameKey(headers, movesSan);
    const white = headers.White || 'White';
    const black = headers.Black || 'Black';
    const result = headers.Result || '*';
    const date = headers.Date || '';
    const termination = headers.Termination || '';
    let eco = headers.ECO || '';
    let opening = headers.Opening || '';
    for (const r of results) {
      if (r.openingName) {
        eco = r.eco || eco;
        opening = r.openingName;
      }
    }

    const acc = summarizeAccuracy(results);
    const resolved =
      userColor === 'white' || userColor === 'black'
        ? userColor
        : resolveUserColor(white, black, playerName, 'white').color;

    const existingIdx = this._games.findIndex((g) => g.key === key);
    const existing = existingIdx >= 0 ? this._games[existingIdx] : null;
    const resolvedTitle =
      String(title || '').trim() ||
      (existing && existing.title) ||
      `${white} vs ${black}`;

    const id = existing ? existing.id : Date.now() + Math.floor(Math.random() * 1000);
    const now = new Date().toISOString().slice(0, 16).replace('T', ' ');

    const entry = {
      id,
      key,
      saved_at: now,
      title: resolvedTitle,
      white,
      black,
      result,
      termination,
      date,
      eco,
      opening,
      moves: Math.ceil(results.length / 2),
      white_acc: acc.w.overall,
      black_acc: acc.b.overall,
      user_color: resolved,
      favorite: existing ? !!existing.favorite : false,
      pgn,
      results,
    };

    if (existingIdx >= 0) this._games[existingIdx] = entry;
    else this._games.unshift(entry);
    this._writeAll();
    return entry;
  }

  rename(id, newTitle) {
    const clean = String(newTitle || '').trim();
    if (!clean) return;
    const item = this._games.find((g) => g.id === id);
    if (item) {
      item.title = clean;
      this._writeAll();
    }
  }

  toggleFavorite(id) {
    const item = this._games.find((g) => g.id === id);
    if (!item) return false;
    item.favorite = !item.favorite;
    this._writeAll();
    return item.favorite;
  }

  toggleUserColor(id) {
    const item = this._games.find((g) => g.id === id);
    if (!item) return 'white';
    item.user_color = item.user_color === 'black' ? 'white' : 'black';
    this._writeAll();
    return item.user_color;
  }

  delete(id) {
    this._games = this._games.filter((g) => g.id !== id);
    this._writeAll();
  }

  getById(id) {
    return this._games.find((g) => g.id === id) || null;
  }

  list({ search = '', playerName = '', favoritesOnly = false, sortBy = 'recent' } = {}) {
    const q = String(search || '').trim().toLowerCase();
    const out = [];

    for (const g of this._games) {
      if (favoritesOnly && !g.favorite) continue;
      if (
        q &&
        ![g.title, g.white, g.black, g.opening, g.eco]
          .map((x) => String(x || '').toLowerCase())
          .some((x) => x.includes(q))
      ) {
        continue;
      }

      const ucObj = resolveUserColor(g.white, g.black, playerName, g.user_color || 'white');
      const uc = ucObj.color;
      const results = g.results || [];

      let bw = 0, bb = 0, tw = 0, tb = 0;
      const bCatsW = Object.fromEntries(BRILLIANT_CATEGORIES.map((c) => [c, 0]));
      const bCatsB = Object.fromEntries(BRILLIANT_CATEGORIES.map((c) => [c, 0]));
      const tCatsW = Object.fromEntries(TRICKY_CATEGORIES.map((c) => [c, 0]));
      const tCatsB = Object.fromEntries(TRICKY_CATEGORIES.map((c) => [c, 0]));
      const mcW = Object.fromEntries(MOVE_STAT_KEYS.map((k) => [k, 0]));
      const mcB = Object.fromEntries(MOVE_STAT_KEYS.map((k) => [k, 0]));

      for (const r of results) {
        const sym = (r.symbol || '').trim();
        const isW = r.color === 'w';
        if (sym in mcW) {
          if (isW) mcW[sym] += 1;
          else mcB[sym] += 1;
        }
        if (sym === '!!') {
          const cat = r.brilliantType || (r.fenBefore && r.uci ? brilliantCategory(r.fenBefore, r.uci) : 'knight');
          if (isW) { bw += 1; bCatsW[cat] = (bCatsW[cat] || 0) + 1; }
          else { bb += 1; bCatsB[cat] = (bCatsB[cat] || 0) + 1; }
        } else if (sym === '!?') {
          const cat = r.trickyType || 'trap';
          if (isW) { tw += 1; tCatsW[cat] = (tCatsW[cat] || 0) + 1; }
          else { tb += 1; tCatsB[cat] = (tCatsB[cat] || 0) + 1; }
        }
      }

      const outcome = extractOutcome(g.result, g.termination, results);

      out.push({
        ...g,
        user_color: uc,
        brilliant_total: bw + bb,
        brilliant_yours: uc === 'black' ? bb : bw,
        brilliant_opponent: uc === 'black' ? bw : bb,
        tricky_total: tw + tb,
        tricky_yours: uc === 'black' ? tb : tw,
        tricky_opponent: uc === 'black' ? tw : tb,
        brilliant_breakdown_yours: uc === 'black' ? bCatsB : bCatsW,
        tricky_breakdown_yours: uc === 'black' ? tCatsB : tCatsW,
        move_counts_yours: uc === 'black' ? mcB : mcW,
        outcome_kind: outcome.kind,
        outcome_winner: outcome.winner,
        outcome_loser: outcome.loser,
      });
    }

    if (sortBy === 'most_brilliant') {
      out.sort((a, b) => (b.brilliant_yours - a.brilliant_yours) || (b.brilliant_total - a.brilliant_total) || (b.id - a.id));
    } else if (sortBy === 'opponent_brilliant') {
      out.sort((a, b) => (b.brilliant_opponent - a.brilliant_opponent) || (b.brilliant_total - a.brilliant_total) || (b.id - a.id));
    } else if (sortBy === 'tricky_yours_to_opp') {
      const rank = (x) => (x.tricky_yours > 0 ? 1 : x.tricky_opponent === 0 ? 0 : -1);
      out.sort(
        (a, b) =>
          (rank(b) - rank(a)) ||
          ((b.tricky_yours - b.tricky_opponent) - (a.tricky_yours - a.tricky_opponent)) ||
          (b.tricky_yours - a.tricky_yours) ||
          (a.tricky_opponent - b.tricky_opponent) ||
          (b.id - a.id),
      );
    } else if (sortBy === 'most_tricky') {
      out.sort((a, b) => (b.tricky_yours - a.tricky_yours) || (b.tricky_total - a.tricky_total) || (b.id - a.id));
    }

    return out;
  }

  static aggregateStats(rows) {
    const movesYours = Object.fromEntries(MOVE_STAT_KEYS.map((k) => [k, 0]));
    const stats = {
      movesYours,
      checkmated_opp: 0,
      checkmated_you: 0,
      draws: 0,
      resigned_opp: 0,
      resigned_you: 0,
      abandoned_opp: 0,
      abandoned_you: 0,
      timeout_opp: 0,
      timeout_you: 0,
    };
    for (const r of rows) {
      for (const k of MOVE_STAT_KEYS) {
        movesYours[k] += Number((r.move_counts_yours || {})[k] || 0);
      }
      const uc = (r.user_color || 'white').toLowerCase();
      const k = r.outcome_kind;
      if (k === 'checkmate') {
        if (r.outcome_loser === uc) stats.checkmated_you += 1;
        else if (r.outcome_winner === uc) stats.checkmated_opp += 1;
      } else if (k === 'draw') {
        stats.draws += 1;
      } else if (k === 'resign') {
        if (r.outcome_loser === uc) stats.resigned_you += 1;
        else if (r.outcome_winner === uc) stats.resigned_opp += 1;
      } else if (k === 'abandon') {
        if (r.outcome_loser === uc) stats.abandoned_you += 1;
        else if (r.outcome_winner === uc) stats.abandoned_opp += 1;
      } else if (k === 'timeout') {
        if (r.outcome_loser === uc) stats.timeout_you += 1;
        else if (r.outcome_winner === uc) stats.timeout_opp += 1;
      }
    }
    return stats;
  }
}
