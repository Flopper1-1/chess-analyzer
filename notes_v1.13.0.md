## Holly's Chess Analyzer v1.13.0 (Main Release)

### What's New
- **🎄 Christmas Chess Wrapped (`wrapped.py` & `wrapped_ui.py`)**:
  - Unlocks automatically during the Christmas season (December) with a festive 6-slide animated showcase:
    1. **Year in Review**: Animated accuracy ring, total games, total moves, clean (0-blunder) games, and W/D/L record.
    2. **Every Move Quality Counted**: Animated count-ups and color bars for exact counts of **Blunders (`??`)**, **Mistakes (`?`)**, **Inaccuracies (`?!`)**, **Misses (`×`)**, **Good (`+`)**, **Excellent (`++`)**, **Best (`+++`)**, **Greats (`!`)**, and **Brilliants (`!!`)** (plus Book moves).
    3. **Your Worst Blunder**: Dramatic reveal featuring a live miniature chessboard showing the position before the blunder, crimson vs emerald move arrows (`blunder` vs `missed best`), and exact eval / expected-points swing.
    4. **Peak Brilliance & Best Performance**: Confetti celebration, sacrifice category breakdown (Queen, Rook, Bishop, Knight, Underpromotion), peak accuracy game, and peak estimated rating.
    5. **Openings, Colors & Habits**: Top 3 openings with accuracy bars, White vs Black accuracy comparison, busiest month/weekday, time-of-day playstyle, and personalized Fun Facts.
    6. **Your Chess Persona & Export**: Unlockable Chess Persona badge, shareable summary text (`Copy Summary`), and PNG card export (`Save Card PNG…`).
  - **Hidden Library & Annual Rollover**:
    - Silently records analyzed games into a separate hidden database (`%APPDATA%\ChessAnalyzer\wrapped.db`).
    - Resets automatically every new year on January 1 while archiving completed years into **Past Wraps**, viewable anytime from the Year selector or Library bar.
    - Manage everything from the **Library** tab via **Manage Wrapped…**: enable/disable collection, inspect or remove individual hidden games, sync current-year games from your saved Library, clear current-year hidden data, or browse/delete Past Wraps.

- **🎨 Visual Fixes**:
  - **Transparent Fluent App Icon**: Removed the solid black corners from `assets/fluent.png`, `assets/icon.png`, `icon.png`, and rebuilt `icon.ico` with smooth anti-aliased transparent corners.
  - **Centered Brilliant Tracker**: Centered each Inkwell sacrifice piece icon, category label, and counter inside the Brilliant Tracker cards in the Library dialog.
