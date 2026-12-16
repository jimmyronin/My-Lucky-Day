"""My Lucky Day -- web interface (Phase 6).

A read-and-explore view of everything the engine does: draw history,
the movement map and Tetris-style grid, the scoreboard against chance,
and honest predictions with their saved history.

Run from the project folder:
    python app.py
then open http://localhost:5001
"""
import sqlite3
from datetime import date

from flask import Flask, abort, redirect, render_template, request, url_for

from engine import predict as P
from engine.backtest import (chance_mean_and_sd, chance_of_hits, edge_bar,
                             load_draws, walk_forward)
from engine.games import GAMES
from engine.lifecycle import HOT_Z, z_score
from engine.lifecycle import run as run_lifecycle
from engine.methods import BONUS_METHODS, METHODS
from engine.movement import MovementStore
from engine.structure import ShapeStore
from scripts.load_data import load as rebuild_database
from scripts.manual_draws import add_manual, delete_manual, list_manual

app = Flask(__name__)
_cache = {}
K, SEED = 5, 42


# ---------- helpers ----------

def game_or_404(key):
    if key not in GAMES:
        abort(404)
    return GAMES[key]


def cached(name, game, draws, compute):
    """Heavy results are kept in memory until a new draw is loaded."""
    key = (name, game.key, len(draws), draws[-1].draw_date, draws[-1].session)
    if key not in _cache:
        _cache[key] = compute()
    return _cache[key]


def grid_row(draw, sig, delta):
    """One Tetris-grid row: drawn number -> (direction, step)."""
    cells = {}
    for pos, n in enumerate(draw.numbers):
        cells[n] = (sig[pos] if sig else "N", delta[pos] if delta else None)
    return {"draw": draw, "cells": cells, "sig": sig, "delta": delta}


@app.context_processor
def inject_games():
    return {"games": GAMES}


# ---------- pages ----------

@app.route("/")
def home():
    summary = []
    for game in GAMES.values():
        try:
            draws = load_draws(game)
        except Exception:  # database not built yet
            summary.append({"game": game, "draws": None})
            continue
        summary.append({"game": game, "draws": len(draws), "first": draws[0], "last": draws[-1]})
    return render_template("home.html", summary=summary)


@app.route("/<key>/map")
def movement_map(key):
    game = game_or_404(key)
    draws = load_draws(game)
    last = max(5, min(request.args.get("last", 30, type=int), 200))
    store = MovementStore().update(draws)
    shapes = ShapeStore().update(draws, game.pool)
    n = len(draws)

    rows = []
    for i in range(n - last, n):
        row = grid_row(draws[i], store.sigs[i], store.deltas[i])
        low, mid, high, odd = shapes.shapes["zones_odd"][i]
        row.update(zones=f"{low}/{mid}/{high}", odd=odd, gaps=shapes.shapes["gaps"][i],
                   total=sum(draws[i].numbers))
        rows.append(row)
    rows.reverse()  # newest on top

    # Side-by-side: earlier moments with the same exact movement as the latest one.
    _, matches = store.analogs(n, 1, False)
    examples = []
    for j in reversed(matches[-4:]):
        examples.append([grid_row(draws[t], store.sigs[t], store.deltas[t]) for t in (j - 1, j, j + 1)])
    now = [grid_row(draws[t], store.sigs[t], store.deltas[t]) for t in (n - 2, n - 1)]

    return render_template("map.html", game=game, rows=rows, last=last,
                           latest_sig=store.sigs[-1], match_count=len(matches),
                           examples=examples, now=now)


