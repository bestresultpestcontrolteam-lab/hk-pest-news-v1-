"""步驟3：去重 — 相同網址或標題相似度高的報道合併為一個「事件」。"""
import hashlib, re
from datetime import datetime, timedelta, timezone

PUNCT = re.compile(r"[\s\W_]+", re.UNICODE)


def norm(title):
    t = re.sub(r"【[^】]*】|\[[^\]]*\]|（[^）]*）", "", title)
    return PUNCT.sub("", t.lower())


def bigrams(s):
    return {s[i:i + 2] for i in range(len(s) - 1)} or {s}


def similarity(a, b):
    A, B = bigrams(norm(a)), bigrams(norm(b))
    return len(A & B) / max(1, min(len(A), len(B)))


def event_id(title):
    return hashlib.sha1(norm(title).encode()).hexdigest()[:12]


def _dt(s):
    return datetime.fromisoformat(s) if s else datetime.now(timezone.utc)


def _swarm_same_event(a, b):
    if not (any(w in a for w in ("鼠群","群鼠")) and any(w in b for w in ("鼠群","群鼠"))):
        return False
    na, nb = norm(a), norm(b)
    return any(na[i:i+4] in nb for i in range(len(na)-3))

SCENE_PATTERNS = [[r"屯馬[綫線]", r"車廂", r"鼠"], [r"土瓜灣", r"兩.*老鼠"], [r"文化中心", r"巡", r"鼠"]]
def _scene_same_event(a, b):
    return any(all(re.search(pat, a) and re.search(pat, b) for pat in pats) for pats in SCENE_PATTERNS)

def merge(new_items, existing_events, threshold=0.45, window_hours=72):
    # 先合併既有事件中同一鼠群事件的拆分報道
    collapsed = []
    for e in existing_events:
        target = None
        for c in collapsed:
            if abs(_dt(c["first_seen"]) - _dt(e["first_seen"])) <= timedelta(hours=window_hours) and (_swarm_same_event(c["title"], e["title"]) or similarity(c["title"], e["title"]) >= 0.45 or _scene_same_event(c["title"], e["title"])):
                target = c; break
        if target:
            for src in e["sources"]:
                if not any(s["url"] == src["url"] for s in target["sources"]):
                    target["sources"].append(src)
            _ord = {"高": 0, "中": 1, "低": 2}
            if _ord.get(e.get("priority"), 3) < _ord.get(target.get("priority"), 3):
                target["title"] = e["title"]; target["priority"] = e["priority"]
            target["needs_resummary"] = True
        else:
            collapsed.append(e)
    events = collapsed
    url_index = {s["url"]: e for e in events for s in e["sources"]}
    added = merged = 0
    for it in sorted(new_items, key=lambda x: x.get("published") or ""):
        if it["url"] in url_index:
            continue
        ref = _dt(it.get("published"))
        best, best_sim = None, 0.0
        for e in events:
            if abs(_dt(e["first_seen"]) - ref) > timedelta(hours=window_hours):
                continue
            sim = similarity(it["title"], e["title"])
            if sim > best_sim:
                best, best_sim = e, sim
        src = {k: it[k] for k in ("title", "url", "media", "published", "tier")}
        if best and (best_sim >= threshold or _swarm_same_event(it["title"], best["title"]) or _scene_same_event(it["title"], best["title"])):
            if not any(s["media"] == it["media"] and s["title"] == it["title"] for s in best["sources"]):
                best["sources"].append(src)
                merged += 1
            if it["tier"] == "official":
                best["tier"] = "official"
            best["needs_resummary"] = True
            if not best.get("topic") and it.get("topic"):
                best["topic"] = it["topic"]
            url_index[it["url"]] = best
        else:
            e = {"id": event_id(it["title"]), "title": it["title"], "description": it.get("description", ""),
                 "first_seen": it.get("published") or datetime.now(timezone.utc).isoformat(),
                 "tier": it["tier"], "sources": [src], "needs_resummary": True,
                 "relevance": it.get("relevance", 0), "topic": it.get("topic")}
            events.append(e)
            url_index[it["url"]] = e
            added += 1
    return events, added, merged
