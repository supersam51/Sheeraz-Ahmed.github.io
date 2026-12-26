#!/usr/bin/env python3
"""Checks feed.json before it is published to the EE Test MCQs app.

  python3 check_feed.py                         check the whole feed
  python3 check_feed.py --find "question" "answer"   is this point already in the app?

bank_index.json holds only hashed words of the questions built into the app,
so repeats can be found without publishing the questions themselves.
"""
import datetime, hashlib, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
TOPICS = ("dc ac es mg mt tr dm im sm sp pg re ec tl cb ds ps pr ea ut "
          "sd am pe dg mp pc cs sg cm rf mi ma en gk is").split()
STOP = set("a an the of is are was be to in on for by with and or it its that this which what when from at as has have will can "
           "called used mainly most main usually normally about one two into than then because".split())


def words(text):
    out = set()
    for w in re.sub(r"[^a-z0-9]+", " ", text.lower()).split():
        if w in STOP:
            continue
        out.add(w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w)
    return out


def code(w):
    return hashlib.sha256(("ee-mcqs:" + w).encode()).hexdigest()[:6]


def hashed(text):
    return {code(w) for w in words(text)} or {code(text.strip().lower())}


def share(a, b):
    return len(a & b) / len(a | b) if a and b else 0.0


def same_answer(a, b):
    return len(a & b) / max(1, min(len(a), len(b)))


def load(name):
    with open(os.path.join(HERE, name), encoding="utf-8") as f:
        return json.load(f)


def matches(q, ans, pool):
    """Best matches as (score, answers agree, id)."""
    hq, ha = hashed(q), hashed(ans)
    out = []
    for i, wq, wa in pool:
        s, same = share(hq, wq), same_answer(ha, wa)
        if s >= .5 or (same >= .99 and s >= .4):
            out.append((round(s, 2), same >= .99, i))
    return sorted(out, reverse=True)[:5]


def main():
    bank = [(str(i), set(a), set(b)) for i, a, b in load("bank_index.json")["q"]]
    feed = load("feed.json")
    pool = list(bank)
    if len(sys.argv) >= 4 and sys.argv[1] == "--find":
        pool += [(q["id"], hashed(q["q"]), hashed(q["o"][q["a"]])) for q in feed["questions"]]
        hits = matches(sys.argv[2], sys.argv[3], pool)
        for s, same, i in hits:
            print(f"question {i}: {int(s * 100)}% of the words match, " + ("same answer" if same else "different answer"))
        print("Already in the app: add it to \"again\" instead." if any(s >= .8 and same for s, same, _ in hits)
              else "Looks new." if not hits else "Close to an existing question. Add it only if it tests a different point.")
        return 0

    bad, warn = [], []
    def need(ok, text):
        if not ok:
            bad.append(text)
    need(feed.get("v") == 1, "v must be 1")
    today = datetime.date.today() + datetime.timedelta(days=1)
    def day(s, where):
        try:
            need(datetime.date.fromisoformat(s) <= today, f"{where}: date is in the future")
        except (TypeError, ValueError):
            bad.append(f"{where}: date must look like 2026-12-27")
    day(feed.get("updated"), "updated")
    papers = feed.get("papers", {})
    for c, p in papers.items():
        need(re.fullmatch(r"[A-Z0-9]{2,8}", c) is not None, f"paper {c}: use 2 to 8 capital letters or digits")
        need(p.get("name") and p.get("dept") and str(p.get("url", "")).startswith("https://"), f"paper {c}: needs name, dept and an https url")
        need(isinstance(p.get("real"), bool), f"paper {c}: real must be true (shared test paper) or false (book or practice)")
    seen = set()
    for q in feed.get("questions", []):
        w = str(q.get("id"))
        need(re.fullmatch(r"u\d{4,}", w) is not None, f"{w}: id must look like u0001")
        need(w not in seen, f"{w}: id used twice")
        seen.add(w)
        o = q.get("o")
        if not (isinstance(q.get("q"), str) and isinstance(o, list) and len(o) == 4 and all(isinstance(x, str) and x.strip() for x in o)):
            bad.append(f"{w}: needs a question and four options")
            continue
        need(q.get("t") in TOPICS, f"{w}: unknown topic {q.get('t')}")
        need(q.get("l") in (1, 2, 3), f"{w}: level must be 1, 2 or 3")
        need(q.get("a") in (0, 1, 2, 3), f"{w}: a must be 0, 1, 2 or 3")
        need(len({x.strip() for x in o}) == 4, f"{w}: two options are the same")
        need(isinstance(q.get("e"), str) and 5 <= len(q["e"]) <= 220, f"{w}: needs a short explanation")
        need(8 <= len(q["q"]) <= 220 and max(map(len, o)) <= 100, f"{w}: question or option too long")
        need(q.get("p") and all(c in papers for c in q["p"]), f"{w}: p must list codes from papers")
        need(not re.search(r"<[a-z/]", json.dumps(q)), f"{w}: no HTML")
        day(q.get("d"), w)
        if q.get("a") in (0, 1, 2, 3):
            ans = o[q["a"]]
            for s, same, i in matches(q["q"], ans, pool):
                if s >= .8 and same:
                    bad.append(f"{w}: same as question {i}. Put it in \"again\" instead.")
                elif s >= .6:
                    warn.append(f"{w}: close to question {i} ({int(s * 100)}% of the words). Check that it tests a different point.")
            pool.append((w, hashed(q["q"]), hashed(ans)))
            rest = sorted(len(x) for x in o if x != ans)
            if len(ans) > 1.8 * rest[-1] and len(ans) > rest[-1] + 12:
                warn.append(f"{w}: the answer is much longer than the other options")
    known = {i for i, _, _ in pool}
    for r in feed.get("again", []):
        need(str(r.get("id")) in known and r.get("p") in papers, f"again {r}: needs a known question id and a paper code")
    for r in feed.get("fix", []):
        ok = str(r.get("id")) in known and isinstance(r.get("o"), list) and len(r["o"]) == 4 and r.get("a") in (0, 1, 2, 3) and r.get("q") and r.get("e")
        need(ok, f"fix {r.get('id')}: needs a known id with q, o, a and e")
    for i in feed.get("remove", []):
        need(str(i) in known, f"remove {i}: no such question")
    size = os.path.getsize(os.path.join(HERE, "feed.json"))
    need(size < 2_000_000, f"feed.json is {size} bytes, over 2 MB")
    for x in warn:
        print("CHECK", x)
    for x in bad:
        print("ERROR", x)
    n = len(feed.get("questions", []))
    levels = [sum(q.get("l") == k for q in feed.get("questions", [])) for k in (1, 2, 3)]
    print(f"{n} questions (easy {levels[0]}, medium {levels[1]}, hard {levels[2]}), {len(feed.get('again', []))} repeats, "
          f"{len(feed.get('fix', []))} corrections, {size} bytes. " + ("NOT ready to publish." if bad else "Ready to publish."))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
