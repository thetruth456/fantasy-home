"""Plain-language playoff paths from the exact remaining-game enumeration.

One week left is spelled out: who has to beat whom, and the current points-for
gap when that tie decides it. Two weeks left uses the same enumeration and a
shorter sentence. summary and detail are new fields; scenario and out_if stay.
"""
import re

_SHORT = [
    (re.compile(r"omarion", re.I), "Omarion"),
    (re.compile(r"independent", re.I), "Independent"),
    (re.compile(r"^chuba", re.I), "Chuba"),
    (re.compile(r"^hoosier", re.I), "Hoosier"),
    (re.compile(r"^jahsif", re.I), "Jahsif"),
    (re.compile(r"^cooked", re.I), "Cooked"),
    (re.compile(r"^buck", re.I), "Buck"),
    (re.compile(r"lil bro", re.I), "Lil bro"),
    (re.compile(r"^robbie", re.I), "Robbie"),
    (re.compile(r"ceedee", re.I), "CeeDees"),
    (re.compile(r"marshawn", re.I), "Marshawn"),
    (re.compile(r"^ka13", re.I), "KA13"),
]


def short_name(name):
    """A short label for a sentence. Known Best League names, otherwise the first words."""
    text = str(name or "").strip()
    for pat, label in _SHORT:
        if pat.search(text):
            return label
    words = text.split()
    if words and words[0].lower() == "the" and len(words) > 1:
        words = words[1:]
    label = " ".join(words[:3]) if words else text
    if len(label) > 22:
        label = label[:21].rstrip() + "\u2026"
    return label


def _join(parts):
    parts = [p for p in parts if p]
    if not parts:
        return ""
    if len(parts) == 1:
        return parts[0]
    if len(parts) == 2:
        return "%s and %s" % (parts[0], parts[1])
    return ", ".join(parts[:-1]) + ", and " + parts[-1]


def _gap(pf, me, other):
    """Rounded points me currently leads other by. Negative means me is behind."""
    return int(round(float(pf[me]) - float(pf[other])))


def _margins(me, rivals, pf, names):
    leads, trails = [], []
    for r in rivals:
        gap = _gap(pf, me, r)
        (leads if gap >= 0 else trails).append((names[r], gap if gap >= 0 else -gap, r))
    leads.sort(key=lambda row: (row[1], row[0]))
    trails.sort(key=lambda row: (row[1], row[0]))
    bits = []
    if leads:
        bits.append("leads " + _join(["%s by %d" % (n, g) for n, g, _r in leads]))
    if trails:
        bits.append("trails " + _join(["%s by %d" % (n, g) for n, g, _r in trails]))
    return ", and ".join(bits)


def _classify(units, add, pf, rids, me, cutoff):
    """'in', 'out', or ('pf', spots, others) once every remaining game has a winner."""
    wins = {r: units[r] + add.get(r, 0) for r in rids}
    mine = wins[me]
    ahead = sum(1 for r in rids if wins[r] > mine)
    group = [r for r in rids if wins[r] == mine]
    spots = cutoff - ahead
    if spots <= 0:
        return "out", 0, []
    if spots >= len(group):
        return "in", spots, []
    others = [r for r in group if r != me]
    others.sort(key=lambda r: (-pf[r], r))
    return "pf", spots, others


def _worlds_for(units, pf, rids, games, me, own_wins, cutoff):
    """Other-game results given which of me's games me wins (the rest are losses)."""
    own = [i for i, (a, b) in enumerate(games) if me in (a, b)]
    other = [i for i in range(len(games)) if i not in own]
    fixed = {}
    for i in own:
        a, b = games[i]
        fixed[i] = me if i in own_wins else (b if a == me else a)
    out = []
    for mask in range(1 << len(other)):
        add = {r: 0 for r in rids}
        winners = {}
        for i, who in fixed.items():
            add[who] += 2
            winners[i] = who
        for bit, i in enumerate(other):
            a, b = games[i]
            who = a if (mask >> bit) & 1 else b
            add[who] += 2
            winners[i] = who
        kind, spots, others = _classify(units, add, pf, rids, me, cutoff)
        out.append(dict(winners=winners, kind=kind, spots=spots, others=list(others), other=other))
    return out


def _beats(i, who, games, names):
    a, b = games[i]
    loser = b if who == a else a
    return "%s beats %s" % (names[who], names[loser])


def _over(i, who, games, names):
    a, b = games[i]
    loser = b if who == a else a
    return "%s over %s" % (names[who], names[loser])


