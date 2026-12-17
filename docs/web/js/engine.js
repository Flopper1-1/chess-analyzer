// Same-origin Stockfish 19 Lite Single-Threaded WASM Web Worker wrapper (no SAB required)

export class StockfishWasmEngine {
  constructor(workerUrl = './web/engine/stockfish-19-lite-single.js') {
    this.workerUrl = workerUrl;
    this.worker = null;
    this.readyPromise = null;
    this._activeReject = null;
    this._token = 0;
  }

  async init() {
    if (this.readyPromise) return this.readyPromise;
    this.readyPromise = new Promise((resolve, reject) => {
      try {
        const w = new Worker(this.workerUrl);
        this.worker = w;
        let seenUci = false;
        const onInitMsg = (ev) => {
          const line = String(ev.data || '').trim();
          if (line === 'uciok' && !seenUci) {
            seenUci = true;
            w.postMessage('setoption name MultiPV value 2');
            w.postMessage('isready');
          } else if (line === 'readyok') {
            w.removeEventListener('message', onInitMsg);
            resolve(this);
          }
        };
        w.addEventListener('message', onInitMsg);
        w.addEventListener('error', (err) => {
          reject(new Error(err?.message || 'Failed to load Stockfish WASM worker'));
        });
        w.postMessage('uci');
      } catch (e) {
        reject(e);
      }
    });
    return this.readyPromise;
  }

  stop() {
    this._token += 1;
    if (this.worker) {
      this.worker.postMessage('stop');
    }
    if (this._activeReject) {
      const rej = this._activeReject;
      this._activeReject = null;
      rej(new Error('ABORTED'));
    }
  }

  async analyzePosition(fen, { depth = 12, multiPv = 2, onProgress = null } = {}) {
    await this.init();
    const myToken = ++this._token;
    const w = this.worker;

    return new Promise((resolve, reject) => {
      const pvMap = new Map();
      let maxDepth = 0;

      const cleanup = () => {
        w.removeEventListener('message', onMsg);
        if (this._activeReject === abortFn) this._activeReject = null;
      };
      const abortFn = (err) => {
        cleanup();
        reject(err);
      };
      this._activeReject = abortFn;

      const onMsg = (ev) => {
        if (myToken !== this._token) {
          cleanup();
          reject(new Error('ABORTED'));
          return;
        }
        const line = String(ev.data || '').trim();
        if (!line) return;

        if (line.startsWith('info ')) {
          if (!line.includes(' score ') || !line.includes(' pv ')) return;
          if (line.includes('upperbound') || line.includes('lowerbound')) return;

          const dMatch = line.match(/\bdepth\s+(\d+)/);
          const mpMatch = line.match(/\bmultipv\s+(\d+)/);
          const cpMatch = line.match(/\bscore\s+cp\s+(-?\d+)/);
          const mateMatch = line.match(/\bscore\s+mate\s+(-?\d+)/);
          const pvMatch = line.match(/\bpv\s+(.+)$/);

          const d = dMatch ? Number(dMatch[1]) : 0;
          const mpv = mpMatch ? Number(mpMatch[1]) : 1;
          if (!pvMatch) return;

          let cp = null;
          let mate = null;
          if (mateMatch) {
            mate = Number(mateMatch[1]);
            cp = mate > 0 ? 10000 - Math.min(900, Math.abs(mate) * 10) : -10000 + Math.min(900, Math.abs(mate) * 10);
          } else if (cpMatch) {
            cp = Number(cpMatch[1]);
          } else {
            return;
          }

          const pvUci = pvMatch[1].trim().split(/\s+/);
          pvMap.set(mpv, { multipv: mpv, depth: d, cp, mate, pvUci });
          if (d > maxDepth) {
            maxDepth = d;
            if (onProgress) onProgress(d);
          }
        } else if (line.startsWith('bestmove ')) {
          cleanup();
          const bestMove = line.split(/\s+/)[1] || '';
          const lines = Array.from(pvMap.values()).sort((a, b) => a.multipv - b.multipv);
          resolve({ bestMove, lines });
        }
      };

      w.addEventListener('message', onMsg);
      w.postMessage(`setoption name MultiPV value ${Math.max(1, multiPv)}`);
      w.postMessage(`position fen ${fen}`);
      w.postMessage(`go depth ${Math.max(4, Math.min(20, depth))}`);
    });
  }

  terminate() {
    this.stop();
    if (this.worker) {
      this.worker.terminate();
      this.worker = null;
      this.readyPromise = null;
    }
  }
}
