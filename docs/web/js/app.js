import { Chess } from '../vendor/chess.js';
import {
  MOVE_STAT_KEYS,
  PIECE_VAL,
  SYMBOL_INFO,
  brilliantCategory,
  classifyLegacy,
  classifyModern,
  computeCheaterProbability,
  computeTacticalArrows,
  detectTrickyGeometry,
  evalBarPct,
  expectedPointsPct,
  explainMove,
  formatEvalText,
  isBrilliantUnderpromotion,
  isSacrifice,
  lookupOpening,
  ratingFromAccuracy,
  resolveRatingSystem,
  summarizeAccuracy,
  toCanonicalElo,
} from './classify.js?v=1.20.1';
import { StockfishWasmEngine } from './engine.js?v=1.20.1';
import { WebGameLibrary } from './library.js?v=1.20.1';
import { applyDomTranslations, getStoredLanguage, populateLanguageSelect, trWeb } from './web_i18n.js?v=1.22.1';

const SAMPLE_TRICKY_PGN = `[Event "Blackburne Shilling Trap Demo"]
[Site "Holly's Chess Analyzer Web"]
[Date "2026.12.17"]
[White "Greedy Player"]
[Black "Tricky Tactician"]
[WhiteElo "1350"]
[BlackElo "1420"]
[TimeControl "300+0"]
[Result "0-1"]
[Termination "Tricky Tactician won by checkmate"]

1. e4 {[%clk 0:04:58]} e5 {[%clk 0:04:57]} 2. Nf3 {[%clk 0:04:55]} Nc6 {[%clk 0:04:53]} 3. Bc4 {[%clk 0:04:50]} Nd4 {[%clk 0:04:48]} 4. Nxe5 {[%clk 0:04:42]} Qg5 {[%clk 0:04:44]} 5. Nxf7 {[%clk 0:04:33]} Qxg2 {[%clk 0:04:40]} 6. Rf1 {[%clk 0:04:19]} Qxe4+ {[%clk 0:04:36]} 7. Be2 {[%clk 0:04:11]} Nf3# {[%clk 0:04:32]} 0-1`;

const BOARD_THEMES = {
  black_white: { light: '#f0f0f0', dark: '#262626', cLight: '#4a4a4a', cDark: '#d4d4d4' },
  inkwell_dark: { light: '#8b93a6', dark: '#363d4d', cLight: '#282d3a', cDark: '#cfd6e6' },
  green: { light: '#eeeed2', dark: '#769656', cLight: '#5c7a40', cDark: '#eeeed2' },
  blue: { light: '#dee3e6', dark: '#6d8da6', cLight: '#496882', cDark: '#eef2f6' },
  wood: { light: '#ebd5b3', dark: '#a97950', cLight: '#734b2b', cDark: '#f5e6cc' },
};

const PIECE_ASSET = {
  wp: 'white-pawn.png', wn: 'white-knight.png', wb: 'white-bishop.png',
  wr: 'white-rook.png', wq: 'white-queen.png', wk: 'white-king.png',
  bp: 'black-pawn.png', bn: 'black-knight.png', bb: 'black-bishop.png',
  br: 'black-rook.png', bq: 'black-queen.png', bk: 'black-king.png',
};

const SETTINGS_KEY = 'holly_chess_analyzer_web_settings_v1';
const RATING_SYSTEM_PROMPT_KEY = 'hca_rating_system_prompt_v118_shown';
const RATING_PROMPT_KEY = 'hca_rating_adj_prompt_v117_shown';

const ELO_KV_RE = /(?:\[\s*(WhiteElo|BlackElo|WhiteRating|BlackRating|Elo|Rating)\s+"(\d{3,4})"\s*\]|\b(WhiteElo|BlackElo|WhiteRating|BlackRating|Elo|Rating)\s*[:=]\s*(\d{3,4})\b)/gi;
const CLK_RE = /\[%clk\s+(?:(\d+):)?(\d+):(\d+(?:\.\d+)?)\]/i;
const EMT_RE = /\[%emt\s+(?:(\d+):)?(\d+):(\d+(?:\.\d+)?)\]/i;

function validElo(raw) {
  const s = String(raw ?? '').trim();
  if (!s || s === '?') return null;
  const v = Math.trunc(Number(s));
  return Number.isFinite(v) && v >= 100 && v <= 3500 ? v : null;
}

function extractPlayerElos(headers, rawText = '') {
  let wElo = validElo(headers?.WhiteElo ?? headers?.WhiteRating);
  let bElo = validElo(headers?.BlackElo ?? headers?.BlackRating);
  if ((wElo == null || bElo == null) && rawText) {
    let single = null;
    ELO_KV_RE.lastIndex = 0;
    let m;
    while ((m = ELO_KV_RE.exec(String(rawText))) !== null) {
      const key = (m[1] || m[3] || '').toLowerCase();
      const val = validElo(m[2] || m[4]);
      if (val == null) continue;
      if ((key === 'whiteelo' || key === 'whiterating') && wElo == null) wElo = val;
      else if ((key === 'blackelo' || key === 'blackrating') && bElo == null) bElo = val;
      else if ((key === 'elo' || key === 'rating') && single == null) single = val;
    }
    if (single != null) {
      if (wElo == null) wElo = single;
      if (bElo == null) bElo = single;
    }
  }
  return { wElo, bElo };
}

function hmsToSec(h, m, s) {
  return (h ? Number(h) : 0) * 3600 + Number(m) * 60 + Number(s);
}

function parseTimeControl(tcStr) {
  const raw = String(tcStr || '').trim();
  if (!raw || raw === '-' || raw === '?') return { init: null, inc: 0 };
  let stage = raw.split(':')[0].trim();
  if (stage.includes('/')) stage = stage.split('/', 2)[1].trim();
  let inc = 0;
  let base = stage;
  if (stage.includes('+')) {
    const [b, i] = stage.split('+', 2);
    base = b;
    inc = Math.max(0, Number(i) || 0);
  }
  const init = Number(base);
  return Number.isFinite(init) && init > 0 ? { init, inc } : { init: null, inc: 0 };
}

function extractMoveClocksFromPgn(pgnChess, headers, moveCount, rawPgn = '') {
  const { init, inc } = parseTimeControl(headers?.TimeControl || '');
  const rawClocks = [];
  if (rawPgn) {
    // Strip headers & nested variations, then pair each SAN move comment {...} sequentially
    const body = rawPgn.replace(/\[[^\]]*\]/g, ' ').replace(/\([^)]*\)/g, ' ');
    const tokRe = /\{([^}]*)\}|(\d+\.+)|([^\s]+)/g;
    let tok;
    let lastMoveIdx = -1;
    while ((tok = tokRe.exec(body)) !== null) {
      if (tok[1] !== undefined) {
        if (lastMoveIdx >= 0) rawClocks[lastMoveIdx] = tok[1];
      } else if (tok[2] !== undefined) {
        continue;
      } else if (tok[3] !== undefined) {
        const w = tok[3];
        if (/^(1-0|0-1|1\/2-1\/2|\*)$/.test(w) || /^\$\d+$/.test(w)) continue;
        lastMoveIdx += 1;
        rawClocks[lastMoveIdx] = rawClocks[lastMoveIdx] || '';
      }
    }
  }
  const out = [];
  const prevClk = { w: init, b: init };
  const hist = pgnChess.history({ verbose: true });
  for (let i = 0; i < Math.min(moveCount, hist.length); i++) {
    const h = hist[i];
    const comm = rawClocks[i] || '';
    const mc = CLK_RE.exec(comm);
    const me = EMT_RE.exec(comm);
    const clkSec = mc ? hmsToSec(mc[1], mc[2], mc[3]) : null;
    const emtSec = me ? hmsToSec(me[1], me[2], me[3]) : null;
    const mover = h.color;
    let spent = null;
    if (emtSec != null) spent = Math.max(0, emtSec);
    else if (clkSec != null && prevClk[mover] != null) {
      const prev = prevClk[mover];
      const ply = i + 1;
      if (ply <= 2 && init == null) spent = 0;
      else if (ply <= 2 && Math.abs(clkSec - prev) < 1e-6) spent = 0;
      else {
        const effInc = ply > 2 || clkSec > prev ? inc : 0;
        spent = Math.max(0, prev + effInc - clkSec);
      }
    }
    if (clkSec != null) prevClk[mover] = clkSec;
    out.push({
      clockSeconds: clkSec,
      moveTime: spent,
    });
  }
  return out;
}

const DEFAULT_SETTINGS = {
  playerName: '',
  depth: window.innerWidth <= 960 ? 11 : 13,
  theme: 'black_white',
  evalFormula: 'improved',
  annotationSystem: 'modern',
  lenientBrilliant: false,
  ratingAdjustedAnnotations: false,
  ratingSystem: 'chesscom',
  autoDetectRatingSystem: true,
  soundEnabled: true,
};

function loadSettings() {
  try {
    const raw = localStorage.getItem(SETTINGS_KEY);
    if (!raw) return { ...DEFAULT_SETTINGS };
    const parsed = { ...DEFAULT_SETTINGS, ...JSON.parse(raw) };
    if (parsed.theme === 'dark') parsed.theme = 'inkwell_dark';
    return parsed;
  } catch {
    return { ...DEFAULT_SETTINGS };
  }
}

function saveSettings(s) {
  try {
    localStorage.setItem(SETTINGS_KEY, JSON.stringify(s));
  } catch { /* ignore */ }
}

function sqToCoords(sq, flipped) {
  const f = 'abcdefgh'.indexOf(sq[0]);
  const r = Number(sq[1]);
  const col = flipped ? 7 - f : f;
  const row = flipped ? r - 1 : 8 - r;
  return { row, col };
}

class SoundFX {
  constructor() {
    this.cache = new Map();
  }
  play(name, enabled) {
    if (!enabled || !name) return;
    const url = `./web/assets/sounds/${name}.mp3`;
    let audio = this.cache.get(url);
    if (!audio) {
      audio = new Audio(url);
      this.cache.set(url, audio);
    }
    try {
      audio.currentTime = 0;
      audio.play().catch(() => {});
    } catch { /* ignore autoplay restrictions */ }
  }
}

// App State
const settings = loadSettings();
const library = new WebGameLibrary();
const engine = new StockfishWasmEngine();
const sfx = new SoundFX();

const state = {
  headers: { White: 'White', Black: 'Black', Result: '*' },
  startFen: new Chess().fen(),
  pgnText: '',
  moves: [], // { ply, color, san, uci, fenBefore, fenAfter, captured, openingEco, openingName, symbol, analysed, book, cpBefore, cpAfter, bestCp, secondCp, bestSan, bestUci, afterPvUci, afterPvSan, loss, epBefore, epAfter, trickyType, brilliantType, evalText }
  cur: 0,
  flipped: false,
  analyzing: false,
  libId: null,
  selectedSq: null,
  legalTargets: new Map(), // toSq -> [moveObj]
  altMode: false,
  altAnchor: 0,
  altSteps: [],
  altCur: 0,
  altEvalToken: 0,
  altEvalRunning: false,
  posEvalCache: new Map(),
  drag: null,
  setupMode: false,
  setupGrid: {}, // sq -> 'wk', 'bp', etc.
  setupTurn: 'w',
  setupCastling: { K: false, Q: false, k: false, q: false },
  setupBrush: 'wk',
  setupPaletteDrag: null,
};

// DOM Elements
const el = (id) => document.getElementById(id);
const boardEl = el('chessBoard');
const arrowsSvg = el('boardArrows');
const badgesEl = el('boardBadges');
const engineStatusEl = el('engineStatus');
const evalFillWhite = el('evalFillWhite');
const evalTextEl = el('evalText');
const progressWrap = el('progressWrap');
const progressFill = el('progressFill');
const progressLabel = el('progressLabel');
const btnAnalyze = el('btnAnalyze');

function showToast(msg) {
  const t = el('toast');
  t.textContent = msg;
  t.classList.remove('hidden');
  clearTimeout(showToast._timer);
  showToast._timer = setTimeout(() => t.classList.add('hidden'), 2600);
}

function applyTheme(themeKey) {
  const t = BOARD_THEMES[themeKey] || BOARD_THEMES.black_white;
  const r = document.documentElement.style;
  r.setProperty('--sq-light', t.light);
  r.setProperty('--sq-dark', t.dark);
  r.setProperty('--sq-coord-light', t.cLight);
  r.setProperty('--sq-coord-dark', t.cDark);
}

function parsePgnText(raw) {
  const text = String(raw || '').trim();
  if (!text) return null;

  // Try FEN string first if it looks like a FEN (preserving trailing/companion ratings)
  const firstLine = (text.split(/\r?\n/).find((l) => l.trim()) || '').trim();
  if (firstLine.includes('/') && !/^\d+\./.test(firstLine)) {
    const toks = firstLine.split(/\s+/);
    for (const n of [6, 4, 2]) {
      if (toks.length >= n) {
        const cand = toks.slice(0, n).join(' ');
        try {
          const fenChess = new Chess(cand);
          const { wElo, bElo } = extractPlayerElos({}, text);
          const headers = { White: 'White', Black: 'Black', Result: '*', FEN: fenChess.fen() };
          if (wElo != null) headers.WhiteElo = String(wElo);
          if (bElo != null) headers.BlackElo = String(bElo);
          return {
            headers,
            startFen: fenChess.fen(),
            history: [],
            clocks: [],
            rawPgn: text,
          };
        } catch { /* keep trying */ }
      }
    }
  }

  // Try full PGN load
  const pgnChess = new Chess();
  try {
    pgnChess.loadPgn(text, { strict: false });
    const hist = pgnChess.history({ verbose: true });
    const headers = pgnChess.getHeaders();
    const { wElo, bElo } = extractPlayerElos(headers, text);
    if (wElo != null) headers.WhiteElo = String(wElo);
    if (bElo != null) headers.BlackElo = String(bElo);
    const startFen = headers.FEN || new Chess().fen();
    if (hist.length > 0 || Object.keys(headers).length > 0) {
      const clocks = extractMoveClocksFromPgn(pgnChess, headers, hist.length, text);
      return { headers, startFen, history: hist, clocks, rawPgn: text };
    }
  } catch { /* try FEN fallback */ }

  // Final FEN fallback
  try {
    const fenChess = new Chess(text);
    const { wElo, bElo } = extractPlayerElos({}, text);
    const headers = { White: 'White', Black: 'Black', Result: '*', FEN: fenChess.fen() };
    if (wElo != null) headers.WhiteElo = String(wElo);
    if (bElo != null) headers.BlackElo = String(bElo);
    return {
      headers,
      startFen: fenChess.fen(),
      history: [],
      clocks: [],
      rawPgn: `[FEN "${fenChess.fen()}"]\n*`,
    };
  } catch {
    return null;
  }
}