def compute_scoreboard(game, draws):
    test = game.default_test
    mean, sd = chance_mean_and_sd(game, K)
    bar = edge_bar(len(METHODS) - 1)
    max_h = min(K, game.pick)
    methods = []
    for name, method in METHODS.items():
        def score(history, target, rng, method=method):
            return len(set(method(history, K, rng, game.pool)) & set(target.numbers))
        hits = walk_forward(draws, test, SEED, score)
        avg = sum(hits) / test
        methods.append({"name": name, "avg": avg, "z": z_score(avg, mean, sd, test),
                        "dist": [hits.count(h) / test for h in range(max_h + 1)]})

    bonus = []
    if game.bonus_pool:
        p = 1 / game.bonus_pool
        bsd = (p * (1 - p)) ** 0.5
        for name, method in BONUS_METHODS.items():
            def score_b(history, target, rng, method=method):
                return method(history, rng, game.bonus_pool) == target.bonus
            hits = walk_forward(draws, test, SEED, score_b)
            rate = sum(hits) / test
            bonus.append({"name": name, "rate": rate, "z": (rate - p) / (bsd / test ** 0.5)})

    warmup = game.min_history
    window = max(20, warmup // 5)
    lc = run_lifecycle(game, draws, K, test, warmup, window, SEED)
    adaptive = []
    for label, h in (("adaptive", lc["adaptive_hits"]), ("follow_leader", lc["leader_hits"])):
        a = sum(h) / len(h)
        adaptive.append({"name": label, "avg": a, "z": z_score(a, mean, sd, len(h))})
    pooled = [x for n in lc["names"] for x in lc["hits_when_hot"][n]]
    persistence = None
    if pooled:
        a = sum(pooled) / len(pooled)
        persistence = {"n": len(pooled), "avg": a, "z": z_score(a, mean, sd, len(pooled))}
    status = []
    for name in sorted(lc["names"], key=lambda n: -lc["weights"][n]):
        recent = lc["recent"][name]
        a = sum(recent) / len(recent)
        z = z_score(a, mean, sd, len(recent))
        status.append({"name": name, "avg": a, "z": z,
                       "status": "hot" if z > HOT_Z else "fading" if z < -HOT_Z else "neutral",
                       "spells": lc["spells"][name], "longest": lc["longest"][name],
                       "weight": lc["weights"][name]})

    return {"test": test, "first": draws[-test], "mean": mean, "bar": bar,
            "bonus_bar": edge_bar(len(BONUS_METHODS) - 1),
            "chance_dist": [chance_of_hits(game, h, K) for h in range(max_h + 1)],
            "methods": methods, "bonus": bonus, "adaptive": adaptive,
            "adaptive_bar": edge_bar(2), "persistence": persistence,
            "status": status, "window": window, "even": 1 / len(lc["names"])}


@app.route("/<key>/scoreboard")
def scoreboard(key):
    game = game_or_404(key)
    draws = load_draws(game)
    sb = cached("scoreboard", game, draws, lambda: compute_scoreboard(game, draws))
    return render_template("scoreboard.html", game=game, sb=sb)


@app.route("/<key>/predict")
def prediction(key):
    game = game_or_404(key)
    draws = load_draws(game)
    test = game.default_test
    r = cached("predict", game, draws, lambda: P.predict(game, K, test, SEED))
    rows, summary = P.load_history(game)
    latest = r["latest"]
    already = any(row["after"] == f"{latest.draw_date} {latest.session}" for row in rows)
    best_z = {x: max(r["evidence"][n][1] for n in r["supporters"][x]) for x in r["ranked"]}
    evidence_order = sorted(r["names"], key=lambda n: -r["evidence"][n][1])
    return render_template(
        "predict.html", game=game, r=r, test=test, history=rows[::-1], summary=summary,
        best_z=best_z, evidence_order=evidence_order,
        next_label=P.next_draw_label(game, latest.draw_date, latest.session),
        already=already, saved=request.args.get("saved"),
    )


@app.route("/<key>/predict/save", methods=["POST"])
def save_prediction(key):
    game = game_or_404(key)
    draws = load_draws(game)
    r = cached("predict", game, draws, lambda: P.predict(game, K, game.default_test, SEED))
    all_new, _ = P.save(game, K, r)
    return redirect(url_for("prediction", key=key, saved="new" if all_new else "locked"))


@app.route("/<key>/draws", methods=["GET", "POST"])
def draws_page(key):
    """Add a result the official file has not posted yet."""
    game = game_or_404(key)
    problems, form = [], request.form
    if request.method == "POST":
        try:
            day = date.fromisoformat(form.get("draw_date", ""))
            numbers = [int(form.get(f"n{i}", "")) for i in range(1, game.pick + 1)]
            bonus = int(form["bonus"]) if game.bonus_pool and form.get("bonus") else None
        except ValueError:
            problems = ["fill in a valid date and every number"]
        if not problems:
            problems = add_manual(game, day, form.get("session", ""), numbers, bonus)
        if not problems:
            rebuild_database(game)
            return redirect(url_for("draws_page", key=key, added=f"{day} {form.get('session')}"))

    conn = sqlite3.connect(game.db_file)
    recent = conn.execute(
        "SELECT draw_date, session, n1, n2, n3, n4, n5, bonus, source FROM draws ORDER BY seq DESC LIMIT 12"
    ).fetchall()
    conn.close()
    today = date.today()
    return render_template("draws.html", game=game, problems=problems, form=form,
                           manual=list_manual(game), recent=recent,
                           today=today.isoformat(), sessions=list(game.columns),
                           added=request.args.get("added"), deleted=request.args.get("deleted"))


@app.route("/<key>/draws/<int:draw_id>/delete", methods=["POST"])
def delete_draw(key, draw_id):
    game = game_or_404(key)
    if delete_manual(game, draw_id):
        rebuild_database(game)
    return redirect(url_for("draws_page", key=key, deleted=1))


if __name__ == "__main__":
    app.run(debug=True, port=5001)