def _poison(worlds):
    """Results that knock me out no matter what else happens. (game index, winner)."""
    if not worlds:
        return []
    found = []
    for i in worlds[0]["other"]:
        for who in {w["winners"][i] for w in worlds}:
            subset = [w for w in worlds if w["winners"][i] == who]
            if subset and all(w["kind"] == "out" for w in subset):
                found.append((i, who))
    return found


def _conjunction(bad, worlds):
    """Shared results that describe exactly the bad worlds, or None."""
    if not bad:
        return None
    common = dict(bad[0]["winners"])
    for w in bad[1:]:
        common = {i: who for i, who in common.items() if w["winners"].get(i) == who}
    if not common:
        return None
    match = [w for w in worlds if all(w["winners"].get(i) == who for i, who in common.items())]
    if {id(w) for w in match} != {id(w) for w in bad}:
        return None
    return common


def _pf_clause(worlds, me, pf, names):
    """Points-for sentence for a set of worlds, or '' when none of them are ties."""
    tied = [w for w in worlds if w["kind"] == "pf"]
    if not tied:
        return ""
    shapes = {(w["spots"], tuple(w["others"])) for w in tied}
    if len(shapes) == 1:
        spots, others = next(iter(shapes))
        others = list(others)
        # Out if at least `spots` of these rivals finish ahead (rank = 1 + rivals ahead).
        if len(others) == 1:
            who = "%s finishes ahead" % names[others[0]]
        elif spots >= len(others):
            who = "all of %s finish ahead" % _join([names[r] for r in others])
        elif spots == 1:
            who = "any of %s finishes ahead" % _join([names[r] for r in others]) if len(others) > 1 else "%s finishes ahead" % names[others[0]]
        else:
            who = "at least %d of %s finish ahead" % (spots, _join([names[r] for r in others]))
        margin = _margins(me, others, pf, names)
        return who + (" (" + margin + ")" if margin else "")
    seen = []
    for w in tied:
        for r in w["others"]:
            if r not in seen:
                seen.append(r)
    margin = _margins(me, seen, pf, names)
    return "finish ahead of whoever else ties them on wins" + (" (" + margin + ")" if margin else "")


def _easiest(pf_worlds):
    """The points-for miss that takes the fewest rivals finishing ahead."""
    return min(pf_worlds, key=lambda w: (w["spots"], len(w["others"]), sorted(w["winners"].items())))


def _other_results(winners, games, names, me):
    bits = []
    for i, who in sorted(winners.items()):
        if me in games[i]:
            continue
        bits.append(_beats(i, who, games, names))
    return _join(bits)


def _explain_playoff(worlds, games, names, me, pf, own_label, loss):
    if not worlds:
        return ""
    strict = [w for w in worlds if w["kind"] == "out"]
    if not strict and all(w["kind"] == "in" for w in worlds):
        return "In with %s." % own_label
    if strict and len(strict) == len(worlds):
        return "Out even with %s." % own_label
    common = _conjunction(strict, worlds) if strict else None
    if common and all(w["kind"] == "out" for w in strict):
        # The miss is exactly these other results. Worlds outside it may still be points-for ties.
        other = {i: who for i, who in common.items() if me not in games[i]}
        listed = _join([_beats(i, who, games, names) for i, who in sorted(other.items())])
        winners = [names[who] for i, who in sorted(other.items())]
        rest = [w for w in worlds if w not in strict]
        pf_note = _pf_clause(rest, me, pf, names)
        if loss and own_label == "a loss" and len(winners) > 1:
            extra = ", and to %s" % pf_note if pf_note else ""
            # "Jahsif (vs Lil bro)" names the game, which is what people ask for.
            tagged = []
            for i, who in sorted(other.items()):
                a, b = games[i]
                opp = names[b if who == a else a]
                tagged.append("%s (vs %s)" % (names[who], opp))
            return "If they lose: needs at least one of %s to lose%s." % (_join(tagged), extra)
        if listed and not loss:
            pf_bad = _pf_clause(strict, me, pf, names)
            if pf_bad and not strict:
                pass
            return "In with %s unless %s%s." % (own_label, listed, (", and " + pf_bad) if pf_bad else "")
        if listed:
            return "Out with %s if %s%s." % (own_label, listed, (", and " + pf_note) if pf_note else "")
    # No result is a certain miss. Name the shortest points-for miss: the one that
    # takes the fewest rivals finishing ahead, and list every game in that result.
    if not strict:
        pf_worlds = [w for w in worlds if w["kind"] == "pf"]
        if pf_worlds:
            easy = _easiest(pf_worlds)
            listed = _other_results(easy["winners"], games, names, me)
            pf_note = _pf_clause([easy], me, pf, names)
            more = " Other misses need more teams to jump them on points." if len({(w["spots"], tuple(w["others"])) for w in pf_worlds}) > 1 else ""
            if loss:
                return "If they lose: the shortest miss is if %s, and %s.%s" % (listed, pf_note, more)
            if listed and pf_note:
                return "In with %s. The shortest miss is if %s, and %s.%s" % (own_label, listed, pf_note, more)
            if pf_note:
                return "In with %s unless %s.%s" % (own_label, pf_note, more)
    poisons = _poison(worlds)
    if poisons and strict:
        safe = [w for w in worlds if not any(w["winners"].get(i) == who for i, who in poisons)]
        covered = [w for w in worlds if any(w["winners"].get(i) == who for i, who in poisons)]
        if {id(w) for w in covered} == {id(w) for w in strict}:
            escape = _join([_over(i, b if who == a else a, games, names) for i, who in poisons for a, b in [games[i]]])
            # _over expects the winner. The escape is the other side.
            escape = _join([_over(i, (games[i][1] if who == games[i][0] else games[i][0]), games, names) for i, who in poisons])
            pf_note = _pf_clause(safe, me, pf, names)
            if loss:
                return "If they lose: needs %s%s." % (escape, (", and to " + pf_note) if pf_note else "")
            return "In with %s if %s%s." % (own_label, escape, (", unless " + pf_note) if pf_note else "")
    n_out = sum(1 for w in worlds if w["kind"] == "out")
    n_pf = sum(1 for w in worlds if w["kind"] == "pf")
    tail = _pf_clause([w for w in worlds if w["kind"] == "pf"], me, pf, names)
    return "With %s: outright out in %d of %d other results. The other %d depend on points for%s." % (
        own_label, n_out, len(worlds), n_pf, (": " + tail) if tail else "")


