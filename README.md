# My Lucky Day

**Patterns in chaos, tested honestly.**

My Lucky Day is a Python/Flask app that hunts for patterns in New York lottery results — hot and cold numbers, "due" numbers, how numbers move up and down from draw to draw, the shape of each draw — and then does the part most lottery tools skip: it **tests every idea on draws it has never seen and compares the result with pure chance**.

If nothing beats chance, the app says so.

Built by [Jimmy Ong](https://www.linkedin.com/in/jimmy-ong-6760ab3b7/) as a follow-up to [WIN4 AUDREY](https://github.com/jimmyronin/audrey-win4).

![Movement map](docs/screenshots/map.png)

---

## What it found

Walk-forward backtest on the **last 2,000 NY Take 5 draws** (Mar 2024 – Dec 2026), picking 5 numbers per draw.
Pure chance averages **0.641** matching numbers per draw. A method needs **z > 2.64** to count as a real edge
(the bar is raised because 12 methods are tested at once).

| Method | Idea | Avg hits | z |
|---|---|---|---|
| hot_500 | most-drawn numbers, last 500 draws | 0.668 | 1.71 |
| move_match_1 | same up/down movement happened before → apply what came next | 0.651 | 0.63 |
| trend_cont | each position keeps moving the same way | 0.651 | 0.63 |
| hot_100 | most-drawn numbers, last 100 draws | 0.651 | 0.66 |
| gap_match | same spacing pattern happened before | 0.647 | 0.38 |
| repeat_last | last draw's numbers come back | 0.643 | 0.16 |
| move_match_2 | looser movement match over 2 draws | 0.640 | −0.06 |
| trend_rev | each position reverses its last move | 0.636 | −0.29 |
| overdue | numbers that haven't appeared for longest | 0.634 | −0.41 |
| cold_100 | least-drawn numbers, last 100 draws | 0.630 | −0.67 |
| zone_pick | forecast the best low/mid/high zone | 0.615 | −1.65 |
| struct_match | same low/mid/high + odd/even shape happened before | 0.607 | −2.18 |
| *random* | *baseline* | *0.637* | *−0.25* |

**Pattern Life Cycle Engine (adaptive layer):**

| Question | Result |
|---|---|
| Does an adaptive weighted vote of all methods beat chance? | No — 0.627 (z = −0.89) |
| Does always following the currently best method beat chance? | No — 0.648 (z = 0.44) |
| When a method has been "hot", does it stay hot on the next draw? | No — 0.623 over 2,934 cases (z = −1.38) |

**Conclusion so far:** no pattern method, adaptive strategy or hot streak has predicted Take 5 numbers better than chance.
That is the expected result for a fair random draw — and the app is built so that if a method ever *does* clear the bar, it will be measured fairly and then re-tested on new draws before anyone believes it.

---

## How it stays honest

- **Walk-forward only.** Every prediction for draw *N* is made from draws *before N*. The code asserts this on every step.
- **Exact chance math.** The baseline uses the hypergeometric distribution, not a guess or a simulation.
- **Multiple-testing correction.** Testing many methods makes a lucky winner likely, so the bar for "edge" rises with the number of methods (Bonferroni).
- **Tested on fake random draws first.** Every feature was run on computer-generated random draws, where the right answer is known to be "no edge."
- **Locked predictions.** A saved prediction can never be edited; it is scored automatically once the real draw arrives.
- **"Evidence too weak" is a valid answer.** The app recommends numbers only when a method has beaten chance. Today it recommends none.
- **Data integrity.** Official NY Open Data only; gaps are reported, never filled in. Manually entered draws are labeled, and official data always replaces them.

---

## Features

| Page | What it shows |
|---|---|
| **Movement map** | Tetris-style grid of recent draws, colored by each position's up / down / same movement; movement table with zones, odd/even, gaps, sum; side-by-side view of past moments with the same movement and the draw that came next |
| **Scoreboard** | Every method vs. chance as a z-bar, hit distribution, bonus-ball test, adaptive strategies, hot-streak persistence test, life-cycle status of every method |
| **Prediction** | Verdict, method evidence 1–3 draws ahead, pattern votes with the methods behind each number, lock button, scored prediction history |
| **Add a draw** | Enter a result the official file hasn't posted yet, with the same validation as official data |

![Scoreboard](docs/screenshots/scoreboard.png)

## Games

| Game | Format | Data |
|---|---|---|
| NY Take 5 | 5 of 1–39, Midday + Evening | NY Open Data `dg63-4siq`, analyzed from 2001 (first full year of nightly draws) |
| Millionaire for Life | 5 of 1–58 + Millionaire Ball 1–5, nightly | NY Open Data `a4w9-a3tp`, from the first draw on Feb 22, 2026 (still a small sample) |

Adding a game is one entry in `engine/games.py`.

---

## Run it

Requires Python 3.10+ (built on 3.14).

```bash
git clone https://github.com/jimmyronin/My-Lucky-Day.git
cd My-Lucky-Day
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# download and load official data
python -m scripts.download_data --game take5
python -m scripts.load_data --game take5
python -m scripts.download_data --game millionaire
python -m scripts.load_data --game millionaire

# web app
python app.py        # then open http://localhost:5001
```

### Command-line tools

```bash
python -m scripts.check_gaps --game take5        # missing draws report
python -m scripts.movement_report --game take5   # text movement map
python -m engine.backtest --game take5           # every method vs chance
python -m engine.lifecycle --game take5          # adaptive engine + hot-streak test
python -m engine.predict --game take5            # predict next draw and lock it
python -m engine.predict --game take5 --history  # score saved predictions
python -m scripts.manual_draws --game take5 --date 2026-12-15 --session midday --numbers 3 8 15 22 39
```

---

## Project structure

```
engine/
  games.py        game rules and data sources
  methods.py      all prediction methods (classic, movement, structure)
  movement.py     movement map + analog search
  structure.py    draw shapes: zones, odd/even, gaps
  backtest.py     walk-forward backtester and chance math
  lifecycle.py    Pattern Life Cycle Engine
  predict.py      predictions, verdicts, locking, scoring
scripts/
  download_data.py  load_data.py  check_gaps.py  manual_draws.py  movement_report.py
templates/  static/  app.py      Flask web interface
```

## Tech stack

Python · Flask · SQLite · Jinja · HTML/CSS · NY State Open Data

---

## Responsible play

Lottery draws are designed to be random. Nothing in this project can predict winning numbers, and nothing here is advice to buy tickets.
If gambling stops being fun, help is free and confidential: **NY HOPEline — call or text 1-877-846-7369**.