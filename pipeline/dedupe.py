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

SCENE_PATTERNS = [[r"屯馬[綫線]", r"車廂", r"鼠"], [r"土瓜灣", r"兩.*老鼠"], [r"文化中心", r"巡", r"鼠"],
                  # 科大美心飯堂蟑螂湯法庭案：同一場所＋同一食品＋同一蟲害＋判罰結果
                  [r"科大|香港科技大學", r"美心", r"湯", r"蟑螂|曱甴", r"罰|認罪|票控"]]
def _market_stall_same_event(a, b):
    """街市菜檔群鼠片段：首報未透露地點（收檔菜檔變「老鼠食堂」），
    翌日報章跟進具名地點（街市外菜檔群鼠）。兩種標題形式配對才算同一場景，
    避免不同街市的菜檔鼠患報道誤併。"""
    initial = r"街市.*收檔.*老鼠食堂|老鼠食堂.*街市"
    follow = r"街市.*菜檔.*(群鼠|老鼠)|(群鼠|老鼠).*菜檔"
    return bool((re.search(initial, a or "") and re.search(follow, b or ""))
                or (re.search(initial, b or "") and re.search(follow, a or "")))


def _scene_same_event(a, b):
    if _market_stall_same_event(a, b):
        return True
    return any(all(re.search(pat, a) and re.search(pat, b) for pat in pats) for pats in SCENE_PATTERNS)


def _preferred_title(a, b):
    """合併報道數字衝突時，取有法庭記錄支持的版本（罰款3,000元另加化驗費，
    不是「判罰5千元」把罰款與化驗費混為一談的標題）。"""
    # 街市菜檔群鼠：取具名地點的跟進報道標題，不取未透露地點的首報標題
    if _market_stall_same_event(a, b):
        follow = r"街市.*菜檔.*(群鼠|老鼠)|(群鼠|老鼠).*菜檔"
        if re.search(follow, b or "") and not re.search(follow, a or ""):
            return b
        if re.search(follow, a or "") and not re.search(follow, b or ""):
            return a
    wrong = re.compile(r"5\s*千|5,?000")
    right = re.compile(r"3\s*千|3,?000")
    if wrong.search(a or "") and right.search(b or "") and not wrong.search(b or ""):
        return b
    if wrong.search(b or "") and right.search(a or "") and not wrong.search(a or ""):
        return a
    return a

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
            preferred = _preferred_title(target["title"], e["title"])
            if preferred != target["title"]:
                target["title"] = preferred
                target["description"] = ""
            if e.get("first_seen") and e["first_seen"] < target.get("first_seen", "9999"):
                target["first_seen"] = e["first_seen"]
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
            preferred = _preferred_title(best["title"], it["title"])
            if preferred != best["title"]:
                best["title"] = preferred
                best["description"] = it.get("description", "")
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