def _explain_bye(worlds, games, names, me, pf):
    if not worlds:
        return ""
    if all(w["kind"] == "in" for w in worlds):
        return "Bye with a win."
    if all(w["kind"] == "out" for w in worlds):
        return ""
    strict_bye = [w for w in worlds if w["kind"] == "out"]
    if not strict_bye:
        pf_worlds = [w for w in worlds if w["kind"] == "pf"]
        note = _pf_clause(pf_worlds, me, pf, names)
        shared = {}
        if pf_worlds:
            shared = dict(pf_worlds[0]["winners"])
            for w in pf_worlds[1:]:
                shared = {i: who for i, who in shared.items() if w["winners"].get(i) == who}
            shared = {i: who for i, who in shared.items() if me not in games[i]}
        listed = _join([_beats(i, who, games, names) for i, who in sorted(shared.items())]) if shared else ""
        if listed and note:
            return "Bye with a win unless %s, and %s." % (listed, note)
        if note:
            return "Bye with a win unless " + note + "."
        return "Bye with a win."
    poisons = _poison(worlds)
    strict = [w for w in worlds if w["kind"] == "out"]
    if poisons and {id(w) for w in worlds if any(w["winners"].get(i) == who for i, who in poisons)} == {id(w) for w in strict}:
        escape = []
        for i, who in poisons:
            a, b = games[i]
            other = b if who == a else a
            escape.append(_over(i, other, games, names))
        safe = [w for w in worlds if not any(w["winners"].get(i) == who for i, who in poisons)]
        pf_note = _pf_clause(safe, me, pf, names)
        line = "Bye: win, plus %s" % _join(escape)
        if pf_note:
            line += ", and " + pf_note
        return line + "."
    pf_worlds = [w for w in worlds if w["kind"] != "out"]
    common = _conjunction(pf_worlds, worlds) if pf_worlds else None
    if common:
        other = {i: who for i, who in common.items() if me not in games[i]}
        listed = _join([_over(i, who, games, names) for i, who in sorted(other.items())])
        pf_note = _pf_clause(pf_worlds, me, pf, names)
        if listed:
            line = "Bye: win, plus %s" % listed
            if pf_note:
                line += ", and " + pf_note
            return line + "."
    n = sum(1 for w in worlds if w["kind"] != "out")
    return "Bye with a win in %d of %d other results, some of them on points for." % (n, len(worlds))


def _pace(gap):
    """How unusual a one-week swing of this many points is. Not a clinch."""
    g = abs(int(gap))
    if g >= 100:
        return "an extreme week"
    if g >= 45:
        return "a big week"
    return "a normal week"