function buildMovesFromHistory(startFen, hist, clocks = []) {
  const replay = new Chess(startFen);
  const uciSeq = [];
  const moves = [];
  const seenPos = new Map();
  const baseKey = replay.fen().split(' ').slice(0, 4).join(' ');
  seenPos.set(baseKey, 1);

  for (let i = 0; i < hist.length; i++) {
    const h = hist[i];
    const fenBefore = replay.fen();
    const moveRes = replay.move(h.san);
    const fenAfter = replay.fen();
    const uci = moveRes.from + moveRes.to + (moveRes.promotion || '');
    uciSeq.push(uci);
    const op = lookupOpening(uciSeq);
    const posKey = fenAfter.split(' ').slice(0, 4).join(' ');
    seenPos.set(posKey, (seenPos.get(posKey) || 0) + 1);

    moves.push({
      ply: i + 1,
      color: moveRes.color,
      san: moveRes.san,
      uci,
      from: moveRes.from,
      to: moveRes.to,
      promotion: moveRes.promotion || '',
      captured: moveRes.captured || '',
      fenBefore,
      fenAfter,
      openingEco: op ? op.eco : '',
      openingName: op ? op.name : '',
      isBookCandidate: Boolean(op && op.ply === i + 1),
      repeats: seenPos.get(posKey) >= 2,
      symbol: '',
      analysed: false,
      book: false,
      cpBefore: null,
      cpAfter: null,
      bestCp: null,
      secondCp: null,
      bestSan: '',
      bestUci: '',
      afterPvUci: [],
      afterPvSan: [],
      loss: 0,
      epBefore: null,
      epAfter: null,
      trickyType: '',
      brilliantType: '',
      evalText: '',
      clockSeconds: clocks[i]?.clockSeconds ?? null,
      moveTime: clocks[i]?.moveTime ?? null,
    });
  }
  return moves;
}

function loadParsedGame(parsed, { savedRecord = null } = {}) {
  stopAnalysis();
  exitAltMode(false);
  state.headers = parsed.headers || { White: 'White', Black: 'Black', Result: '*' };
  state.startFen = parsed.startFen || new Chess().fen();
  state.pgnText = parsed.rawPgn || '';
  state.moves = savedRecord?.results?.length
    ? savedRecord.results
    : buildMovesFromHistory(state.startFen, parsed.history || [], parsed.clocks || []);
  state.libId = savedRecord ? savedRecord.id : null;
  state.cur = 0;
  clearSelection(false);
  renderAll();
  sfx.play('Game_load', settings.soundEnabled);
}

function resetToBlankBoard({ silent = false } = {}) {
  stopAnalysis();
  exitAltMode(false);
  state.headers = { White: 'White', Black: 'Black', Result: '*' };
  state.startFen = new Chess().fen();
  state.pgnText = '';
  state.moves = [];
  state.libId = null;
  state.cur = 0;
  clearSelection(false);
  renderAll();
  if (!silent) showToast(trWeb('toast.reset_board'));
}

function currentBoardAndMove() {
  if (state.altMode) {
    if (state.altCur === 0) {
      const anc = state.altAnchor > 0 ? state.moves[state.altAnchor - 1] : null;
      const fen = anc ? anc.fenAfter : state.startFen;
      return {
        fen,
        lastMove: anc,
        moveRec: anc,
        altStep: null,
      };
    }
    const st = state.altSteps[state.altCur - 1];
    return { fen: st.fenAfter, lastMove: st, moveRec: null, altStep: st };
  }
  if (state.cur === 0) {
    return { fen: state.startFen, lastMove: null, moveRec: null };
  }
  const m = state.moves[state.cur - 1];
  return { fen: m.fenAfter, lastMove: m, moveRec: m };
}

function clearSelection(redraw = true) {
  state.selectedSq = null;
  state.legalTargets = new Map();
  if (redraw) renderBoard();
}

function selectSquare(sq) {
  const { fen } = currentBoardAndMove();
  const c = new Chess(fen);
  const pc = c.get(sq);
  if (!pc || pc.color !== c.turn()) {
    clearSelection(true);
    return false;
  }
  const map = new Map();
  for (const mv of c.moves({ square: sq, verbose: true })) {
    if (!map.has(mv.to)) map.set(mv.to, []);
    map.get(mv.to).push(mv);
  }
  state.selectedSq = sq;
  state.legalTargets = map;
  renderBoard();
  return true;
}

function handleUserMoveChoice(candidates) {
  if (!candidates || !candidates.length) return;
  if (candidates.length === 1) {
    applyPlayedMove(candidates[0]);
    return;
  }
  const box = el('promoChoices');
  const col = candidates[0].color;
  box.innerHTML = '';
  for (const pt of ['q', 'r', 'b', 'n']) {
    const mv = candidates.find((m) => m.promotion === pt);
    if (!mv) continue;
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'promo-btn';
    const img = document.createElement('img');
    img.src = `./web/assets/pieces/${PIECE_ASSET[col + pt]}`;
    img.alt = pt;
    btn.appendChild(img);
    btn.onclick = () => {
      el('modalPromo').classList.add('hidden');
      applyPlayedMove(mv);
    };
    box.appendChild(btn);
  }
  el('modalPromo').classList.remove('hidden');
}

function applyPlayedMove(mv) {
  const uci = mv.from + mv.to + (mv.promotion || '');
  // If user happens to match the next main-line move and not in altMode, advance cleanly
  if (!state.altMode && state.moves.length > 0 && state.cur < state.moves.length && state.moves[state.cur].uci === uci) {
    clearSelection(false);
    gotoMove(state.cur + 1, true);
    return;
  }

  // Enter or extend manual Alternate Exploration Route (works on loaded games and blank boards)
  if (!state.altMode) {
    state.altMode = true;
    state.altAnchor = state.cur;
    state.altSteps = [];
    state.altCur = 0;
  } else if (state.altCur < state.altSteps.length && state.altSteps[state.altCur].uci === uci) {
    // Stepping onto the exact next already-played move preserves existing tail & analysis
    state.altCur += 1;
    const st = state.altSteps[state.altCur - 1];
    clearSelection(false);
    try {
      playMoveSfx(new Chess(st.fenBefore), st, new Chess(st.fenAfter), st.symbol || '');
    } catch { /* ignore */ }
    renderAll(Boolean(st.symbol && ['!!', '!?', '!'].includes(st.symbol)));
    if (!st.analysed && !st.error) {
      st.pending = true;
      pumpAltEvalQueue();
    }
    return;
  } else {
    state.altSteps = state.altSteps.slice(0, state.altCur);
  }

  const { fen } = currentBoardAndMove();
  const bBefore = new Chess(fen);
  const bAfter = new Chess(fen);
  const mr = bAfter.move({ from: mv.from, to: mv.to, promotion: mv.promotion });

  // Compute ECO book candidate across anchor mainline + current alternate branch
  const baseUcis = state.moves.slice(0, state.altAnchor).map((m) => m.uci);
  const branchUcis = state.altSteps.map((s) => s.uci);
  const fullUcis = [...baseUcis, ...branchUcis, uci];
  const op = state.altAnchor === 0 || state.moves.length > 0 ? lookupOpening(fullUcis) : null;
  const plyNum = state.altAnchor + state.altSteps.length + 1;
  const posKey = bAfter.fen().split(' ').slice(0, 4).join(' ');
  const repeats = state.altSteps.some((s) => s.fenAfter.split(' ').slice(0, 4).join(' ') === posKey);

  state.altEvalToken += 1;
  state.altSteps.push({
    ply: plyNum,
    color: mr.color,
    san: mr.san,
    uci,
    from: mr.from,
    to: mr.to,
    promotion: mr.promotion || '',
    captured: mr.captured || '',
    fenBefore: fen,
    fenAfter: bAfter.fen(),
    openingEco: op ? op.eco : '',
    openingName: op ? op.name : '',
    isBookCandidate: Boolean(op && op.ply === plyNum),
    repeats,
    symbol: '',
    analysed: false,
    pending: true,
    error: '',
    book: false,
    cpBefore: null,
    cpAfter: null,
    bestCp: null,
    secondCp: null,
    bestSan: '',
    bestUci: '',
    afterPvUci: [],
    afterPvSan: [],
    loss: 0,
    epBefore: null,
    epAfter: null,
    trickyType: '',
    trickyThreat: '',
    brilliantType: '',
    evalText: '',
  });
  state.altCur = state.altSteps.length;
  clearSelection(false);
  playMoveSfx(bBefore, mr, bAfter, '');
  renderAll(false);
  pumpAltEvalQueue();
}

function exitAltMode(redraw = true) {
  state.altEvalToken += 1;
  if (!state.altMode) return;
  state.altMode = false;
  state.altSteps = [];
  state.altCur = 0;
  if (redraw) {
    clearSelection(false);
    renderAll();
  }
}

function undoAltMove() {
  if (!state.altMode || !state.altSteps.length) return;
  const trimTo = Math.max(0, (state.altCur > 0 ? state.altCur : state.altSteps.length) - 1);
  state.altSteps = state.altSteps.slice(0, trimTo);
  state.altEvalToken += 1;
  if (!state.altSteps.length) {
    exitAltMode(true);
    return;
  }
  state.altCur = state.altSteps.length;
  clearSelection(false);
  renderAll(false);
  pumpAltEvalQueue();
}

function playMoveSfx(bBefore, mv, bAfter, symbol) {
  if (!settings.soundEnabled) return;
  if (bAfter.isCheckmate()) return sfx.play('Checkmate', true);
  if (bAfter.isDraw()) return sfx.play('draw', true);
  if (symbol === '!!') return sfx.play('brilliant', true);
  if (bAfter.inCheck()) return sfx.play('Check', true);
  if (mv.san && mv.san.startsWith('O-O')) return sfx.play('Castle', true);
  if (mv.captured) return sfx.play('Capture', true);
  sfx.play('Move', true);
}

function renderArrows(arrows) {
  arrowsSvg.innerHTML = '';
  const colorMap = {
    threat: { fill: 'rgba(229, 68, 68, 0.90)', edge: 'rgba(20, 12, 12, 0.55)' },
    threat_sub: { fill: 'rgba(248, 113, 113, 0.80)', edge: 'rgba(20, 12, 12, 0.45)' },
    idea: { fill: 'rgba(240, 168, 36, 0.90)', edge: 'rgba(20, 16, 8, 0.55)' },
    best: { fill: 'rgba(92, 168, 98, 0.92)', edge: 'rgba(10, 20, 12, 0.55)' },
  };
  const centerOf = (sq) => {
    const { row, col } = sqToCoords(sq, state.flipped);
    return { x: col * 100 + 50, y: row * 100 + 50 };
  };
  for (const ar of arrows) {
    const a = centerOf(ar.from);
    const b = centerOf(ar.to);
    const dx = b.x - a.x;
    const dy = b.y - a.y;
    const dist = Math.hypot(dx, dy);
    if (dist < 1) continue;
    const ang = Math.atan2(dy, dx);
    const ux = Math.cos(ang);
    const uy = Math.sin(ang);
    const px = -uy;
    const py = ux;

    const palette = colorMap[ar.kind] || colorMap.threat;
    const shaftW = ar.kind === 'threat_sub' ? 12 : 15;
    const headLen = ar.kind === 'threat_sub' ? 30 : 34;
    const headHalf = ar.kind === 'threat_sub' ? 17 : 20;

    const startX = a.x + ux * 18;
    const startY = a.y + uy * 18;
    const tipX = b.x - ux * 10;
    const tipY = b.y - uy * 10;
    const baseX = tipX - ux * headLen;
    const baseY = tipY - uy * headLen;

    const line = document.createElementNS('http://www.w3.org/2000/svg', 'line');
    line.setAttribute('x1', startX.toFixed(1));
    line.setAttribute('y1', startY.toFixed(1));
    line.setAttribute('x2', baseX.toFixed(1));
    line.setAttribute('y2', baseY.toFixed(1));
    line.setAttribute('stroke', palette.fill);
    line.setAttribute('stroke-width', shaftW);
    line.setAttribute('stroke-linecap', 'round');
    arrowsSvg.appendChild(line);

    const p1 = `${tipX.toFixed(1)},${tipY.toFixed(1)}`;
    const p2 = `${(baseX + px * headHalf).toFixed(1)},${(baseY + py * headHalf).toFixed(1)}`;
    const p3 = `${(baseX - px * headHalf).toFixed(1)},${(baseY - py * headHalf).toFixed(1)}`;
    const head = document.createElementNS('http://www.w3.org/2000/svg', 'polygon');
    head.setAttribute('points', `${p1} ${p2} ${p3}`);
    head.setAttribute('fill', palette.fill);
    head.setAttribute('stroke', palette.edge);
    head.setAttribute('stroke-width', '2');
    head.setAttribute('stroke-linejoin', 'round');
    arrowsSvg.appendChild(head);
  }
}

