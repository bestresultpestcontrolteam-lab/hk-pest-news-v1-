"""商場周邊鼠患地圖資料：由已發布新聞篩選「發現老鼠/鼠蹤」同「政府部門鼠患巡查」，
按 config/malls.json 嘅附近關鍵字配對商場，累積保存一年。"""
import json
import re
from . import dedupe as D
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

RAT_WORDS = ["老鼠", "鼠蹤", "鼠患", "鼠屍", "死鼠", "活鼠", "大鼠", "小鼠", "鼠群", "群鼠", "滅鼠", "捕鼠", "鼠板", "鼠洞"]
GOV_WORDS = ["食環署", "食署", "食物環境衞生署", "食物環境衛生署", "衞生署", "衛生署", "民政事務處", "民政處", "政府部門", "跨部門", "環境及生態局", "漁護署"]
INSPECT_WORDS = ["巡查", "巡視", "巡邏", "滅鼠行動", "滅鼠工作", "防治鼠患", "鼠患巡查", "聯合行動", "執法行動"]
EXCLUDE = ["米老鼠", "老鼠仔搵窿捐", "倉鼠", "松鼠", "滑鼠"]


def load_json(p, default):
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default


def item_text(item):
    parts = [item.get("title", ""), item.get("summary", "")]
    parts += [s.get("title", "") for s in item.get("sources", [])]
    return " ".join(parts)


def classify_type(item):
    """回傳 'inspection'（政府巡查）、'sighting'（發現老鼠/鼠蹤）或 None。"""
    text = item_text(item)
    if any(x in text for x in EXCLUDE) and not any(w in text for w in ["鼠患", "滅鼠", "鼠蹤"]):
        return None
    if not any(w in text for w in RAT_WORDS):
        return None
    if any(g in text for g in GOV_WORDS) and any(w in text for w in INSPECT_WORDS):
        return "inspection"
    return "sighting"


def match_malls(item, malls):
    text = item_text(item)
    out = []
    for mall in malls:
        for kw in mall["keywords"]:
            if kw.lower() in text.lower():
                out.append({"mall_id": mall["id"], "mall_name": mall["name"],
                            "lat": mall["lat"], "lng": mall["lng"], "keyword": kw})
                break
    return out


def to_map_entries(items, malls):
    entries = []
    for item in items:
        if item.get("status") not in (None, "published"):
            continue
        typ = classify_type(item)
        if not typ:
            continue
        for m in match_malls(item, malls):
            src = (item.get("sources") or [{}])[0]
            entries.append({
                "key": f"{item.get('id')}|{m['mall_id']}",
                "id": item.get("id"), "type": typ,
                "mall_id": m["mall_id"], "mall_name": m["mall_name"],
                "lat": m["lat"], "lng": m["lng"], "matched_keyword": m["keyword"],
                "title": item.get("title", ""), "summary": item.get("summary", ""),
                "date": item.get("first_seen", ""),
                "media": src.get("media", ""), "url": src.get("url", ""),
                "sources": [{"media": s.get("media", ""), "url": s.get("url", "")}
                            for s in item.get("sources", [])],
            })
    return entries



def merge_duplicates(entries, window_days=7, threshold=0.25):
    """同一單新聞多間媒體報道只計一次：同商場、同配對位置、7日內、標題相似就合併，
    來源連結全部保留，日期用最早報道。"""
    out = []
    for e in sorted(entries, key=lambda x: x["date"]):
        target = None
        for o in out:
            if o["mall_id"] != e["mall_id"] or o["matched_keyword"] != e["matched_keyword"]:
                continue
            try:
                gap = abs((datetime.fromisoformat(e["date"]) - datetime.fromisoformat(o["date"])).days)
            except ValueError:
                continue
            if gap <= window_days and D.similarity(e["title"], o["title"]) >= threshold:
                target = o
                break
        if target is None:
            e = dict(e)
            e["report_count"] = 1
            out.append(e)
        else:
            target["report_count"] = target.get("report_count", 1) + 1
            if e["type"] == "inspection":
                target["type"] = "inspection"
            seen = {(x["media"], x["url"]) for x in target["sources"]}
            target["sources"] += [x for x in e["sources"] if (x["media"], x["url"]) not in seen]
    return out

def prune(entries, now, retention_days=365):
    cutoff = now - timedelta(days=retention_days)
    kept = []
    for e in entries:
        try:
            d = datetime.fromisoformat(e["date"])
        except (ValueError, KeyError, TypeError):
            continue
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        if d >= cutoff:
            kept.append(e)
    return kept


def update_map_data(published_items, now=None):
    """合併新配對入 data/map_news.json/.js，刪除超過一年嘅記錄。回傳 payload。"""
    now = now or datetime.now(timezone.utc)
    cfg = load_json(ROOT / "config/malls.json", {"malls": [], "radius_m": 300, "retention_days": 365})
    existing = load_json(DATA / "map_news.json", {}).get("items", [])
    by_key = {e["key"]: e for e in existing if e.get("key")}
    for e in to_map_entries(published_items, cfg["malls"]):
        by_key[e["key"]] = e
    items = merge_duplicates(prune(list(by_key.values()), now, cfg.get("retention_days", 365)))
    items.sort(key=lambda e: e["date"], reverse=True)
    payload = {"generated": now.isoformat(), "radius_m": cfg.get("radius_m", 300),
               "retention_days": cfg.get("retention_days", 365),
               "malls": [{k: m[k] for k in ("id", "name", "lat", "lng")} for m in cfg["malls"]],
               "count": len(items), "items": items}
    DATA.mkdir(parents=True, exist_ok=True)
    (DATA / "map_news.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    (DATA / "map_news.js").write_text("window.MAP_DATA = " + json.dumps(payload, ensure_ascii=False) + ";",
                                      encoding="utf-8")
    return payload