def _gap_rows(others, me, pf, names):
    rows = [{"rid": r, "name": names[r], "gap": _gap(pf, me, r)} for r in others]
    rows.sort(key=lambda row: (row["gap"], row["name"]))
    return rows


def _need(root, opp, names):
    return {"for": root, "over": opp, "for_name": names[root], "over_name": names[opp]}


def _games(winners, games, me, names, flip):
    """One row per other game. flip roots for the team that did not win in `winners`."""
    out = []
    for i, who in sorted(winners.items()):
        if me in games[i]:
            continue
        a, b = games[i]
        loser = b if who == a else a
        root, opp = (loser, who) if flip else (who, loser)
        out.append(_need(root, opp, names))
    return out


def _likelihood(gaps, spots, n):
    """One honest line. A points gap is never called a clinch."""
    if not gaps:
        return ""
    leads = [g for g in gaps if g["gap"] >= 0]
    trails = [g for g in gaps if g["gap"] < 0]
    if spots >= n and leads and len(leads) >= n:
        close = min(leads, key=lambda g: g["gap"])
        hard = max(leads, key=lambda g: g["gap"])
        if close["rid"] == hard["rid"]:
            return "%s would need about %d points. That takes %s. Not a clinch." % (
                close["name"], close["gap"], _pace(close["gap"]))
        return "%s would need about %d (%s). %s would need about %d (%s). All of them have to finish ahead. Not a clinch." % (
            close["name"], close["gap"], _pace(close["gap"]), hard["name"], hard["gap"], _pace(hard["gap"]))
    if trails and not leads:
        t = min(trails, key=lambda g: g["gap"])
        return "%s is ahead by %d. Catching up takes %s. Not a clinch." % (t["name"], -t["gap"], _pace(t["gap"]))
    pool = leads or gaps
    close = min(pool, key=lambda g: abs(g["gap"]))
    word = "back" if close["gap"] >= 0 else "ahead"
    pts = abs(close["gap"])
    return "The closest is %s, %d %s. That takes %s. Not a clinch." % (close["name"], pts, word, _pace(close["gap"]))


def _hint(mode, status):
    if mode == "any" and status == "In":
        return "Any one avoids the shortest miss"
    if mode == "any":
        return "Any one"
    if mode == "all":
        return "All of these"
    return ""


def _section(label, worlds, games, names, me, pf):
    """Structured block for one own-result. The prose in detail stays too."""
    if not worlds:
        return None
    strict = [w for w in worlds if w["kind"] == "out"]
    pf_worlds = [w for w in worlds if w["kind"] == "pf"]
    if not strict and not pf_worlds:
        return dict(label=label, status="Clinched", mode="", hint="", needs=[], gaps=[], note="")
    if len(strict) == len(worlds):
        return dict(label=label, status="Out", mode="", hint="", needs=[], gaps=[], note="")
    common = _conjunction(strict, worlds) if strict else None
    if common and all(w["kind"] == "out" for w in strict):
        other = {i: who for i, who in common.items() if me not in games[i]}
        if other:
            seen = []
            for w in worlds:
                if w["kind"] == "pf":
                    for r in w["others"]:
                        if r not in seen:
                            seen.append(r)
            gaps = _gap_rows(seen, me, pf, names)
            return dict(label=label, status="Needs help", mode="any", hint=_hint("any", "Needs help"),
                        needs=_games(other, games, me, names, True), gaps=gaps,
                        note=_likelihood(gaps, 1, max(1, len(gaps))))
    if not strict and pf_worlds:
        easy = _easiest(pf_worlds)
        gaps = _gap_rows(easy["others"], me, pf, names)
        return dict(label=label, status="In", mode="any", hint=_hint("any", "In"),
                    needs=_games(easy["winners"], games, me, names, True), gaps=gaps,
                    note=_likelihood(gaps, easy["spots"], len(easy["others"])))
    poisons = _poison(worlds)
    if poisons and strict and {id(w) for w in worlds if any(w["winners"].get(i) == who for i, who in poisons)} == {id(w) for w in strict}:
        winners = {i: who for i, who in poisons}
        safe = [w for w in worlds if w["kind"] == "pf"]
        seen = []
        for w in safe:
            for r in w["others"]:
                if r not in seen:
                    seen.append(r)
        gaps = _gap_rows(seen, me, pf, names)
        return dict(label=label, status="Needs help", mode="all", hint=_hint("all", "Needs help"),
                    needs=_games(winners, games, me, names, True), gaps=gaps,
                    note=_likelihood(gaps, 1, max(1, len(gaps))))
    seen = []
    for w in pf_worlds:
        for r in w["others"]:
            if r not in seen:
                seen.append(r)
    gaps = _gap_rows(seen, me, pf, names)
    n_out = len(strict)
    note = "Outright out in %d of %d other results." % (n_out, len(worlds))
    if gaps:
        note += " " + _likelihood(gaps, 1, max(1, len(gaps)))
    return dict(label=label, status="Needs help", mode="", hint="", needs=[], gaps=gaps, note=note)