function addBadgeOverlay(sq, stem, corner = 'tr', animateHaloColor = null) {
  const { row, col } = sqToCoords(sq, state.flipped);
  const node = document.createElement('div');
  node.className = `badge-node${animateHaloColor ? ' badge-anim' : ''}`;
  const leftPct = corner === 'tr' ? (col + 0.66) * 12.5 : (col - 0.04) * 12.5;
  const topPct = (row - 0.04) * 12.5;
  node.style.left = `${Math.max(0, Math.min(94, leftPct))}%`;
  node.style.top = `${Math.max(0, Math.min(94, topPct))}%`;
  if (animateHaloColor) {
    const halo = document.createElement('div');
    halo.className = 'badge-halo';
    halo.style.borderColor = animateHaloColor;
    node.appendChild(halo);
  }
  const img = document.createElement('img');
  img.src = `./web/assets/icons/${stem}.png`;
  img.alt = stem;
  node.appendChild(img);
  badgesEl.appendChild(node);
}

function renderBoard(animateBadge = false) {
  if (state.setupMode) {
    boardEl.innerHTML = '';
    badgesEl.innerHTML = '';
    arrowsSvg.innerHTML = '';
    for (let viewRow = 0; viewRow < 8; viewRow++) {
      for (let viewCol = 0; viewCol < 8; viewCol++) {
        const fIdx = state.flipped ? 7 - viewCol : viewCol;
        const rIdx = state.flipped ? 7 - viewRow : viewRow;
        const rankNum = 8 - rIdx;
        const fileChar = 'abcdefgh'[fIdx];
        const sq = `${fileChar}${rankNum}`;
        const isLight = (fIdx + rankNum) % 2 === 1;

        const sqDiv = document.createElement('div');
        sqDiv.className = `sq ${isLight ? 'light' : 'dark'}`;
        sqDiv.dataset.sq = sq;
        if (viewCol === 0) {
          const rk = document.createElement('span');
          rk.className = 'sq-coord-rank';
          rk.textContent = rankNum;
          sqDiv.appendChild(rk);
        }
        if (viewRow === 7) {
          const fl = document.createElement('span');
          fl.className = 'sq-coord-file';
          fl.textContent = fileChar;
          sqDiv.appendChild(fl);
        }
        const pcode = state.setupGrid[sq];
        if (pcode && PIECE_ASSET[pcode]) {
          const img = document.createElement('img');
          img.className = 'piece-img';
          img.src = `./web/assets/pieces/${PIECE_ASSET[pcode]}`;
          img.alt = pcode;
          img.draggable = false;
          sqDiv.appendChild(img);
        }
        boardEl.appendChild(sqDiv);
      }
    }
    updateSetupFenReadout();
    return;
  }
  const { fen, lastMove, moveRec, altStep } = currentBoardAndMove();
  const c = new Chess(fen);
  const checkSq = (() => {
    if (!c.inCheck()) return null;
    const t = c.turn();
    for (let r = 0; r < 8; r++) {
      for (let f = 0; f < 8; f++) {
        const pc = c.board()[r][f];
        if (pc && pc.type === 'k' && pc.color === t) {
          return `${'abcdefgh'[f]}${8 - r}`;
        }
      }
    }
    return null;
  })();

  const sym = moveRec?.symbol || altStep?.symbol || '';
  const hlClass =
    sym === '!!' ? 'hl-bril' : sym === '!?' ? 'hl-tricky' : sym === '!' ? 'hl-great' : 'hl-default';

  boardEl.innerHTML = '';
  badgesEl.innerHTML = '';

  const grid = c.board();
  for (let viewRow = 0; viewRow < 8; viewRow++) {
    for (let viewCol = 0; viewCol < 8; viewCol++) {
      const fIdx = state.flipped ? 7 - viewCol : viewCol;
      const rIdx = state.flipped ? 7 - viewRow : viewRow; // grid[0] is rank 8
      const rankNum = 8 - rIdx;
      const fileChar = 'abcdefgh'[fIdx];
      const sq = `${fileChar}${rankNum}`;
      const isLight = (fIdx + rankNum) % 2 === 1;

      const sqDiv = document.createElement('div');
      sqDiv.className = `sq ${isLight ? 'light' : 'dark'}`;
      sqDiv.dataset.sq = sq;
      if (lastMove && (lastMove.from === sq || lastMove.to === sq)) {
        sqDiv.classList.add(hlClass);
      }
      if (state.selectedSq === sq) {
        sqDiv.classList.add('hl-selected');
      }
      if (checkSq === sq) {
        sqDiv.classList.add('hl-check');
      }

      if (viewCol === 0) {
        const rk = document.createElement('span');
        rk.className = 'sq-coord-rank';
        rk.textContent = rankNum;
        sqDiv.appendChild(rk);
      }
      if (viewRow === 7) {
        const fl = document.createElement('span');
        fl.className = 'sq-coord-file';
        fl.textContent = fileChar;
        sqDiv.appendChild(fl);
      }

      const pc = grid[rIdx][fIdx];
      if (pc) {
        const img = document.createElement('img');
        img.className = 'piece-img';
        img.src = `./web/assets/pieces/${PIECE_ASSET[pc.color + pc.type]}`;
        img.alt = `${pc.color}${pc.type}`;
        img.draggable = false;
        sqDiv.appendChild(img);
      }

      if (state.legalTargets.has(sq)) {
        const marker = document.createElement('div');
        marker.className = pc ? 'capture-ring' : 'legal-dot';
        sqDiv.appendChild(marker);
      }

      boardEl.appendChild(sqDiv);
    }
  }

  // Arrows: Best alternative (green) + Red threat / Amber idea arrows for both main-line & alternate moves
  const activeRec = state.altMode ? altStep : moveRec;
  const arrows = [];
  if (activeRec && (activeRec.analysed || sym) && !activeRec.book) {
    const tac = computeTacticalArrows(
      activeRec.fenBefore,
      activeRec.uci,
      sym,
      activeRec.bestUci,
      activeRec.afterPvUci,
      activeRec.trickyThreat || '',
    );
    arrows.push(...tac);
    if (
      activeRec.bestUci &&
      activeRec.bestUci.length >= 4 &&
      ['!?', '?!', '?', '??', 'miss'].includes(sym) &&
      activeRec.bestUci !== activeRec.uci
    ) {
      const bf = activeRec.bestUci.slice(0, 2);
      const bt = activeRec.bestUci.slice(2, 4);
      arrows.push({ from: bf, to: bt, kind: 'best' });
      addBadgeOverlay(bt, 'alternative', 'tl', null);
    }
  }
  renderArrows(arrows);

  // Move Badge & Animation Halo
  if (sym && lastMove && SYMBOL_INFO[sym]) {
    const halo = animateBadge
      ? sym === '!!'
        ? '#26c6da'
        : sym === '!?'
          ? '#7a66f4'
          : sym === '!'
            ? '#5c9bd1'
            : null
      : null;
    addBadgeOverlay(lastMove.to, SYMBOL_INFO[sym].stem, 'tr', halo);
  }

  // End-of-game King badges at final position
  if (!state.altMode && state.moves.length > 0 && state.cur === state.moves.length) {
    const term = String(state.headers.Termination || '').toLowerCase();
    const res = String(state.headers.Result || '*').trim();
    const findKing = (col) => {
      for (let r = 0; r < 8; r++) {
        for (let f = 0; f < 8; f++) {
          const p = grid[r][f];
          if (p && p.type === 'k' && p.color === col) return `${'abcdefgh'[f]}${8 - r}`;
        }
      }
      return null;
    };
    if (c.isCheckmate()) {
      const loser = c.turn();
      const ksq = findKing(loser);
      if (ksq) addBadgeOverlay(ksq, loser === 'w' ? 'checkmate_white' : 'checkmate_black', 'tr');
    } else if (c.isDraw() || res === '1/2-1/2') {
      const wk = findKing('w');
      const bk = findKing('b');
      if (wk) addBadgeOverlay(wk, 'draw_white', 'tr');
      if (bk) addBadgeOverlay(bk, 'draw_black', 'tr');
    } else if (res === '1-0' || res === '0-1') {
      const loser = res === '1-0' ? 'b' : 'w';
      const ksq = findKing(loser);
      const kind = term.includes('abandon') ? 'abandon' : term.includes('time') || term.includes('flag') ? 'timeout' : 'resign';
      if (ksq) addBadgeOverlay(ksq, `${kind}_${loser === 'w' ? 'white' : 'black'}`, 'tr');
    }
  }
}

function renderEvalAndCoach() {
  const { fen, moveRec, altStep } = currentBoardAndMove();
  const isStart = !state.altMode && state.cur === 0 && new Chess(fen).board()[0] != null && fen === new Chess().fen();

  let cp = 0;
  let evalText = '0.0';
  if (state.altMode && altStep) {
    if (altStep.analysed || altStep.book) {
      cp = altStep.cpAfter ?? 0;
      evalText = altStep.evalText || formatEvalText(cp);
    } else if (state.altCur > 1 && state.altSteps[state.altCur - 2]?.analysed) {
      const prevSt = state.altSteps[state.altCur - 2];
      cp = prevSt.cpAfter ?? 0;
      evalText = prevSt.evalText || '0.0';
    }
  } else if (state.altMode && state.altAnchor > 0 && state.moves[state.altAnchor - 1]?.analysed) {
    const anc = state.moves[state.altAnchor - 1];
    cp = anc.cpAfter ?? 0;
    evalText = anc.evalText || '0.0';
  } else if (moveRec && (moveRec.analysed || moveRec.book)) {
    cp = moveRec.cpAfter ?? 0;
    evalText = moveRec.evalText || formatEvalText(cp);
  }

  const pct = evalBarPct(cp, settings.evalFormula, isStart);
  evalFillWhite.style.height = `${Math.max(0, Math.min(100, pct))}%`;
  evalTextEl.textContent = isStart ? '0.0' : evalText || '0.0';
  evalTextEl.className = `eval-text ${pct >= 50 ? 'bottom' : 'top'}`;

  // Player bars
  const topCol = state.flipped ? 'w' : 'b';
  const botCol = state.flipped ? 'b' : 'w';
  const acc = summarizeAccuracy(state.moves, {
    headers: state.headers,
    ratingSystem: settings.ratingSystem,
    autoDetect: settings.autoDetectRatingSystem,
  });
  const fillBar = (prefix, col) => {
    const isW = col === 'w';
    const rawName = isW ? state.headers.White : state.headers.Black;
    const isGeneric = !rawName || rawName === (isW ? 'White' : 'Black');
    el(`${prefix}PlayerName`).textContent = isGeneric ? trWeb(isW ? 'side.white' : 'side.black') : rawName;
    const elo = isW ? state.headers.WhiteElo : state.headers.BlackElo;
    el(`${prefix}PlayerElo`).textContent = elo ? `(${elo})` : '';
    const sideAcc = acc[col].overall;
    el(`${prefix}PlayerAcc`).textContent = sideAcc != null ? `${sideAcc.toFixed(1)}%` : '';
    const dot = el(`${prefix}PlayerBar`).querySelector('.player-dot');
    dot.className = `player-dot ${isW ? 'white-dot' : 'black-dot'}`;
  };
  fillBar('top', topCol);
  fillBar('bottom', botCol);

  // Alt Banner
  const altBan = el('altBanner');
  if (state.altMode) {
    altBan.classList.remove('hidden');
    el('altBannerText').textContent = trWeb('alt.line_count', { cur: state.altCur, total: state.altSteps.length });
  } else {
    altBan.classList.add('hidden');
  }

  // Coach Card
  const coachIcon = el('coachIcon');
  const coachSan = el('coachSan');
  const coachClassPill = el('coachClassPill');
  const coachEvalPill = el('coachEvalPill');
  const coachOpening = el('coachOpening');
  const coachBody = el('coachBody');
  const coachBest = el('coachBest');
  const coachCard = el('coachCard');

  if (state.altMode && altStep) {
    const altMoveNum = Math.ceil((altStep.ply || 1) / 2);
    coachSan.textContent = `${altMoveNum}${altStep.color === 'w' ? '.' : '...'} ${altStep.san}`;
    coachEvalPill.textContent = altStep.evalText || '—';
    coachOpening.textContent = altStep.openingName
      ? `${altStep.openingEco} ${altStep.openingName}`.trim()
      : trWeb('alt.branched', { ply: state.altAnchor });

    const symAlt = altStep.symbol || '';
    const infoAlt = SYMBOL_INFO[symAlt];
    if (altStep.pending) {
      coachIcon.classList.add('hidden');
      coachClassPill.textContent = trWeb('alt.analyzing');
      coachClassPill.style.background = '#2a3142';
      coachBody.textContent = trWeb('alt.analyzing_body');
      coachCard.style.borderLeftColor = '#5c8d5e';
      coachBest.classList.add('hidden');
    } else if (altStep.error) {
      coachIcon.classList.add('hidden');
      coachClassPill.textContent = trWeb('alt.label');
      coachClassPill.style.background = '#7a66f4';
      coachBody.textContent = altStep.error;
      coachCard.style.borderLeftColor = '#7a66f4';
      coachBest.classList.add('hidden');
    } else if (infoAlt && (altStep.analysed || altStep.book)) {
      coachIcon.src = `./web/assets/icons/${infoAlt.stem}.png`;
      coachIcon.classList.remove('hidden');
      coachClassPill.textContent = trWeb(`anno.${symAlt}`);
      coachClassPill.style.background = infoAlt.color;
      coachCard.style.borderLeftColor = infoAlt.color;
      coachBody.textContent = explainMove({
        fenBefore: altStep.fenBefore,
        uci: altStep.uci,
        san: altStep.san,
        symbol: symAlt,
        bestSan: altStep.bestSan,
        bestUci: altStep.bestUci,
        afterPvSan: altStep.afterPvSan,
        trickyType: altStep.trickyType,
        trickyThreat: altStep.trickyThreat || '',
        ply: altStep.ply,
        openingName: altStep.openingName,
      });
      if (altStep.bestSan && altStep.bestSan !== altStep.san && !altStep.book && altStep.analysed) {
        coachBest.textContent = trWeb('coach.best_alt', { san: altStep.bestSan });
        coachBest.classList.remove('hidden');
      } else {
        coachBest.classList.add('hidden');
      }
    } else {
      coachIcon.classList.add('hidden');
      coachClassPill.textContent = trWeb('alt.label');
      coachClassPill.style.background = '#7a66f4';
      coachBody.textContent = trWeb('alt.played_hint', { san: altStep.san });
      coachCard.style.borderLeftColor = '#7a66f4';
      coachBest.classList.add('hidden');
    }
    return;
  }

  if (!moveRec) {
    coachIcon.classList.add('hidden');
    coachSan.textContent = trWeb('coach.start');
    coachClassPill.textContent = state.moves.length ? trWeb('coach.plies_loaded', { n: state.moves.length }) : trWeb('coach.blank_board');
    coachClassPill.style.background = '#2a3142';
    coachEvalPill.textContent = '0.0';
    coachOpening.textContent = state.headers.Event || trWeb('coach.ready_event');
    coachBody.textContent = state.moves.length
      ? trWeb('coach.step_hint')
      : trWeb('coach.empty_hint');
    coachBest.classList.add('hidden');
    coachCard.style.borderLeftColor = '#26c6da';
    return;
  }

  const sym = moveRec.symbol || '';
  const info = SYMBOL_INFO[sym];
  if (info) {
    coachIcon.src = `./web/assets/icons/${info.stem}.png`;
    coachIcon.classList.remove('hidden');
    coachClassPill.textContent = trWeb(`anno.${sym}`);
    coachClassPill.style.background = info.color;
    coachCard.style.borderLeftColor = info.color;
  } else {
    coachIcon.classList.add('hidden');
    coachClassPill.textContent = trWeb('coach.unanalyzed');
    coachClassPill.style.background = '#2a3142';
    coachCard.style.borderLeftColor = '#2a3142';
  }

  const moveNum = Math.ceil(moveRec.ply / 2);
  coachSan.textContent = `${moveNum}${moveRec.color === 'w' ? '.' : '...'} ${moveRec.san}`;
  coachEvalPill.textContent = moveRec.evalText || '—';
  coachOpening.textContent = moveRec.openingName ? `${moveRec.openingEco} ${moveRec.openingName}`.trim() : '';

  if (moveRec.analysed || moveRec.book) {
    coachBody.textContent = explainMove({
      fenBefore: moveRec.fenBefore,
      uci: moveRec.uci,
      san: moveRec.san,
      symbol: sym,
      bestSan: moveRec.bestSan,
      bestUci: moveRec.bestUci,
      afterPvSan: moveRec.afterPvSan,
      trickyType: moveRec.trickyType,
      trickyThreat: moveRec.trickyThreat || '',
      ply: moveRec.ply,
      openingName: moveRec.openingName,
    });
  } else {
    coachBody.textContent = trWeb('coach.not_analyzed_body');
  }

  if (moveRec.bestSan && moveRec.bestSan !== moveRec.san && !moveRec.book && moveRec.analysed) {
    coachBest.textContent = trWeb('coach.best_alt', { san: moveRec.bestSan });
    coachBest.classList.remove('hidden');
  } else {
    coachBest.classList.add('hidden');
  }
}

