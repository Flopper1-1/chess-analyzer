<div align="center">

  <img src="icon.png" width="130" alt="Holly's Chess Analyzer Windows desktop app logo" style="border-radius: 28px; box-shadow: 0 10px 30px rgba(0,0,0,0.3);" />

  # Holly's Chess Analyzer

  **Free, open-source offline chess game review & PGN analyzer for Windows & Linux powered by Stockfish 19 — featuring Brilliant (`!!`), Great (`!`), and Tricky (`!?`) move classifications, natural-language move explanations, accuracy & rating estimates, a saved games library, F11 fullscreen, and downloadable `.hcaext` Languages & Extensions.**

  ![Version](https://img.shields.io/badge/Version-v1.20.1-7a66f4?style=for-the-badge)
  ![Downloads](https://img.shields.io/github/downloads/Flopper1-1/chess-analyzer/total?style=for-the-badge&color=26c2a3)
  ![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20Linux%20%7C%20Web-0078D6?style=for-the-badge)
  ![Engine](https://img.shields.io/badge/Stockfish-19%20Universal-d32f2f?style=for-the-badge)
  ![UI](https://img.shields.io/badge/GUI-PySide6-41cd52?style=for-the-badge)
  ![License](https://img.shields.io/badge/License-GPLv3-blue?style=for-the-badge)

  **[Download Latest Windows .EXE](https://github.com/Flopper1-1/chess-analyzer/releases)** · **[Project Website](https://flopper1-1.github.io/chess-analyzer/)** · **[Report a Bug](https://github.com/Flopper1-1/chess-analyzer/issues)**

  [Key Highlights](#-key-highlights) · [Move Classifications](#️-move-classifications) · [Download & Install](#-download--getting-started) · [Keyboard Shortcuts](#️-keyboard-shortcuts) · [FAQ](#-frequently-asked-questions) · [Roadmap](#️-roadmap)

  ---

  ### 🎬 Free Offline Chess Game Review Showcase

  <img src="assets/showcase_preview.gif" alt="Holly's Chess Analyzer offline Stockfish 19 game review interface with evaluation bar, move badges, and analysis graph" width="100%" style="border-radius: 16px; border: 1px solid rgba(255,255,255,0.15); box-shadow: 0 15px 40px rgba(0,0,0,0.5);" />

</div>

---

## ⚡ Key Highlights

<table>
  <tr>
    <td width="50%">
      <h3>🎯 Rating-Aware Move Classification</h3>
      Features an upgraded <b>Rating-Aware Expected-Points Annotation Engine</b> (default) alongside the <b>Legacy Annotation System</b> in Settings—classifying <b>Brilliant (<code>!!</code>)</b> sacrifices &amp; underpromotions, <b>Great (<code>!</code>)</b> critical finds, <b>Tricky (<code>!?</code>)</b> practical threats, misses, and transposed ECO book lines.
    </td>
    <td width="50%">
      <h3>📚 Saved Games Library &amp; Trackers</h3>
      Save analysed games directly inside the local SQLite database for instant reopening without re-running Stockfish, featuring dedicated <b>Brilliant (<code>!!</code>)</b> and <b>Tricky (<code>!?</code>)</b> trackers, per-game icon badges, and sorting from <b>Yours → Opponent</b>.
    </td>
  </tr>
  <tr>
    <td width="50%">
      <h3>🖥️ 100% Offline Windows &amp; Linux Desktop App</h3>
      Runs as a standalone Windows executable (<code>Holly's Chess Analyzer.exe</code>) with Stockfish 19 bundled, or natively on <b>Linux</b> (Ubuntu/Debian/Fedora/Arch) with Python, PySide6, and system Stockfish—no cloud queues or subscriptions required.
    </td>
    <td width="50%">
      <h3>📈 Evaluation Bar, Graph &amp; Accuracy</h3>
      Smooth interactive evaluation graph with clickable markers paired with a linear <code>[-4.0, +4.0]</code> POV eval bar, expected-points move accuracy, Opening/Middlegame/Endgame phase splits, piece accuracy (<code>P/N/B/R/Q/K</code>), and estimated game rating.
    </td>
  </tr>
  <tr>
    <td width="50%">
      <h3>💡 Move Explanations &amp; Alternate Routes</h3>
      Every move displays board-aware explanations detailing checkmate threats, forks, pins, skewers, hanging pieces, and stronger alternatives—plus interactive board piece dragging to explore alternate lines live.
    </td>
    <td width="50%">
      <h3>🧩 16 Built-In Languages, Themes &amp; Extensions</h3>
      Includes all <b>16 core languages</b>, themes, piece sets, annotation packs, sounds, app icons, F11 fullscreen, and Eval Delta (Δ) built in—plus <code>.hcaext</code> extension support for extra community add-ons via the <a href="https://flopper1-1.github.io/chess-analyzer/extensions.html">Extensions page</a>.
    </td>
  </tr>
</table>

---

## 🏷️ Move Classifications

| Badge | Annotation | Win% Loss / Criteria | Description |
|:---:|:---|:---:|:---|
| <img src="assets/icons/brilliant.png" alt="Brilliant move badge (!!)" width="30"/> | **Brilliant (`!!`)** | Sound sacrifice | Sound piece sacrifice or tactical underpromotion leading to a strong or decisive position |
| <img src="assets/icons/great_find.png" alt="Great move badge (!)" width="30"/> | **Great (`!`)** | Best move | Only winning move, critical conversion, or major defensive save |
| <img src="assets/icons/tricky.png" alt="Tricky move badge (!?)" width="30"/> | **Tricky (`!?`)** | Good / Inaccuracy threat | Practical checkmate threat, sacrifice, fork, or trap that puts the opponent in a tough spot |
| <img src="assets/icons/book.png" alt="Book move badge (/)" width="30"/> | **Book (`/`)** | Known Theory | Move cataloged in Lichess Opening Database (ECO A–E, including transpositions) |
| <img src="assets/icons/best.png" alt="Best move badge" width="30"/> | **Best (`★`)** | Top engine line | Top move selected by Stockfish 19 MultiPV |
| <img src="assets/icons/excellent.png" alt="Excellent move badge" width="30"/> | **Excellent (`👍`)** | Loss ≤ 2% | Strong strategic choice keeping nearly full win chance |
| <img src="assets/icons/good.png" alt="Good move badge" width="30"/> | **Good (`✓`)** | Loss 2–5% | Solid move without compromising position |
| <img src="assets/icons/inaccuracy.png" alt="Inaccuracy move badge (?!)" width="30"/> | **Inaccuracy (`?!`)** | Loss 5–10% | Suboptimal play that reduces edge |
| <img src="assets/icons/mistake.png" alt="Mistake move badge (?)" width="30"/> | **Mistake (`?`)** | Loss 10–20% | Concession causing positional damage |
| <img src="assets/icons/incorrect.png" alt="Miss move badge" width="30"/> | **Miss (`✗`)** | Missed tactic/win | Missed winning tactic or game-winning conversion after an opponent mistake |
| <img src="assets/icons/blunder.png" alt="Blunder move badge (??)" width="30"/> | **Blunder (`??`)** | Loss > 20% | Critical blunder swinging game evaluation |
| <img src="assets/icons/forced.png" alt="Forced move badge" width="30"/> | **Forced (`→`)** | 1 legal move | The only available legal move (excluded from accuracy) |

---

## 🚀 Download & Getting Started

### Download Standalone Windows App (Recommended)
1. Go to **[GitHub Releases](https://github.com/Flopper1-1/chess-analyzer/releases)** and download the latest `Holly's Chess Analyzer.exe`.
2. Double-click to launch—Stockfish 19, ECO opening data, themes, and all 16 languages are already bundled inside.
3. Open any `.pgn` file or paste PGN/FEN text (`Ctrl+O`) to run a full game review offline.

### Running on Linux (Ubuntu / Debian)
```bash
sudo apt update && sudo apt install -y stockfish python3-pip
git clone https://github.com/Flopper1-1/chess-analyzer.git
cd chess-analyzer
pip install -r requirements.txt
python3 main.py
```

### Running from Source (Windows)
```powershell
git clone https://github.com/Flopper1-1/chess-analyzer.git
cd chess-analyzer
pip install -r requirements.txt
python -m pytest tests -q
python main.py
```

### Building the Single-File Windows Executable
```powershell
.\build.ps1
```

---

## ⌨️ Keyboard Shortcuts

| Shortcut | Action |
|:---|:---|
| <kbd>←</kbd> / <kbd>→</kbd> or <kbd>↑</kbd> / <kbd>↓</kbd> | Navigate previous / next move |
| <kbd>Home</kbd> / <kbd>End</kbd> | Jump to start position / final move |
| <kbd>Page Up</kbd> / <kbd>Page Down</kbd> | Fast-forward / rewind 10 plies |
| <kbd>F</kbd> | Flip board orientation |
| <kbd>B</kbd> | Calculate & show 3 engine lines for current move |
| <kbd>F2</kbd> | Rename current game (in main window or library) |
| <kbd>Ctrl</kbd> + <kbd>O</kbd> | Open PGN file |
| <kbd>Ctrl</kbd> + <kbd>S</kbd> | Save analysed game to Library |
| <kbd>F11</kbd> | Toggle fullscreen mode (`Esc` exits on desktop) |
| <kbd>Ctrl</kbd> + <kbd>L</kbd> | Open Saved Games Library |

---

## ❓ Frequently Asked Questions

- **Is Holly's Chess Analyzer completely free and offline?**
  Yes. It is GPLv3 open-source desktop software with Stockfish 19 bundled locally inside the Windows `.EXE`, so game reviews work offline with no account or move cap.
- **How does Tricky (`!?`) differ from Brilliant (`!!`) and Inaccuracy (`?!`)?**
  `Brilliant (!!)` rewards sound sacrifices and tactical underpromotions; `Tricky (!?)` highlights Good moves or Inaccuracies that create practical problems—checkmate threats, sacrifices, forks, or traps—that the top engine move did not directly create, while excluding simple retreats and routine recaptures.
- **Can I sort my saved games by Brilliant or Tricky moves?**
  Yes. Open the **Saved Games Library** (`Ctrl+L`) to view both **Brilliant Moves (`!!`)** and **Tricky Moves (`!?`)** trackers, see per-game badges, and sort from **Yours → Opponent**, **Most Tricky**, or **Opponent Tricky**.
- **Does it export annotated PGNs?**
  Yes. You can export annotated PGN files containing standard NAG annotations (`!!`, `!`, `!?`, `?!`, `?`, `??`), `[%eval]` tags, ECO opening headers, and stronger alternative notes.

---

## 🐛 Report a Bug or Crash

If you encounter an unexpected crash, error, or bug, please let us know:
- 📋 **[Compatibility Form](https://forms.gle/NyNHs2tAn8jYpRP76)** — Quick Google Form (no GitHub account required).
- 🐙 **[Bugs & Issues](https://github.com/Flopper1-1/chess-analyzer/issues)** — Open a detailed issue ticket on GitHub.

---

## 🗺️ Roadmap

- [x] **Manual alternate routes with live annotation** — Explore branching what-if lines on the board with real-time Stockfish evaluation and instant move classification badges.
- [x] **Tricky (`!?`) move classification & Library tracker** — Detect practical tactical threats (`mate_threat`, `sacrifice`, `fork`, `trap`) with themed badges, move explanations, Library tracker cards, and Yours → Opponent sorting.
- [ ] **Custom chess bots with live annotation** — Practice against configurable bot personalities and ELO tiers with live eval feedback and move analysis.
- [x] **Multi-language support** — Built-in interface localization across 16 languages selectable in Settings (English default).
- [x] **Move feedback** — Natural language explanations detailing why a move is a blunder, mistake, tricky move, or best move (e.g. tactics, pins, forks, and hanging pieces).
- [x] **Advanced brilliant tracking** — Detailed breakdowns of brilliant (`!!`) moves, categorizing specific archetypes (Queen, Rook, Bishop, Knight sacrifices, and Underpromotions).
- [x] **Fix brilliant tracking and best move route** — Improve multi-ply depth validation for brilliant move detection and ensure optimal continuity along the best move path.

---

## 📜 Credits & License

- **Stockfish 19**: [official-stockfish/Stockfish](https://github.com/official-stockfish/Stockfish) (GPLv3)
- **Opening Encyclopedia**: [lichess-org/chess-openings](https://github.com/lichess-org/chess-openings) (CC0)
- **Engine Bindings**: [niklasf/python-chess](https://github.com/niklasf/python-chess) (GPLv3)
- **GUI Framework**: [Qt / PySide6](https://www.qt.io/) (LGPLv3)