def _summary(lines):
    if not lines:
        return ""
    first = lines[0]
    if first.startswith("In with a win.") and any(ln.startswith("In with a loss.") for ln in lines):
        return "In either way"
    if first.startswith("In with a win."):
        return "In with a win"
    if first.startswith("In with a win"):
        return "In with a win"
    if first.startswith("Out even"):
        return "Out even with a win"
    if first.startswith("If they lose"):
        return "Needs help in a loss"
    head = first.split(".")[0]
    return head[:90]


def breakdown(rec, rids, matchups, nplay, nbye, names):
    """Per roster: {summary, detail}. Blank when there is nothing left to play or too many games.

    names maps roster id to the team name. rec[r] needs w, l, t, and pf.
    """
    rids = list(rids)
    label = {r: short_name(names.get(r) or r) for r in rids}
    games = [(a, b) for a, b in matchups]
    blank = {r: dict(summary="", detail=[], sections=[], root_for=[]) for r in rids}
    if not games or len(games) > 14:
        return blank
    units = {r: 2 * int(rec[r]["w"]) + int(rec[r].get("t") or 0) for r in rids}
    pf = {r: float(rec[r].get("pf") or 0) for r in rids}
    multi = any(sum(1 for a, b in games if r in (a, b)) > 1 for r in rids)
    out = {}
    for me in rids:
        own = [i for i, (a, b) in enumerate(games) if me in (a, b)]
        if not own:
            out[me] = dict(summary="", detail=[], sections=[], root_for=[])
            continue
        g = len(own)
        lines, sections = [], []
        if g == 1:
            ks = ((1, "With a win"), (0, "With a loss"))
        else:
            win_label = "Winning both" if g == 2 else "Winning all %d" % g
            loss_label = "Losing both" if g == 2 else "Losing all %d" % g
            ks = ((g, win_label), (0, loss_label))
        for k, sec_label in ks:
            own_wins = set(own[:k])
            worlds = _worlds_for(units, pf, rids, games, me, own_wins, nplay)
            if k == g:
                own_label = "a win" if g == 1 else ("winning both" if g == 2 else "winning all %d" % g)
            else:
                own_label = "a loss" if g == 1 else ("losing both" if g == 2 else "losing all %d" % g)
            lines.append(_explain_playoff(worlds, games, label, me, pf, own_label, loss=(k == 0)))
            sections.append(_section(sec_label, worlds, games, label, me, pf))
        if nbye and g == 1 and not multi:
            win_bye = _worlds_for(units, pf, rids, games, me, set(own), nbye)
            loss_bye = _worlds_for(units, pf, rids, games, me, set(), nbye)
            if all(w["kind"] == "in" for w in win_bye) and all(w["kind"] == "in" for w in loss_bye):
                lines.append("Bye either way.")
                sections.append(dict(label="Bye", status="Clinched", mode="", hint="", needs=[], gaps=[], note=""))
            else:
                bye = _explain_bye(win_bye, games, label, me, pf)
                if bye:
                    lines.append(bye)
                sections.append(_section("Bye", win_bye, games, label, me, pf))
        detail = [ln for ln in lines if ln]
        out[me] = dict(summary=_summary(detail), detail=detail, sections=[s for s in sections if s], root_for=[])
    return out


def pick_root(me, games_pct, names, limit=4):
    """Up to `limit` other games, the side that raises `me`'s playoff rate, biggest swing first.

    games_pct is a list of {a, b, po} with po mapping a roster id to a playoff percent.
    """
    rows = []
    for g in games_pct or []:
        a, b = g["a"], g["b"]
        if me in (a, b):
            continue
        po = g["po"]
        pa, pb = po[a][me], po[b][me]
        if abs(pa - pb) < 1:
            continue
        fav, dog = (a, b) if pa >= pb else (b, a)
        rows.append({
            "for": fav, "over": dog,
            "for_name": names[fav], "over_name": names[dog],
            "po": po[fav][me], "other": po[dog][me],
        })
    rows.sort(key=lambda row: (-(row["po"] - row["other"]), row["for_name"]))
    return rows[:limit]