function renderMovesTable() {
  const tbody = el('movesBody');
  tbody.innerHTML = '';
  const totalPlies = state.moves.length;
  for (let i = 0; i < totalPlies; i += 2) {
    const tr = document.createElement('tr');
    const tdNum = document.createElement('td');
    tdNum.className = 'num-col';
    tdNum.textContent = `${i / 2 + 1}.`;
    tr.appendChild(tdNum);

    for (const offset of [0, 1]) {
      const td = document.createElement('td');
      const idx = i + offset;
      if (idx < totalPlies) {
        const m = state.moves[idx];
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = `move-cell-btn${!state.altMode && state.cur === idx + 1 ? ' active' : ''}`;
        if (m.symbol && SYMBOL_INFO[m.symbol]) {
          const ic = document.createElement('img');
          ic.src = `./web/assets/icons/${SYMBOL_INFO[m.symbol].stem}.png`;
          ic.alt = SYMBOL_INFO[m.symbol].name;
          btn.appendChild(ic);
        }
        const span = document.createElement('span');
        span.textContent = m.san;
        btn.appendChild(span);
        btn.onclick = () => gotoMove(idx + 1, true);
        td.appendChild(btn);
      }
      tr.appendChild(td);
    }
    tbody.appendChild(tr);
  }
  const activeBtn = tbody.querySelector('.move-cell-btn.active');
  const wrap = tbody.closest('.moves-table-wrap');
  if (activeBtn && wrap && wrap.scrollHeight > wrap.clientHeight) {
    const btnRect = activeBtn.getBoundingClientRect();
    const wrapRect = wrap.getBoundingClientRect();
    if (btnRect.top < wrapRect.top) {
      wrap.scrollTop -= (wrapRect.top - btnRect.top) + 4;
    } else if (btnRect.bottom > wrapRect.bottom) {
      wrap.scrollTop += (btnRect.bottom - wrapRect.bottom) + 4;
    }
  }
}

function formatCheaterFactor(fac) {
  const code = fac?.code || '';
  if (code === 'ipr_spike') return trWeb('cheater.f_ipr_spike', { ipr: fac.ipr, elo: fac.elo });
  if (code === 'high_match') return trWeb('cheater.f_high_match', { pct: fac.pct, exp: fac.exp });
  if (code === 'hard_moves') return trWeb('cheater.f_hard_moves', { pct: fac.pct, n: fac.n });
  if (code === 'toggle_streak') return trWeb('cheater.f_toggle_streak', { len: fac.len, pct: fac.pct });
  if (code === 'flat_clock') return trWeb('cheater.f_flat_clock', { cv: Number(fac.cv || 0).toFixed(2) });
  if (code === 'relay_band') return trWeb('cheater.f_relay_band', { med: fac.med });
  if (code === 'clock_mismatch') return trWeb('cheater.f_clock_mismatch');
  if (code === 'human_errors') return trWeb('cheater.f_human_errors', { n: fac.n });
  return code;
}

function renderCheaterPanel() {
  const pane = el('cheaterPane');
  if (!pane) return;
  pane.innerHTML = '';
  const hasAny = state.moves.some((m) => m && m.analysed);
  if (!hasAny) {
    const empty = document.createElement('div');
    empty.className = 'cheater-empty';
    empty.textContent = trWeb('cheater.not_analyzed');
    pane.appendChild(empty);
    const disc = document.createElement('div');
    disc.className = 'cheater-disclaimer';
    disc.textContent = trWeb('cheater.disclaimer');
    pane.appendChild(disc);
    return;
  }
  const { wElo, bElo } = extractPlayerElos(state.headers, state.pgnText);
  const fp = computeCheaterProbability(
    state.moves,
    state.headers,
    wElo,
    bElo,
    settings.ratingSystem,
    settings.autoDetectRatingSystem,
  );
  for (const col of ['w', 'b']) {
    const info = fp[col];
    const isW = col === 'w';
    const rawName = isW ? state.headers.White : state.headers.Black;
    const isGeneric = !rawName || rawName === (isW ? 'White' : 'Black');
    const nm = isGeneric ? trWeb(isW ? 'side.white' : 'side.black') : rawName;
    const ratingTxt = info.actualElo != null
      ? trWeb('cheater.rating_lbl', { elo: info.actualElo })
      : trWeb('cheater.unrated');

    const card = document.createElement('div');
    card.className = `cheater-card${info.probability == null ? ' insufficient' : ''}`;

    const head = document.createElement('div');
    head.className = 'cheater-head';
    const left = document.createElement('div');
    const nameEl = document.createElement('div');
    nameEl.className = 'cheater-player';
    nameEl.textContent = nm;
    const eloEl = document.createElement('div');
    eloEl.className = 'cheater-elo';
    eloEl.textContent = ratingTxt;
    left.appendChild(nameEl);
    left.appendChild(eloEl);

    const pctWrap = document.createElement('div');
    pctWrap.className = 'cheater-pct-wrap';
    const pctEl = document.createElement('span');
    pctEl.className = 'cheater-pct';
    pctEl.textContent = info.probability == null ? '—' : `${info.probability.toFixed(1)}%`;
    pctWrap.appendChild(pctEl);
    if (info.probability != null) {
      const riskEl = document.createElement('span');
      riskEl.className = 'cheater-risk';
      riskEl.textContent = trWeb(`cheater.risk_${info.riskLevel}`);
      pctWrap.appendChild(riskEl);
    }
    head.appendChild(left);
    head.appendChild(pctWrap);
    card.appendChild(head);

    const meta = document.createElement('div');
    meta.className = 'cheater-meta';
    if (info.probability == null) {
      meta.textContent = trWeb('cheater.insufficient');
    } else {
      const timingCount = info.timingCount || 0;
      const clkTxt = info.timingAvailable
        ? trWeb('cheater.clock_cv', { cv: Number(info.timingCv || 0).toFixed(2) })
        : (timingCount > 0
            ? trWeb('cheater.few_clock_moves', { n: timingCount, min: 6 })
            : trWeb('cheater.no_clock'));
      meta.textContent = [
        trWeb('cheater.decisions', { n: info.decisionMoves }),
        trWeb('cheater.match', { pct: info.top1MatchPct, exp: info.expectedTop1Pct }),
        trWeb('cheater.ipr', { ipr: info.ipr }),
        clkTxt,
      ].join(' · ');
    }
    card.appendChild(meta);

    if (info.factors && info.factors.length) {
      const fWrap = document.createElement('div');
      fWrap.className = 'cheater-factors';
      for (const f of info.factors) {
        const pill = document.createElement('span');
        pill.className = 'cheater-factor';
        pill.textContent = formatCheaterFactor(f);
        fWrap.appendChild(pill);
      }
      card.appendChild(fWrap);
    }
    pane.appendChild(card);
  }
  const disc = document.createElement('div');
  disc.className = 'cheater-disclaimer';
  disc.textContent = trWeb('cheater.disclaimer');
  pane.appendChild(disc);
}

function renderSummaryAndGraph() {
  const { wElo, bElo } = extractPlayerElos(state.headers, state.pgnText);
  const acc = summarizeAccuracy(state.moves, {
    headers: state.headers,
    whiteElo: wElo,
    blackElo: bElo,
    ratingSystem: settings.ratingSystem,
    autoDetect: settings.autoDetectRatingSystem,
  });
  el('sumWhiteAcc').textContent = acc.w.overall != null ? `${acc.w.overall.toFixed(1)}%` : '—';
  el('sumBlackAcc').textContent = acc.b.overall != null ? `${acc.b.overall.toFixed(1)}%` : '—';
  el('sumWhiteRat').textContent = wElo != null
    ? trWeb('sum.actual_and_est', { actual: wElo, est: acc.w.rating ?? '—' })
    : trWeb('sum.est_rating', { val: acc.w.rating ?? '—' });
  el('sumBlackRat').textContent = bElo != null
    ? trWeb('sum.actual_and_est', { actual: bElo, est: acc.b.rating ?? '—' })
    : trWeb('sum.est_rating', { val: acc.b.rating ?? '—' });
  renderCheaterPanel();

  // Evaluation Graph SVG
  const svg = el('evalGraph');
  svg.innerHTML = '';
  const W = 600, H = 150;
  const mid = document.createElementNS('http://www.w3.org/2000/svg', 'line');
  mid.setAttribute('x1', 0);
  mid.setAttribute('x2', W);
  mid.setAttribute('y1', H / 2);
  mid.setAttribute('y2', H / 2);
  mid.setAttribute('stroke', '#2a3142');
  mid.setAttribute('stroke-width', '1.5');
  svg.appendChild(mid);

  const pts = [{ ply: 0, pct: 50 }];
  for (const m of state.moves) {
    if (m.analysed || m.book) {
      pts.push({ ply: m.ply, pct: evalBarPct(m.cpAfter ?? 0, settings.evalFormula, false) });
    }
  }

  if (pts.length > 1) {
    const denom = Math.max(1, state.moves.length);
    const coords = pts.map((pt) => {
      const x = (pt.ply / denom) * W;
      const y = H - (pt.pct / 100) * H;
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    });
    const area = document.createElementNS('http://www.w3.org/2000/svg', 'polygon');
    area.setAttribute('points', `0,${H} ${coords.join(' ')} ${((pts[pts.length - 1].ply / denom) * W).toFixed(1)},${H}`);
    area.setAttribute('fill', 'rgba(226, 232, 240, 0.16)');
    svg.appendChild(area);

    const line = document.createElementNS('http://www.w3.org/2000/svg', 'polyline');
    line.setAttribute('points', coords.join(' '));
    line.setAttribute('fill', 'none');
    line.setAttribute('stroke', '#26c6da');
    line.setAttribute('stroke-width', '2.5');
    svg.appendChild(line);

    const curX = (Math.min(state.cur, denom) / denom) * W;
    const cursorLine = document.createElementNS('http://www.w3.org/2000/svg', 'line');
    cursorLine.setAttribute('x1', curX);
    cursorLine.setAttribute('x2', curX);
    cursorLine.setAttribute('y1', 0);
    cursorLine.setAttribute('y2', H);
    cursorLine.setAttribute('stroke', '#7a66f4');
    cursorLine.setAttribute('stroke-width', '2');
    svg.appendChild(cursorLine);
  }

  // Move Classification Counts
  const countsBox = el('summaryCounts');
  countsBox.innerHTML = '';
  const mapCounts = {};
  for (const m of state.moves) {
    if (m.symbol) mapCounts[m.symbol] = (mapCounts[m.symbol] || 0) + 1;
  }
  for (const key of ['!!', '!', '!?', '+++', '++', '+', '/', 'miss', '?!', '?', '??']) {
    const info = SYMBOL_INFO[key];
    const chip = document.createElement('div');
    chip.className = 'mini-count-chip';
    chip.innerHTML = `<img src="./web/assets/icons/${info.stem}.png" alt="" /><span>${trWeb(`anno.${key}`)}</span><span style="margin-left:auto;color:${info.color}">${mapCounts[key] || 0}</span>`;
    countsBox.appendChild(chip);
  }
}

function renderAll(animateBadge = false) {
  renderBoard(animateBadge);
  renderEvalAndCoach();
  renderMovesTable();
  renderSummaryAndGraph();
}

function gotoMove(idx, animate = true) {
  exitAltMode(false);
  const target = Math.max(0, Math.min(state.moves.length, idx));
  const prev = state.cur;
  state.cur = target;
  clearSelection(false);
  renderAll(animate && target > 0);
  if (animate && target > 0 && target !== prev) {
    const m = state.moves[target - 1];
    try {
      playMoveSfx(new Chess(m.fenBefore), m, new Chess(m.fenAfter), m.symbol);
    } catch { /* ignore */ }
  }
}

// Helper: Null-move threat probe matching analysis.py:_probe_null_threat
async function probeNullThreat(fenAfter, mover, depth) {
  const bAfter = new Chess(fenAfter);
  if (bAfter.inCheck() || bAfter.isGameOver()) return { cp: null, san: '' };
  const parts = bAfter.fen().split(' ');
  parts[1] = mover;
  parts[3] = '-';
  let nullFen;
  try {
    const bn = new Chess(parts.join(' '));
    if (bn.inCheck()) return { cp: null, san: '' };
    nullFen = bn.fen();
  } catch {
    return { cp: null, san: '' };
  }
  const res = await engine.analyzePosition(nullFen, { depth: Math.max(6, Math.min(9, depth - 3)), multiPv: 1 });
  const top = res.lines[0];
  if (!top) return { cp: null, san: '' };
  let san = '';
  if (res.bestMove && res.bestMove.length >= 4) {
    try {
      const tb = new Chess(nullFen);
      const bm = tb.move({ from: res.bestMove.slice(0, 2), to: res.bestMove.slice(2, 4), promotion: res.bestMove[4] });
      if (bm) san = bm.san;
    } catch { /* ignore */ }
  }
  return { cp: top.cp, san };
}

function importCalibrateCp(rawCp, useModern) {
  if (rawCp == null) return 0;
  if (!useModern || Math.abs(rawCp) >= 9000) return Math.trunc(rawCp);
  const sign = rawCp >= 0 ? 1 : -1;
  const a = Math.abs(Number(rawCp));
  return Math.round(sign * ((a * 0.82) / (1.0 + a / 2400.0)));
}

function attacksValuableEnemy(board, sq, mover) {
  const opp = mover === 'w' ? 'b' : 'w';
  const pc = board.get(sq);
  if (!pc || pc.color !== mover) return false;
  const myVal = PIECE_VAL[pc.type] || 0;
  const parts = board.fen().split(' ');
  parts[1] = mover;
  parts[3] = '-';
  try {
    const tb = new Chess(parts.join(' '));
    for (const mv of tb.moves({ square: sq, verbose: true })) {
      const tpc = board.get(mv.to);
      if (!tpc || tpc.color !== opp || tpc.type === 'p' || tpc.type === 'k') continue;
      if ((PIECE_VAL[tpc.type] || 0) > myVal || !board.isAttacked(mv.to, opp)) return true;
    }
  } catch { /* ignore */ }
  return false;
}

async function analyzePositionCached(fen, depth, multiPv = 3, allowForced = true) {
  const b = new Chess(fen);
  if (b.isGameOver()) {
    const mateCp = b.isCheckmate() ? -10000 : 0;
    return { bestMove: '', lines: [{ cp: mateCp, mate: b.isCheckmate() ? -1 : null, pvUci: [] }] };
  }
  const legal = b.moves({ verbose: true });
  if (allowForced && legal.length === 1) {
    const onlyMv = legal[0];
    const uci = onlyMv.from + onlyMv.to + (onlyMv.promotion || '');
    const keyF = `${fen}|${Math.max(8, depth - 2)}|1`;
    if (state.posEvalCache.has(keyF)) return state.posEvalCache.get(keyF);
    const res = await engine.analyzePosition(fen, { depth: Math.max(8, depth - 2), multiPv: 1 });
    res.forcedUci = uci;
    state.posEvalCache.set(keyF, res);
    return res;
  }
  const key = `${fen}|${depth}|${multiPv}`;
  if (state.posEvalCache.has(key)) return state.posEvalCache.get(key);
  const res = await engine.analyzePosition(fen, { depth, multiPv });
  if (state.posEvalCache.size > 240) state.posEvalCache.clear();
  state.posEvalCache.set(key, res);
  return res;
}

async function classifyEvaluatedMove({
  m,
  beforeRes,
  afterRes,
  prevMove = null,
  prevSelf = null,
  bookBroken = true,
  depth = 12,
  useModern = true,
  rawWElo = 2000,
  rawBElo = 2000,
  sacThreshold = 2,
  onTrickyProbe = null,
}) {
  const mover = m.color;
  const opp = mover === 'w' ? 'b' : 'w';
  const bestLine = beforeRes.lines[0] || { cp: 0, mate: null, pvUci: [] };
  const secLine = beforeRes.lines[1] || null;
  const oppLine = afterRes.lines[0] || { cp: 0, mate: null, pvUci: [] };

  const bestCp = importCalibrateCp(bestLine.cp, useModern);
  const secondCp = secLine ? importCalibrateCp(secLine.cp, useModern) : null;
  let afterCpMover = importCalibrateCp(-oppLine.cp, useModern);

  const bestUci = beforeRes.bestMove || (bestLine.pvUci[0] || '');
  let isBest = m.uci === bestUci || Math.abs(bestCp - afterCpMover) <= 2;

  const bBefore = new Chess(m.fenBefore);
  const bAfter = new Chess(m.fenAfter);
  const attacksPiece = attacksValuableEnemy(bAfter, m.to, mover);
  const movedPc = bBefore.get(m.from);
  if (
    !isBest &&
    useModern &&
    afterCpMover >= bestCp + 5 &&
    !m.repeats &&
    (m.ply <= 16 || attacksPiece || (movedPc && ['n', 'b', 'r', 'q'].includes(movedPc.type) && !['1', '8'].includes(m.to[1])))
  ) {
    isBest = true;
    afterCpMover = bestCp;
  }

  const rawElo = mover === 'w' ? rawWElo : rawBElo;
  const [resolvedSys] = resolveRatingSystem(
    state.headers,
    settings.ratingSystem,
    settings.autoDetectRatingSystem,
    state.pgnText,
  );
  const classElo = settings.ratingAdjustedAnnotations ? toCanonicalElo(rawElo, resolvedSys) : 2000;
  const ep = (v) => (useModern ? expectedPointsPct(v, classElo) : 50 + 50 * (2 / (1 + Math.exp(-0.00368208 * v)) - 1));

  const bestWp = ep(bestCp);
  const secondWp = secondCp != null ? ep(secondCp) : null;
  const playedWpAfter = ep(afterCpMover);
  const loss = isBest ? 0.0 : Math.max(0.0, bestWp - playedWpAfter);

  let beforeCp;
  let wpBefore;
  if (m.ply === 1 && m.fenBefore === new Chess().fen()) {
    beforeCp = 0;
    wpBefore = 50.0;
  } else if (prevMove && prevMove.cpBefore != null && prevMove.cpAfter != null) {
    const prevW = prevMove.cpAfter;
    beforeCp = mover === 'w' ? prevW : -prevW;
    wpBefore = ep(beforeCp);
  } else {
    beforeCp = bestCp;
    wpBefore = bestWp;
  }

  const afterCpWhite = mover === 'w' ? afterCpMover : -afterCpMover;
  let bestSan = '';
  if (bestUci.length >= 4) {
    try {
      const tb = new Chess(m.fenBefore);
      const bm = tb.move({ from: bestUci.slice(0, 2), to: bestUci.slice(2, 4), promotion: bestUci.length > 4 ? bestUci[4] : undefined });
      bestSan = bm ? bm.san : bestUci;
    } catch { bestSan = bestUci; }
  }
  const afterPvSan = [];
  if (oppLine.pvUci && oppLine.pvUci.length) {
    try {
      const tb = new Chess(m.fenAfter);
      for (const u of oppLine.pvUci.slice(0, 3)) {
        if (u.length < 4) break;
        const pm = tb.move({ from: u.slice(0, 2), to: u.slice(2, 4), promotion: u.length > 4 ? u[4] : undefined });
        if (!pm) break;
        afterPvSan.push(pm.san);
      }
    } catch { /* ignore */ }
  }

  const isRecapture = !!(prevMove && prevMove.captured && m.captured && prevMove.to === m.to);
  const isCapture = !!m.captured;
  const preAttackedFreePiece = !!(
    isCapture &&
    prevMove &&
    prevMove.fenBefore &&
    !bBefore.isAttacked(m.to, opp) &&
    new Chess(prevMove.fenBefore).get(m.to)?.type === bBefore.get(m.to)?.type &&
    new Chess(prevMove.fenBefore).isAttacked(m.to, mover)
  );
  const pendulumReturn = !!(prevSelf && !isCapture && m.from === prevSelf.to && m.to === prevSelf.from);
  const prevCritical = !!(prevMove && ['!!', '!'].includes(prevMove.symbol));
  const sac = isSacrifice(m.fenBefore, m.uci, sacThreshold);
  const maxBrilLoss = settings.lenientBrilliant ? 5.0 : 2.5;
  const underpromo = m.promotion && m.promotion !== 'q'
    ? isBrilliantUnderpromotion(m.fenBefore, m.uci, isBest, loss, maxBrilLoss, secondWp, bestWp)
    : false;

  let matDiffBefore = 0;
  for (const row of bBefore.board()) {
    for (const pc of row) {
      if (pc) matDiffBefore += (pc.color === mover ? 1 : -1) * (PIECE_VAL[pc.type] || 0);
    }
  }
  const alreadyOverwhelming = matDiffBefore >= 7 && wpBefore >= 80.0 && (secondWp == null || secondWp >= 75.0);

  let trickyType = '';
  let trickyThreat = '';
  if (
    useModern &&
    !( !bookBroken && m.isBookCandidate && loss <= 6.5 ) &&
    !isBest &&
    !isRecapture &&
    !m.repeats &&
    !pendulumReturn &&
    loss >= 1.2 && loss <= 10.5 &&
    playedWpAfter >= 20.0 && playedWpAfter <= 84.0
  ) {
    if (onTrickyProbe) onTrickyProbe(m.san);
    const np = await probeNullThreat(m.fenAfter, mover, depth);
    const nullCp = np.cp != null ? importCalibrateCp(np.cp, useModern) : null;
    let bestNullCp = null;
    if (nullCp != null && (nullCp - afterCpMover >= 120 || nullCp >= 9000) && bestUci && bestUci !== m.uci) {
      try {
        const bba = new Chess(m.fenBefore);
        bba.move({ from: bestUci.slice(0, 2), to: bestUci.slice(2, 4), promotion: bestUci.length > 4 ? bestUci[4] : undefined });
        const bnp = await probeNullThreat(bba.fen(), mover, depth);
        if (bnp.cp != null) bestNullCp = importCalibrateCp(bnp.cp, useModern);
      } catch { /* ignore */ }
    }
    const a0 = afterRes.lines[0] ? ep(importCalibrateCp(afterRes.lines[0].cp, useModern)) : null;
    const a1 = afterRes.lines[1] ? ep(importCalibrateCp(afterRes.lines[1].cp, useModern)) : null;
    const a2 = afterRes.lines[2] ? ep(importCalibrateCp(afterRes.lines[2].cp, useModern)) : null;
    const oppSecondDropWp = a0 != null && a1 != null ? Math.max(0, a0 - a1) : 0;
    const oppThirdDropWp = a0 != null && a2 != null ? Math.max(0, a0 - a2) : oppSecondDropWp;
    const oppCapsMoved = !!(oppLine.pvUci && oppLine.pvUci[0] && oppLine.pvUci[0].slice(2, 4) === m.to);

    trickyType = detectTrickyGeometry(m.fenBefore, m.uci, {
      nullCp,
      nullSan: np.san,
      afterCp: afterCpMover,
      bestNullCp,
      oppSecondDropWp,
      oppThirdDropWp,
      oppCapturesMoved: oppCapsMoved,
      elo: classElo,
    });
    if (trickyType) trickyThreat = np.san;
  }

  let symbol;
  let nextBookBroken = bookBroken;
  if (!bookBroken && m.isBookCandidate && loss <= 6.5) {
    symbol = '/';
  } else {
    nextBookBroken = true;
    if (bBefore.moves().length === 1) {
      symbol = 'forced';
    } else {
      const fn = useModern ? classifyModern : classifyLegacy;
      symbol = fn({
        loss,
        isBest,
        playedWpAfter,
        bestWp,
        secondWp,
        sacrifice: sac,
        wpBefore,
        lenient: settings.lenientBrilliant,
        underpromoBrilliant: underpromo,
        cpBefore: beforeCp,
        cpAfter: afterCpMover,
        bestCp,
        isRecapture,
        inCheck: bBefore.inCheck(),
        givesCheck: bAfter.inCheck(),
        phase: m.ply <= 16 ? 'opening' : 'middlegame',
        repeatsPosition: m.repeats,
        isCapture,
        preAttackedFreePiece,
        pendulumReturn,
        attacksPiece,
        prevCritical,
        alreadyOverwhelming,
        isTricky: Boolean(trickyType),
        trickyType,
        matDiffBefore,
        elo: classElo,
        isCheckmate: bAfter.isCheckmate(),
        secondCp,
        ratingAdjusted: settings.ratingAdjustedAnnotations,
      });
    }
  }

  m.symbol = symbol;
  m.book = symbol === '/';
  m.analysed = true;
  m.pending = false;
  m.error = '';
  m.cpBefore = mover === 'w' ? beforeCp : -beforeCp;
  m.cpAfter = afterCpWhite;
  m.bestCp = bestCp;
  m.secondCp = secondCp;
  m.bestSan = bestSan;
  m.bestUci = bestUci;
  m.afterPvUci = oppLine.pvUci || [];
  m.afterPvSan = afterPvSan;
  m.loss = loss;
  m.epBefore = wpBefore;
  m.epAfter = playedWpAfter;
  m.trickyType = symbol === '!?' ? trickyType : '';
  m.trickyThreat = symbol === '!?' ? trickyThreat : '';
  m.brilliantType = symbol === '!!' ? brilliantCategory(m.fenBefore, m.uci) : '';
  m.evalText = bAfter.isCheckmate()
    ? (mover === 'w' ? 'M' : '-M')
    : formatEvalText(afterCpWhite, oppLine.mate != null ? (mover === 'w' ? -oppLine.mate : oppLine.mate) : null);

  return nextBookBroken;
}

// Single-pass N+1 MultiPV=3 engine review matching desktop analysis.py parity
async function analyzeGame() {
  if (state.analyzing) {
    stopAnalysis();
    return;
  }
  if (!state.moves.length) {
    showToast(trWeb('toast.load_first'));
    return;
  }

  state.altEvalToken += 1;
  state.analyzing = true;
  btnAnalyze.textContent = trWeb('btn.stop');
  progressWrap.classList.remove('hidden');
  progressFill.style.width = '0%';
  progressLabel.textContent = trWeb('prog.starting');

  const depth = Number(settings.depth) || 12;
  const totalPlies = state.moves.length;
  const useModern = settings.annotationSystem === 'modern';
  const sacThreshold = 2;

  try {
    const fens = [state.startFen, ...state.moves.map((m) => m.fenAfter)];
    const evals = new Array(fens.length);

    for (let i = 0; i < fens.length; i++) {
      if (!state.analyzing) break;
      progressFill.style.width = `${Math.round((i / fens.length) * 100)}%`;
      progressLabel.textContent = trWeb('prog.step', { cur: Math.min(i + 1, totalPlies), total: totalPlies, depth });
      evals[i] = await analyzePositionCached(fens[i], depth, 3, i > 0);
    }

    if (!state.analyzing) {
      showToast(trWeb('toast.stopped'));
      return;
    }

    const rawWElo = Number(state.headers.WhiteElo || 2000) || 2000;
    const rawBElo = Number(state.headers.BlackElo || 2000) || 2000;
    let bookBroken = false;

    for (let i = 0; i < totalPlies; i++) {
      if (!state.analyzing) break;
      bookBroken = await classifyEvaluatedMove({
        m: state.moves[i],
        beforeRes: evals[i],
        afterRes: evals[i + 1],
        prevMove: i > 0 ? state.moves[i - 1] : null,
        prevSelf: i >= 2 ? state.moves[i - 2] : null,
        bookBroken,
        depth,
        useModern,
        rawWElo,
        rawBElo,
        sacThreshold,
        onTrickyProbe: (san) => {
          progressLabel.textContent = trWeb('prog.tricky', { san });
        },
      });
    }

    if (!state.analyzing) {
      showToast(trWeb('toast.stopped'));
      return;
    }

    progressFill.style.width = '100%';
    showToast(trWeb('toast.complete'));
    renderAll(true);
  } catch (err) {
    if (err && err.message !== 'ABORTED') {
      console.error(err);
      showToast(trWeb('toast.engine_err', { msg: err.message }));
    }
  } finally {
    state.analyzing = false;
    btnAnalyze.textContent = trWeb('btn.analyze');
    progressWrap.classList.add('hidden');
  }
}

function stopAnalysis() {
  state.analyzing = false;
  engine.stop();
}

async function pumpAltEvalQueue() {
  if (state.altEvalRunning) return;
  if (state.analyzing) stopAnalysis();
  state.altEvalRunning = true;
  el('btnEvalAlt').disabled = true;

  try {
    while (state.altMode) {
      const token = state.altEvalToken;
      const targetIdx = state.altSteps.findIndex((s) => !s.analysed && !s.error);
      if (targetIdx < 0) break;

      const st = state.altSteps[targetIdx];
      const depth = Math.min(14, Number(settings.depth) || 12);
      const useModern = settings.annotationSystem === 'modern';
      const rawWElo = Number(state.headers.WhiteElo || 2000) || 2000;
      const rawBElo = Number(state.headers.BlackElo || 2000) || 2000;
      const prevMove = targetIdx > 0
        ? state.altSteps[targetIdx - 1]
        : (state.altAnchor > 0 ? state.moves[state.altAnchor - 1] : null);
      const prevSelf = targetIdx >= 2
        ? state.altSteps[targetIdx - 2]
        : (state.altAnchor + targetIdx >= 2 ? state.moves[state.altAnchor + targetIdx - 2] : null);
      const anchorBroken = Boolean(
        (state.altAnchor > 0 && state.moves[state.altAnchor - 1] && !state.moves[state.altAnchor - 1].book) ||
        (prevMove && prevMove.analysed && !prevMove.book)
      );

      try {
        const beforeRes = await analyzePositionCached(st.fenBefore, depth, 3, true);
        if (!state.altMode || state.altEvalToken !== token) continue;
        const afterRes = await analyzePositionCached(st.fenAfter, depth, 3, true);
        if (!state.altMode || state.altEvalToken !== token) continue;

        await classifyEvaluatedMove({
          m: st,
          beforeRes,
          afterRes,
          prevMove,
          prevSelf,
          bookBroken: anchorBroken,
          depth,
          useModern,
          rawWElo,
          rawBElo,
          sacThreshold: 2,
        });
        if (!state.altMode || state.altEvalToken !== token) continue;

        if (state.altCur === targetIdx + 1) {
          renderAll(['!!', '!?', '!'].includes(st.symbol));
          if (st.symbol === '!!') sfx.play('brilliant', settings.soundEnabled);
        }
      } catch (err) {
        if (err && err.message === 'ABORTED') {
          continue;
        }
        console.error(err);
        st.pending = false;
        st.error = err?.message || 'Analysis failed';
        if (state.altMode && state.altCur === targetIdx + 1) {
          renderAll(false);
        }
      }
    }
  } finally {
    state.altEvalRunning = false;
    el('btnEvalAlt').disabled = false;
  }
}

async function analyzeAltPosition() {
  if (!state.altMode || !state.altSteps.length || state.altCur < 1) return;
  const st = state.altSteps[state.altCur - 1];
  const depth = Math.min(14, Number(settings.depth) || 12);
  state.posEvalCache.delete(`${st.fenBefore}|${depth}|3`);
  state.posEvalCache.delete(`${st.fenAfter}|${depth}|3`);
  st.analysed = false;
  st.error = '';
  st.pending = true;
  state.altEvalToken += 1;
  renderAll(false);
  pumpAltEvalQueue();
}

// Library UI
function renderLibrary() {
  const q = el('libSearch').value;
  const favOnly = el('libFavOnly').checked;
  const sortBy = el('libSort').value;
  const rows = library.list({ search: q, playerName: settings.playerName, favoritesOnly: favOnly, sortBy });

  const brilYours = rows.reduce((s, r) => s + r.brilliant_yours, 0);
  const trickyYours = rows.reduce((s, r) => s + r.tricky_yours, 0);
  el('libBrilSummary').textContent = trWeb('lib.bril_summary', { n: brilYours, games: rows.length });
  el('libTrickySummary').textContent = trWeb('lib.tricky_summary', { n: trickyYours });

  const listEl = el('libList');
  listEl.innerHTML = '';
  if (!rows.length) {
    const emptyEl = document.createElement('div');
    emptyEl.style.cssText = 'color:#94a3b8;font-size:13px;padding:12px;';
    emptyEl.textContent = trWeb('lib.empty');
    listEl.appendChild(emptyEl);
  } else {
    for (const row of rows) {
      const item = document.createElement('div');
      item.className = 'lib-row';
      const trickyBadge = row.tricky_total > 0 ? '<img src="./web/assets/icons/tricky.png" width="16" height="16" alt="Tricky" />' : '';
      const brilBadge = row.brilliant_total > 0 ? '<img src="./web/assets/icons/brilliant.png" width="16" height="16" alt="Brilliant" />' : '';
      item.innerHTML = `
        <div class="lib-row-main">
          <div class="lib-row-title">${row.favorite ? '★ ' : ''}${trickyBadge}${brilBadge}<span>${row.title}</span></div>
          <div class="lib-row-sub">${row.white} vs ${row.black} • ${row.result} • ${trWeb('lib.moves_unit', { n: row.moves })} • W ${row.white_acc != null ? row.white_acc.toFixed(0) + '%' : '—'} / B ${row.black_acc != null ? row.black_acc.toFixed(0) + '%' : '—'}</div>
        </div>
        <div class="lib-row-actions">
          <button class="mini-btn" data-act="fav" type="button">${row.favorite ? trWeb('lib.unstar') : '★'}</button>
          <button class="mini-btn" data-act="ren" type="button">${trWeb('lib.rename')}</button>
          <button class="mini-btn" data-act="del" type="button">${trWeb('lib.del')}</button>
        </div>
      `;
      item.querySelector('.lib-row-main').onclick = () => {
        const parsed = parsePgnText(row.pgn) || { headers: { White: row.white, Black: row.black, Result: row.result }, startFen: new Chess().fen(), history: [], rawPgn: row.pgn };
        loadParsedGame(parsed, { savedRecord: row });
        el('modalLibrary').classList.add('hidden');
        showToast(trWeb('toast.loaded_saved', { title: row.title }));
      };
      item.querySelector('[data-act="fav"]').onclick = () => {
        library.toggleFavorite(row.id);
        renderLibrary();
      };
      item.querySelector('[data-act="ren"]').onclick = () => {
        const nextTitle = window.prompt(trWeb('lib.rename_prompt'), row.title);
        if (nextTitle && nextTitle.trim()) {
          library.rename(row.id, nextTitle.trim());
          renderLibrary();
        }
      };
      item.querySelector('[data-act="del"]').onclick = () => {
        library.delete(row.id);
        renderLibrary();
      };
      listEl.appendChild(item);
    }
  }

  // Library Statistics Tab
  const stats = WebGameLibrary.aggregateStats(rows);
  const movesGrid = el('libStatsMoves');
  movesGrid.innerHTML = '';
  for (const sym of MOVE_STAT_KEYS) {
    const info = SYMBOL_INFO[sym];
    const card = document.createElement('div');
    card.className = 'stat-card';
    card.style.borderLeftColor = info.color;
    card.innerHTML = `<img src="./web/assets/icons/${info.stem}.png" alt="" /><span class="stat-card-name">${trWeb(`anno.${sym}`)}</span><span class="stat-card-val" style="color:${info.color}">${stats.movesYours[sym] || 0}</span>`;
    movesGrid.appendChild(card);
  }

  const outGrid = el('libStatsOutcomes');
  outGrid.innerHTML = '';
  const outSpecs = [
    ['checkmated_opp', 'Checkmated Opponent', 'checkmate_black', '#4caf50'],
    ['checkmated_you', 'You Were Checkmated', 'checkmate_white', '#f44336'],
    ['draws', 'Draws', 'draw_white', '#94a3b8'],
    ['resigned_opp', 'Opponent Resigned', 'resign_black', '#4caf50'],
    ['resigned_you', 'You Resigned', 'resign_white', '#e57373'],
    ['abandoned_opp', 'Opponent Abandoned', 'abandon_black', '#66bb6a'],
    ['abandoned_you', 'You Abandoned', 'abandon_white', '#fb8c00'],
    ['timeout_opp', 'Opponent Timed Out', 'timeout_black', '#26c6da'],
    ['timeout_you', 'You Timed Out', 'timeout_white', '#ff9800'],
  ];
  for (const [k, , stem, col] of outSpecs) {
    const card = document.createElement('div');
    card.className = 'stat-card';
    card.style.borderLeftColor = col;
    card.innerHTML = `<img src="./web/assets/icons/${stem}.png" alt="" /><span class="stat-card-name">${trWeb(`out.${k}`)}</span><span class="stat-card-val" style="color:${col}">${stats[k] || 0}</span>`;
    outGrid.appendChild(card);
  }
}

// Pointer / Touch Tap & Drag Interaction on Board
function squareFromPoint(clientX, clientY) {
  const rect = boardEl.getBoundingClientRect();
  if (clientX < rect.left || clientX > rect.right || clientY < rect.top || clientY > rect.bottom) return null;
  const viewCol = Math.min(7, Math.max(0, Math.floor(((clientX - rect.left) / rect.width) * 8)));
  const viewRow = Math.min(7, Math.max(0, Math.floor(((clientY - rect.top) / rect.height) * 8)));
  const fIdx = state.flipped ? 7 - viewCol : viewCol;
  const rIdx = state.flipped ? 7 - viewRow : viewRow;
  return `${'abcdefgh'[fIdx]}${8 - rIdx}`;
}

boardEl.addEventListener('dragstart', (e) => e.preventDefault());

boardEl.addEventListener('contextmenu', (e) => {
  if (!state.setupMode) return;
  e.preventDefault();
  const sq = squareFromPoint(e.clientX, e.clientY);
  if (sq && state.setupGrid[sq]) {
    delete state.setupGrid[sq];
    renderBoard(false);
  }
});

boardEl.addEventListener('dragover', (e) => {
  if (!state.setupMode) return;
  e.preventDefault();
  const sq = squareFromPoint(e.clientX, e.clientY);
  boardEl.querySelectorAll('.setup-drop-target').forEach((n) => n.classList.remove('setup-drop-target'));
  if (sq) {
    const target = boardEl.querySelector(`[data-sq="${sq}"]`);
    if (target) target.classList.add('setup-drop-target');
  }
});

boardEl.addEventListener('dragleave', () => {
  boardEl.querySelectorAll('.setup-drop-target').forEach((n) => n.classList.remove('setup-drop-target'));
});

boardEl.addEventListener('drop', (e) => {
  if (!state.setupMode) return;
  e.preventDefault();
  boardEl.querySelectorAll('.setup-drop-target').forEach((n) => n.classList.remove('setup-drop-target'));
  const code = e.dataTransfer?.getData('text/plain') || state.setupPaletteDrag || '';
  const sq = squareFromPoint(e.clientX, e.clientY);
  state.setupPaletteDrag = null;
  if (!sq) return;
  if (code === 'erase') {
    delete state.setupGrid[sq];
  } else if (PIECE_ASSET[code]) {
    state.setupGrid[sq] = code;
  }
  renderBoard(false);
});

boardEl.addEventListener('pointerdown', (e) => {
  if (e.button !== 0 && e.pointerType === 'mouse') return;
  const sq = squareFromPoint(e.clientX, e.clientY);
  if (!sq) return;

  if (state.setupMode) {
    const existing = state.setupGrid[sq];
    if (existing) {
      try { boardEl.setPointerCapture?.(e.pointerId); } catch { /* ignore */ }
      state.drag = {
        setupBoardDrag: true,
        sq,
        pcode: existing,
        startX: e.clientX,
        startY: e.clientY,
        dragging: false,
        ghost: null,
      };
      return;
    }
    if (state.setupBrush === 'erase') {
      delete state.setupGrid[sq];
    } else if (PIECE_ASSET[state.setupBrush]) {
      state.setupGrid[sq] = state.setupBrush;
    }
    renderBoard(false);
    return;
  }

  if (state.selectedSq && state.legalTargets.has(sq)) {
    handleUserMoveChoice(state.legalTargets.get(sq));
    return;
  }

  const { fen } = currentBoardAndMove();
  const c = new Chess(fen);
  const pc = c.get(sq);
  if (!pc || pc.color !== c.turn()) {
    clearSelection(true);
    return;
  }

  const wasSame = state.selectedSq === sq;
  selectSquare(sq);
  try { boardEl.setPointerCapture?.(e.pointerId); } catch { /* ignore synthetic events */ }
  state.drag = {
    sq,
    pc,
    wasSame,
    startX: e.clientX,
    startY: e.clientY,
    dragging: false,
    ghost: null,
  };
});

boardEl.addEventListener('pointermove', (e) => {
  const d = state.drag;
  if (!d) return;
  if (!d.dragging && Math.hypot(e.clientX - d.startX, e.clientY - d.startY) >= 8) {
    d.dragging = true;
    const pcode = d.setupBoardDrag ? d.pcode : (d.pc.color + d.pc.type);
    const ghost = document.createElement('img');
    ghost.className = 'drag-ghost';
    ghost.src = `./web/assets/pieces/${PIECE_ASSET[pcode]}`;
    document.body.appendChild(ghost);
    d.ghost = ghost;
  }
  if (d.dragging && d.ghost) {
    d.ghost.style.left = `${e.clientX}px`;
    d.ghost.style.top = `${e.clientY}px`;
  }
});

const endDrag = (e) => {
  const d = state.drag;
  if (!d) return;
  state.drag = null;
  if (d.ghost) d.ghost.remove();
  const dropSq = squareFromPoint(e.clientX, e.clientY);
  if (d.setupBoardDrag) {
    if (d.dragging) {
      delete state.setupGrid[d.sq];
      if (dropSq) state.setupGrid[dropSq] = d.pcode;
      renderBoard(false);
    } else if (state.setupBrush === 'erase') {
      delete state.setupGrid[d.sq];
      renderBoard(false);
    } else if (PIECE_ASSET[state.setupBrush]) {
      if (state.setupGrid[d.sq] === state.setupBrush) {
        delete state.setupGrid[d.sq];
      } else {
        state.setupGrid[d.sq] = state.setupBrush;
      }
      renderBoard(false);
    }
    return;
  }
  if (d.dragging) {
    if (dropSq && dropSq !== d.sq && state.legalTargets.has(dropSq)) {
      handleUserMoveChoice(state.legalTargets.get(dropSq));
    } else if (dropSq !== d.sq) {
      clearSelection(true);
    }
  } else if (d.wasSame) {
    clearSelection(true);
  }
};

boardEl.addEventListener('pointerup', endDrag);
boardEl.addEventListener('pointercancel', endDrag);

// Toolbar & Buttons Wiring
el('btnFile').onclick = () => {
  el('inputPgnText').value = state.pgnText || '';
  el('modalFile').classList.remove('hidden');
};

el('btnLoadSample').onclick = () => {
  const parsed = parsePgnText(SAMPLE_TRICKY_PGN);
  loadParsedGame(parsed);
  el('modalFile').classList.add('hidden');
  showToast(trWeb('toast.loaded_sample'));
};

function generateChess960Grid() {
  const rank = new Array(8).fill(null);
  const darkSquares = [1, 3, 5, 7];
  const lightSquares = [0, 2, 4, 6];
  rank[darkSquares[Math.floor(Math.random() * darkSquares.length)]] = 'b';
  rank[lightSquares[Math.floor(Math.random() * lightSquares.length)]] = 'b';
  let empty = rank.map((v, i) => (v === null ? i : -1)).filter((i) => i >= 0);
  const qIdx = empty.splice(Math.floor(Math.random() * empty.length), 1)[0];
  rank[qIdx] = 'q';
  for (let n = 0; n < 2; n++) {
    const nIdx = empty.splice(Math.floor(Math.random() * empty.length), 1)[0];
    rank[nIdx] = 'n';
  }
  empty.sort((a, b) => a - b);
  rank[empty[0]] = 'r';
  rank[empty[1]] = 'k';
  rank[empty[2]] = 'r';

  const grid = {};
  for (let f = 0; f < 8; f++) {
    const file = 'abcdefgh'[f];
    grid[`${file}1`] = `w${rank[f]}`;
    grid[`${file}2`] = 'wp';
    grid[`${file}7`] = 'bp';
    grid[`${file}8`] = `b${rank[f]}`;
  }
  return grid;
}

const blankBtn = el('btnBlankBoard');
if (blankBtn) {
  blankBtn.onclick = () => {
    state.setupMode = false;
    resetToBlankBoard();
    el('modalFile').classList.add('hidden');
  };
}

function setupGridFromFen(fenStr) {
  const grid = {};
  try {
    const c = new Chess(fenStr);
    const b = c.board();
    for (let r = 0; r < 8; r++) {
      for (let f = 0; f < 8; f++) {
        const pc = b[r][f];
        if (pc) {
          grid[`${'abcdefgh'[f]}${8 - r}`] = `${pc.color}${pc.type}`;
        }
      }
    }
  } catch { /* empty */ }
  return grid;
}

function buildSetupFen(sanitize = true) {
  const rows = [];
  for (let r = 8; r >= 1; r--) {
    let row = '';
    let empty = 0;
    for (let f = 0; f < 8; f++) {
      const sq = `${'abcdefgh'[f]}${r}`;
      const pcode = state.setupGrid[sq];
      if (!pcode) {
        empty++;
      } else {
        if (empty) { row += empty; empty = 0; }
        row += pcode[0] === 'w' ? pcode[1].toUpperCase() : pcode[1];
      }
    }
    if (empty) row += empty;
    rows.push(row);
  }
  const c = state.setupCastling;
  let castle = '';
  if (c.K && (!sanitize || (state.setupGrid.e1 === 'wk' && state.setupGrid.h1 === 'wr'))) castle += 'K';
  if (c.Q && (!sanitize || (state.setupGrid.e1 === 'wk' && state.setupGrid.a1 === 'wr'))) castle += 'Q';
  if (c.k && (!sanitize || (state.setupGrid.e8 === 'bk' && state.setupGrid.h8 === 'br'))) castle += 'k';
  if (c.q && (!sanitize || (state.setupGrid.e8 === 'bk' && state.setupGrid.a8 === 'br'))) castle += 'q';
  return `${rows.join('/')} ${state.setupTurn || 'w'} ${castle || '-'} - 0 1`;
}

function updateSetupFenReadout() {
  const inp = el('setupFenInput');
  if (inp) inp.value = buildSetupFen(true);
}

function buildSetupPalette() {
  const wrap = el('setupPalette');
  if (!wrap) return;
  wrap.innerHTML = '';
  const codes = ['wk', 'wq', 'wr', 'wb', 'wn', 'wp', 'bk', 'bq', 'br', 'bb', 'bn', 'bp'];
  for (const code of codes) {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'setup-piece-btn';
    btn.dataset.piece = code;
    btn.draggable = true;
    if (state.setupBrush === code) btn.classList.add('active');
    const img = document.createElement('img');
    img.src = `./web/assets/pieces/${PIECE_ASSET[code]}`;
    img.alt = code;
    img.draggable = false;
    btn.appendChild(img);
    btn.onclick = () => {
      state.setupBrush = code;
      wrap.querySelectorAll('.setup-piece-btn').forEach((n) => n.classList.remove('active'));
      el('btnSetupErase')?.classList.remove('active');
      btn.classList.add('active');
    };
    btn.addEventListener('dragstart', (e) => {
      state.setupPaletteDrag = code;
      if (e.dataTransfer) {
        e.dataTransfer.setData('text/plain', code);
        e.dataTransfer.effectAllowed = 'copy';
        const dragImg = document.createElement('img');
        dragImg.src = `./web/assets/pieces/${PIECE_ASSET[code]}`;
        dragImg.width = 48;
        dragImg.height = 48;
        dragImg.style.cssText = 'position:fixed;top:-9999px;left:-9999px;width:48px;height:48px;pointer-events:none;background:transparent;border:none;box-shadow:none;';
        document.body.appendChild(dragImg);
        try {
          e.dataTransfer.setDragImage(dragImg, 24, 24);
        } catch { /* fallback to browser default */ }
        requestAnimationFrame(() => dragImg.remove());
      }
      state.setupBrush = code;
      wrap.querySelectorAll('.setup-piece-btn').forEach((n) => n.classList.remove('active'));
      el('btnSetupErase')?.classList.remove('active');
      btn.classList.add('active');
    });
    btn.addEventListener('pointerdown', (e) => {
      if (e.pointerType === 'mouse') return;
      state.setupPaletteDrag = code;
      const ghost = document.createElement('img');
      ghost.className = 'drag-ghost';
      ghost.src = `./web/assets/pieces/${PIECE_ASSET[code]}`;
      ghost.style.left = `${e.clientX}px`;
      ghost.style.top = `${e.clientY}px`;
      document.body.appendChild(ghost);
      const move = (ev) => {
        ghost.style.left = `${ev.clientX}px`;
        ghost.style.top = `${ev.clientY}px`;
      };
      const up = (ev) => {
        ghost.remove();
        window.removeEventListener('pointermove', move);
        window.removeEventListener('pointerup', up);
        const sq = squareFromPoint(ev.clientX, ev.clientY);
        if (sq && state.setupMode) {
          state.setupGrid[sq] = code;
          renderBoard(false);
        }
        state.setupPaletteDrag = null;
      };
      window.addEventListener('pointermove', move);
      window.addEventListener('pointerup', up);
    });
    wrap.appendChild(btn);
  }
  const eraseBtn = el('btnSetupErase');
  if (eraseBtn) {
    eraseBtn.onclick = () => {
      state.setupBrush = 'erase';
      wrap.querySelectorAll('.setup-piece-btn').forEach((n) => n.classList.remove('active'));
      eraseBtn.classList.add('active');
    };
  }
}

function enterSetupBoardMode(mode = 'blank') {
  state.setupMode = true;
  state.altMode = false;
  const norm = typeof mode === 'boolean' ? (mode ? 'blank' : 'existing') : String(mode || 'blank');
  if (norm === 'existing') {
    const curFen = currentBoardAndMove().fen;
    state.setupGrid = setupGridFromFen(curFen);
    const parts = (curFen || '').split(' ');
    state.setupTurn = parts[1] === 'b' ? 'b' : 'w';
    const cast = parts[2] || '';
    state.setupCastling = {
      K: cast.includes('K'),
      Q: cast.includes('Q'),
      k: cast.includes('k'),
      q: cast.includes('q'),
    };
  } else if (norm === 'chess960') {
    state.setupGrid = generateChess960Grid();
    state.setupTurn = 'w';
    state.setupCastling = { K: false, Q: false, k: false, q: false };
  } else {
    state.setupGrid = {};
    state.setupTurn = 'w';
    state.setupCastling = { K: false, Q: false, k: false, q: false };
  }
  [['setupCastleK', 'K'], ['setupCastleQ', 'Q'], ['setupCastlek', 'k'], ['setupCastleq', 'q']].forEach(([id, flag]) => {
    const cb = el(id);
    if (cb) cb.checked = Boolean(state.setupCastling[flag]);
  });
  const ts = el('setupTurnSelect');
  if (ts) ts.value = state.setupTurn;
  setActiveSideTab('setup');
  buildSetupPalette();
  renderBoard(false);
}

el('btnSetupBoard')?.addEventListener('click', () => {
  el('modalFile').classList.add('hidden');
  el('modalSetupChoice')?.classList.remove('hidden');
});

el('btnSetupChoiceExisting')?.addEventListener('click', () => {
  el('modalSetupChoice')?.classList.add('hidden');
  enterSetupBoardMode('existing');
});

el('btnSetupChoice960')?.addEventListener('click', () => {
  el('modalSetupChoice')?.classList.add('hidden');
  enterSetupBoardMode('chess960');
});

el('btnSetupChoiceBlank')?.addEventListener('click', () => {
  el('modalSetupChoice')?.classList.add('hidden');
  enterSetupBoardMode('blank');
});

el('setupTurnSelect')?.addEventListener('change', (e) => {
  state.setupTurn = e.target.value === 'b' ? 'b' : 'w';
  updateSetupFenReadout();
});

[['setupCastleK', 'K'], ['setupCastleQ', 'Q'], ['setupCastlek', 'k'], ['setupCastleq', 'q']].forEach(([id, flag]) => {
  el(id)?.addEventListener('change', (e) => {
    state.setupCastling[flag] = Boolean(e.target.checked);
    updateSetupFenReadout();
  });
});

el('btnSetupClear')?.addEventListener('click', () => {
  state.setupGrid = {};
  state.setupCastling = { K: false, Q: false, k: false, q: false };
  ['setupCastleK', 'setupCastleQ', 'setupCastlek', 'setupCastleq'].forEach((id) => {
    const cb = el(id);
    if (cb) cb.checked = false;
  });
  renderBoard(false);
});

el('btnSetupStart')?.addEventListener('click', () => {
  state.setupGrid = setupGridFromFen(new Chess().fen());
  state.setupTurn = 'w';
  state.setupCastling = { K: true, Q: true, k: true, q: true };
  const ts = el('setupTurnSelect');
  if (ts) ts.value = 'w';
  ['setupCastleK', 'setupCastleQ', 'setupCastlek', 'setupCastleq'].forEach((id) => {
    const cb = el(id);
    if (cb) cb.checked = true;
  });
  renderBoard(false);
});

el('btnSetupAnalyze')?.addEventListener('click', () => {
  const vals = Object.values(state.setupGrid);
  const wk = vals.filter((v) => v === 'wk').length;
  const bk = vals.filter((v) => v === 'bk').length;
  if (wk !== 1) {
    showToast(trWeb('setup.err_white_king'));
    return;
  }
  if (bk !== 1) {
    showToast(trWeb('setup.err_black_king'));
    return;
  }
  const fen = buildSetupFen(true);
  try {
    const test = new Chess(fen);
    // Flip check: make sure side NOT to move isn't attacked by side to move
    const parts = fen.split(' ');
    parts[1] = parts[1] === 'w' ? 'b' : 'w';
    const oppTest = new Chess(parts.join(' '));
    if (oppTest.inCheck()) {
      showToast(trWeb('setup.err_opp_in_check'));
      return;
    }
    state.setupMode = false;
    const parsed = parsePgnText(test.fen());
    if (parsed) {
      loadParsedGame(parsed);
      setActiveSideTab('moves');
    }
  } catch {
    showToast(trWeb('setup.err_white_king'));
  }
});

el('btnSocials')?.addEventListener('click', () => {
  el('modalSocials')?.classList.remove('hidden');
});

el('btnDonation')?.addEventListener('click', () => {
  el('modalDonation')?.classList.remove('hidden');
});

function toggleWebFullscreen() {
  if (!document.fullscreenElement) {
    document.documentElement.requestFullscreen?.().catch(() => {});
  } else {
    document.exitFullscreen?.().catch(() => {});
  }
}

el('btnFullscreen')?.addEventListener('click', toggleWebFullscreen);
document.addEventListener('keydown', (e) => {
  if (e.key === 'F11') {
    e.preventDefault();
    toggleWebFullscreen();
  }
});

el('inputPgnFile').onchange = async (e) => {
  const file = e.target.files?.[0];
  if (!file) return;
  el('inputPgnText').value = await file.text();
};

el('btnConfirmLoad').onclick = () => {
  const parsed = parsePgnText(el('inputPgnText').value);
  if (!parsed) {
    showToast(trWeb('toast.parse_err'));
    return;
  }
  loadParsedGame(parsed);
  el('modalFile').classList.add('hidden');
  showToast(trWeb('toast.loaded_game', { n: state.moves.length }));
};

function exportCurrentPgn() {
  const hdrs = Object.entries(state.headers)
    .map(([k, v]) => `[${k} "${v}"]`)
    .join('\n');
  const tokens = [];
  for (let i = 0; i < state.moves.length; i++) {
    const m = state.moves[i];
    if (i % 2 === 0) tokens.push(`${i / 2 + 1}.`);
    const nag = { '!!': '$3', '!': '$1', '!?': '$5', '?!': '$6', '?': '$2', '??': '$4' }[m.symbol] || '';
    const comm = m.analysed ? ` {[%eval ${m.evalText || '0.0'}]}` : '';
    tokens.push(`${m.san}${nag ? ' ' + nag : ''}${comm}`);
  }
  tokens.push(state.headers.Result || '*');
  return `${hdrs}\n\n${tokens.join(' ')}`;
}

el('btnCopyPgn').onclick = async () => {
  await navigator.clipboard.writeText(exportCurrentPgn());
  showToast(trWeb('toast.copied_pgn'));
};

el('btnCopyFen').onclick = async () => {
  await navigator.clipboard.writeText(currentBoardAndMove().fen);
  showToast(trWeb('toast.copied_fen'));
};

el('btnDownloadPgn').onclick = () => {
  const blob = new Blob([exportCurrentPgn()], { type: 'text/plain;charset=utf-8' });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = `${(state.headers.White || 'white')}_vs_${(state.headers.Black || 'black')}.pgn`;
  a.click();
  URL.revokeObjectURL(a.href);
};

el('btnLibrary').onclick = () => {
  renderLibrary();
  el('modalLibrary').classList.remove('hidden');
};

['libSearch', 'libFavOnly', 'libSort'].forEach((id) => {
  el(id).addEventListener(id === 'libSearch' ? 'input' : 'change', renderLibrary);
});

el('libTabGamesBtn').onclick = () => {
  el('libTabGamesBtn').classList.add('active');
  el('libTabStatsBtn').classList.remove('active');
  el('libPaneGames').classList.remove('hidden');
  el('libPaneStats').classList.add('hidden');
};

el('libTabStatsBtn').onclick = () => {
  el('libTabStatsBtn').classList.add('active');
  el('libTabGamesBtn').classList.remove('active');
  el('libPaneStats').classList.remove('hidden');
  el('libPaneGames').classList.add('hidden');
};

// Merged Save & Rename Button (auto-saves immediately; Shift-click skips prompt)
el('btnSave').onclick = (e) => {
  if (!state.moves.length && !state.pgnText) {
    showToast(trWeb('toast.save_empty'));
    return;
  }
  const existing = state.libId ? library.getById(state.libId) : null;
  const saved = library.save({
    headers: state.headers,
    pgn: exportCurrentPgn(),
    results: state.moves,
    title: existing?.title || '',
    playerName: settings.playerName,
  });
  state.libId = saved.id;
  if (!e.shiftKey) {
    const customTitle = window.prompt(trWeb('lib.save_prompt'), saved.title);
    if (customTitle && customTitle.trim()) {
      library.rename(saved.id, customTitle.trim());
    }
  }
  showToast(trWeb('toast.saved_title', { title: library.getById(saved.id)?.title || saved.title }));
};

// Settings Modal
el('btnSettings').onclick = () => {
  el('setPlayerName').value = settings.playerName;
  el('setDepth').value = settings.depth;
  el('setDepthVal').textContent = settings.depth;
  el('setTheme').value = settings.theme;
  el('setEvalFormula').value = settings.evalFormula;
  el('setAnnoSystem').value = settings.annotationSystem;
  el('setLenient').checked = settings.lenientBrilliant;
  el('setRatingAdjusted').checked = settings.ratingAdjustedAnnotations;
  el('setRatingSystem').value = settings.ratingSystem || 'chesscom';
  el('setAutoDetectRating').checked = settings.autoDetectRatingSystem !== false;
  el('setSound').checked = settings.soundEnabled;
  el('modalSettings').classList.remove('hidden');
};

el('setDepth').oninput = () => {
  el('setDepthVal').textContent = el('setDepth').value;
};

el('btnSaveSettings').onclick = () => {
  settings.playerName = el('setPlayerName').value.trim();
  settings.depth = Number(el('setDepth').value);
  settings.theme = el('setTheme').value;
  settings.evalFormula = el('setEvalFormula').value;
  settings.annotationSystem = el('setAnnoSystem').value;
  settings.lenientBrilliant = el('setLenient').checked;
  settings.ratingAdjustedAnnotations = el('setRatingAdjusted').checked;
  settings.ratingSystem = el('setRatingSystem').value || 'chesscom';
  settings.autoDetectRatingSystem = el('setAutoDetectRating').checked;
  settings.soundEnabled = el('setSound').checked;
  saveSettings(settings);
  applyTheme(settings.theme);
  renderAll(false);
  el('modalSettings').classList.add('hidden');
  showToast(trWeb('toast.settings_applied'));
};

// Modal close handlers
document.querySelectorAll('[data-close]').forEach((btn) => {
  btn.onclick = () => el(btn.dataset.close).classList.add('hidden');
});

// Panel tabs
const setActiveSideTab = (tab) => {
  el('tabMovesBtn').classList.toggle('active', tab === 'moves');
  el('tabCheaterBtn').classList.toggle('active', tab === 'cheater');
  el('tabSummaryBtn').classList.toggle('active', tab === 'summary');
  el('tabSetupBtn')?.classList.toggle('active', tab === 'setup');
  el('paneMoves').classList.toggle('hidden', tab !== 'moves');
  el('paneCheater').classList.toggle('hidden', tab !== 'cheater');
  el('paneSummary').classList.toggle('hidden', tab !== 'summary');
  el('paneSetup')?.classList.toggle('hidden', tab !== 'setup');
  if (tab === 'setup') {
    if (!state.setupMode) {
      state.setupMode = true;
      state.setupGrid = setupGridFromFen(currentBoardAndMove().fen);
      buildSetupPalette();
      renderBoard(false);
    }
  } else if (state.setupMode) {
    state.setupMode = false;
    renderBoard(false);
  }
};
el('tabMovesBtn').onclick = () => setActiveSideTab('moves');
el('tabCheaterBtn').onclick = () => setActiveSideTab('cheater');
el('tabSummaryBtn').onclick = () => setActiveSideTab('summary');
el('tabSetupBtn')?.addEventListener('click', () => setActiveSideTab('setup'));

// One-time First-Launch Rating System Prompt (Chess.com vs Lichess), chained into Rating-Adjusted prompt
function maybeShowRatingSystemPrompt() {
  try {
    if (localStorage.getItem(RATING_SYSTEM_PROMPT_KEY) === '1') {
      maybeShowRatingAdjustedPrompt();
      return;
    }
  } catch {
    maybeShowRatingAdjustedPrompt();
    return;
  }
  const modal = el('modalRatingSystemPrompt');
  if (!modal) {
    maybeShowRatingAdjustedPrompt();
    return;
  }
  const finish = (sys) => {
    settings.ratingSystem = sys === 'lichess' ? 'lichess' : 'chesscom';
    saveSettings(settings);
    try { localStorage.setItem(RATING_SYSTEM_PROMPT_KEY, '1'); } catch { /* ignore */ }
    modal.classList.add('hidden');
    renderAll(false);
    setTimeout(maybeShowRatingAdjustedPrompt, 120);
  };
  el('btnRatingSysChesscom').onclick = () => finish('chesscom');
  el('btnRatingSysPromptClose').onclick = () => finish('chesscom');
  el('btnRatingSysLichess').onclick = () => finish('lichess');
  modal.classList.remove('hidden');
}

// One-time First-Launch Rating-Adjusted Prompt
function maybeShowRatingAdjustedPrompt() {
  try {
    if (localStorage.getItem(RATING_PROMPT_KEY) === '1') return;
  } catch { return; }
  const modal = el('modalRatingPrompt');
  if (!modal) return;
  const finish = (enable) => {
    settings.ratingAdjustedAnnotations = Boolean(enable);
    saveSettings(settings);
    try { localStorage.setItem(RATING_PROMPT_KEY, '1'); } catch { /* ignore */ }
    modal.classList.add('hidden');
  };
  el('btnRatingPromptKeepOff').onclick = () => finish(false);
  el('btnRatingPromptClose').onclick = () => finish(false);
  el('btnRatingPromptTurnOn').onclick = () => finish(true);
  modal.classList.remove('hidden');
}

// Clickable Eval Graph
el('evalGraph').onclick = (e) => {
  if (!state.moves.length) return;
  const rect = el('evalGraph').getBoundingClientRect();
  const frac = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
  gotoMove(Math.round(frac * state.moves.length), true);
};

// Navigation & Keyboard Shortcuts
el('btnFirst').onclick = () => {
  if (state.altMode) { state.altCur = 0; renderAll(); } else gotoMove(0, false);
};
el('btnPrev').onclick = () => {
  if (state.altMode) { state.altCur = Math.max(0, state.altCur - 1); renderAll(); } else gotoMove(state.cur - 1, true);
};
el('btnNext').onclick = () => {
  if (state.altMode) { state.altCur = Math.min(state.altSteps.length, state.altCur + 1); renderAll(); } else gotoMove(state.cur + 1, true);
};
el('btnLast').onclick = () => {
  if (state.altMode) { state.altCur = state.altSteps.length; renderAll(); } else gotoMove(state.moves.length, true);
};
el('btnFlip').onclick = () => {
  state.flipped = !state.flipped;
  renderAll(false);
};
el('btnAnalyze').onclick = analyzeGame;
el('btnUndoAlt').onclick = undoAltMove;
el('btnEvalAlt').onclick = analyzeAltPosition;
el('btnExitAlt').onclick = () => exitAltMode(true);

window.addEventListener('keydown', (e) => {
  if (['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement?.tagName)) return;
  if (e.key === 'ArrowLeft') el('btnPrev').click();
  else if (e.key === 'ArrowRight') el('btnNext').click();
  else if (e.key === 'Home') el('btnFirst').click();
  else if (e.key === 'End') el('btnLast').click();
  else if (e.key.toLowerCase() === 'f') el('btnFlip').click();
});

// Boot Web App
applyTheme(settings.theme);
populateLanguageSelect(el('langSelect'), () => {
  renderAll(false);
  if (!el('modalLibrary').classList.contains('hidden')) renderLibrary();
});
applyDomTranslations(getStoredLanguage());
resetToBlankBoard({ silent: true });
setTimeout(maybeShowRatingSystemPrompt, 300);

engine
  .init()
  .then(() => {
    engineStatusEl.textContent = trWeb('app.engine_ready');
    engineStatusEl.setAttribute('data-i18n', 'app.engine_ready');
  })
  .catch((err) => {
    engineStatusEl.textContent = trWeb('app.engine_error');
    engineStatusEl.setAttribute('data-i18n', 'app.engine_error');
    console.error(err);
  });
