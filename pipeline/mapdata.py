"""商場周邊鼠患地圖資料：由已發布新聞篩選「發現老鼠/鼠蹤」同「政府部門鼠患巡查」，
按 config/malls.json 嘅附近關鍵字配對商場，累積保存一年。"""
import html
import json
import re
import urllib.parse
import urllib.request
from . import classify as C, dedupe as D, fetch
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

RAT_WORDS = ["老鼠", "鼠蹤", "鼠患", "鼠屍", "死鼠", "活鼠", "大鼠", "小鼠", "鼠群", "群鼠", "滅鼠", "防鼠", "捕鼠", "鼠板", "鼠洞", "碩鼠", "巨鼠", "現鼠", "鼠隨", "鼠跡"]
GOV_WORDS = ["食環署","食環", "食署", "食物環境衞生署", "食物環境衛生署", "衞生署", "衛生署", "民政事務處", "民政處", "政府部門", "跨部門", "環境及生態局", "漁護署"]
INSPECT_WORDS = ["巡查", "巡視", "視察", "巡邏", "排查", "滅鼠行動", "滅鼠工作", "滅鼠安排", "防治鼠患", "鼠患巡查", "聯合行動", "執法行動", "雷霆行動", "天羅行動", "防治措施", "消除蟲鼠通知","檢控","追擊","巡","整治","防鼠視察","聯合視察","布籠滅鼠","滅鼠"]
EXCLUDE = ["米老鼠", "老鼠仔搵窿捐", "倉鼠", "松鼠", "滑鼠", "老鼠藥尋短", "食老鼠藥"]
# 比喻盜竊／卡通人物活動：短語內的「老鼠」不得繞過排除（新聞及地圖一致）
HARD_EXCLUDE = ["機艙老鼠", "飛機老鼠", "航班老鼠", "米奇老鼠"]
DISNEY_ACTIVITY = ["米奇", "七欖", "聯手", "合作", "巡遊", "表演", "活動", "登場", "踩入"]
# Lau 指示不上地圖：立法會質詢鼠患、鼠患黑點地圖報道、發現老鼠藥；
# 一般策略／政策訪問無具體見鼠或排查地點不上圖
MAP_EXCLUDE_PATTERNS = [r"立法會.*鼠", r"鼠患黑點地圖", r"黑點地圖.*鼠", r"老鼠藥", r"鼠藥", r"黑點定義",
                        r"科學滅鼠", r"片區防治", r"策略性滅鼠", r"滅鼠策略",
                        r"策略.{0,12}(滅鼠|鼠患黑點)", r"(滅鼠|鼠患).{0,8}策略",
                        r"鼠患黑點.{0,12}(目標|減[六七八九十\d])", r"目標.{0,12}鼠患黑點"]

def map_excluded(title):
    return any(re.search(pat, title or "") for pat in MAP_EXCLUDE_PATTERNS)


def load_json(p, default):
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default


def item_text(item):
    parts = [item.get("title", ""), item.get("summary", "")]
    parts += [s.get("title", "") for s in item.get("sources", [])]
    return " ".join(parts)


def classify_type(item):
    """回傳 'inspection'（政府巡查）、'sighting'（發現老鼠/鼠蹤）或 None。"""
    text = item_text(item)
    # 評論／社論不上地圖：正文提及地名不作鼠蹤定位
    if C.is_commentary(item):
        return None
    # 多店舊案匯總不上地圖：標題涉及多間連鎖／屢現，並非單一地點新事件
    if C.is_supermarket_roundup(item):
        return None
    if C.is_hardware_trivia(text):
        return None
    if C.is_plush_trivia(text):
        return None
    if map_excluded(item.get("title", "")):
        return None
    if any(x in text for x in HARD_EXCLUDE):
        return None
    if "迪士尼" in text and any(w in text for w in DISNEY_ACTIVITY):
        return None
    if any(x in text for x in EXCLUDE) and not any(w in text for w in ["鼠患", "滅鼠", "鼠蹤"]):
        return None
    if not any(w in text for w in RAT_WORDS):
        return None
    if any(g in text for g in GOV_WORDS) and any(w in text for w in INSPECT_WORDS):
        return "inspection"
    if re.search(r"巡.*檢控|提\d*宗檢控|捉\d*活鼠", text):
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
                "scope": "mall", "mall_id": m["mall_id"], "mall_name": m["mall_name"], "location_name": m["mall_name"],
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
            same_place = o.get("mall_id") == e.get("mall_id") and o.get("location_name") == e.get("location_name") and o["matched_keyword"] == e["matched_keyword"]
            if o.get("scope","mall") != e.get("scope","mall"):
                continue
            try:
                gap = abs((datetime.fromisoformat(e["date"]) - datetime.fromisoformat(o["date"])).days)
            except ValueError:
                continue
            if same_place and gap <= window_days and (gap <= 2 or D.similarity(e["title"], o["title"]) >= threshold):
                target = o
                break
            # 跨地點只在標題高度相似／同一場景時合併，避免不同地點視察報道誤併
            # （如錦鞍苑視察曾因相似度0.27被併入大圍標記）
            if not same_place and e.get("scope")=="hk" and gap <= 3 and (
                    D.similarity(e["title"], o["title"]) >= 0.55
                    or D._scene_same_event(e["title"], o["title"])
                    or D._swarm_same_event(e["title"], o["title"])):
                target = o
                break
        if target is None:
            e = dict(e)
            e["report_count"] = len(e.get("sources", [])) or 1
            out.append(e)
        else:
            if e["type"] == "inspection":
                target["type"] = "inspection"
            seen = {(x["media"], x["url"]) for x in target["sources"]}
            target["sources"] += [x for x in e["sources"] if (x["media"], x["url"]) not in seen]
            target["report_count"] = len(target["sources"])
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



# ---------- 全港地圖 ----------
def load_locations():
    cfg = load_json(ROOT / "config/locations.json", {"locations": [], "non_hk_keywords": []})
    return cfg.get("locations", []), cfg.get("non_hk_keywords", [])


def _keyword_count(text, kw):
    """跨字組合不算地點命中：「處理大隴街」的「理大」是「處理」＋街名，
    與理工大學無關；「理大飯堂」等真個案（理大前非「處」）不受影響。"""
    if kw == "理大":
        return len(re.findall(r"(?<!處)理大", text))
    return text.count(kw)


def match_location(text, locations):
    """長關鍵字優先；同長取出現次數多者。回傳 (location, keyword) 或 None。"""
    best = None
    for loc in locations:
        for kw in loc["keywords"]:
            n = _keyword_count(text, kw)
            if n and (best is None or (len(kw), n) > (len(best[1]), best[2])):
                best = (loc, kw, n)
    return (best[0], best[1]) if best else None


def _fetch_text(url, timeout=8):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; HKPestIntelBot/1.0)"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read(600000)
    text = raw.decode("utf-8", "ignore")
    text = re.sub(r"<script.*?</script>|<style.*?</style>", " ", text, flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def _decode_google_news(url, timeout=8):
    """Google News RSS 連結解碼為原文連結（batchexecute）；失敗回傳空字串。"""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            page = r.read(800000).decode("utf-8", "ignore")
        sg = re.search(r'data-n-a-sg="([^"]+)"', page).group(1)
        ts = re.search(r'data-n-a-ts="([^"]+)"', page).group(1)
        aid = url.split("/articles/")[1].split("?")[0]
        inner = (f'["garturlreq",[["en-US","en-US",["FINANCE_TOP_INDICES","WEB_TEST_1_0_0"],'
                 f'null,null,1,1,"US:en",null,180,null,null,null,null,null,0,null,null,'
                 f'[1608992183,723341000]],"en-US","US",1,[2,3,4,8],1,0,"655000234",0,0,null,0],'
                 f'"{aid}",{ts},"{sg}"]')
        data = urllib.parse.urlencode({"f.req": json.dumps([[["Fbv4je", inner]]])}).encode()
        req2 = urllib.request.Request(
            "https://news.google.com/_/DotsSplashUi/data/batchexecute", data=data,
            headers={"User-Agent": "Mozilla/5.0",
                     "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8"})
        with urllib.request.urlopen(req2, timeout=timeout) as r:
            resp = r.read().decode("utf-8", "ignore")
        m = re.search(r'https?://[^"\\ ]+', resp.split("garturlres")[-1])
        return m.group(0) if m else ""
    except Exception:
        return ""


def fetch_body_text(item, timeout=8):
    """開啟原文抽取內文：直接連結優先，Google News 連結先解碼。失敗回傳空字串。"""
    for u in [s.get("url", "") for s in item.get("sources", []) if s.get("url")]:
        target = _decode_google_news(u, timeout) if "news.google.com" in u else u
        if not target:
            continue
        try:
            t = _fetch_text(target, timeout)
            if len(t) > 200:
                return t
        except Exception:
            continue
    return ""

def to_hk_entries(items, locations, non_hk, body_checked=None, max_body=40, log=print):
    """全港標記：標題/摘要/地區欄定位不到時，抽取內文再定位（每輪上限 max_body 則）。"""
    entries, stats = [], {"rat_items": 0, "located_title": 0, "located_body": 0,
                          "body_tried": 0, "body_ok": 0, "unlocated": 0, "non_hk": 0}
    body_checked = body_checked if body_checked is not None else set()
    for item in items:
        if item.get("status") not in (None, "published"):
            continue
        typ = classify_type(item)
        if not typ:
            continue
        stats["rat_items"] += 1
        text = item_text(item)
        # 標題地點優先：摘要／來源標題／正文的較長關鍵詞不得覆蓋標題具體地點
        found = match_location(item.get("title", ""), locations)
        via = "title"
        if not found:
            found = match_location(text, locations)
            via = "summary"
        if not found and item.get("districts"):
            found = match_location(" ".join(item["districts"]), locations)
            via = "district"
        if found and (via == "district" or found[0]["name"].endswith("區")) \
                and item.get("id") not in body_checked and stats["body_tried"] < max_body:
            stats["body_tried"] += 1
            body_checked.add(item.get("id"))
            body = fetch_body_text(item)
            if body:
                stats["body_ok"] += 1
                better = match_location(body, locations)
                if better and len(better[1]) > len(found[1]):
                    found, via = better, "body"
        if not found:
            if any(k in text for k in non_hk):
                stats["non_hk"] += 1
                continue
            if item.get("id") in body_checked or stats["body_tried"] >= max_body:
                stats["unlocated"] += 1
                continue
            stats["body_tried"] += 1
            body_checked.add(item.get("id"))
            body = fetch_body_text(item)
            if body:
                stats["body_ok"] += 1
                if any(k in body[:2000] for k in non_hk) and not match_location(body, locations):
                    stats["non_hk"] += 1
                    continue
                found = match_location(body, locations)
                via = "body"
            if not found:
                stats["unlocated"] += 1
                continue
        loc, kw = found
        stats["located_body" if via == "body" else "located_title"] += 1
        src = (item.get("sources") or [{}])[0]
        entries.append({
            "key": f"hk|{item.get('id')}|{loc['name']}", "id": item.get("id"), "type": typ,
            "scope": "hk", "mall_id": None, "mall_name": loc["name"], "location_name": loc["name"],
            "lat": loc["lat"], "lng": loc["lng"], "matched_keyword": kw, "located_via": via,
            "title": item.get("title", ""), "summary": item.get("summary", ""),
            "date": item.get("first_seen", ""), "media": src.get("media", ""), "url": src.get("url", ""),
            "sources": [{"media": s.get("media", ""), "url": s.get("url", "")} for s in item.get("sources", [])],
        })
    log(f"  [全港地圖] {stats}")
    return entries, stats


def search_mall_news(malls, log=print):
    """逐個商場用 Google News 搜尋（365日）：標題未必寫商場名，但內文有提及都搵到。
    只保留標題有鼠患字眼嘅，減低誤報。搜尋失敗唔影響主流程。"""
    entries = []
    seen_mall_names = set()
    for mall in malls:
        base = mall["name"].rstrip("一二三期")
        if base in seen_mall_names:
            continue
        seen_mall_names.add(base)
        src = {"id": f"gn_mall_{mall['id']}", "name": f"Google News：{base}",
               "type": "google_news", "tier": "media",
               "query": f'("{base}" OR "{mall.get("name_en", base)}") (老鼠 OR 鼠患 OR 鼠蹤 OR 滅鼠 OR 鼠屍 OR 碩鼠 OR 巨鼠) when:365d'}
        try:
            raw = fetch.parse_feed(fetch.download(fetch.source_url(src), retries=1), src)
        except Exception as e:
            log(f"  [地圖搜尋失敗] {base}: {e}")
            continue
        items = [{"id": D.event_id(it["title"]), "title": it["title"],
                  "summary": it.get("description", "") or it["title"],
                  "first_seen": it["published"], "status": "published",
                  "sources": [{"media": it["media"], "url": it["url"], "title": it["title"]}]}
                 for it in raw if it.get("published")]
        # 標題要有鼠患字眼；商場名須喺標題/摘要/內文確認，非香港地點不上圖
        _, non_hk = load_locations()
        for it in items:
            if classify_type(it) is None:
                continue
            text = item_text(it)
            if any(k in text for k in non_hk):
                continue
            if base not in text and mall.get("name_en", base) not in text:
                body = fetch_body_text(it)
                if not body or base not in body:
                    continue
                if any(k in body[:2000] for k in non_hk):
                    continue
            for m in malls:
                if m["name"].rstrip("一二三期") != base:
                    continue
                typ = classify_type(it)
                src0 = it["sources"][0]
                entries.append({"key": f"{it['id']}|{m['id']}", "id": it["id"], "type": typ,
                                "scope": "mall", "mall_id": m["id"], "mall_name": m["name"], "location_name": m["name"], "lat": m["lat"], "lng": m["lng"],
                                "matched_keyword": base, "title": it["title"], "summary": it["summary"],
                                "date": it["first_seen"], "media": src0["media"], "url": src0["url"],
                                "sources": [{"media": src0["media"], "url": src0["url"]}]})
        log(f"  [地圖搜尋] {base}: {len(raw)} 則")
    return entries

def update_map_data(published_items, now=None, search=True):
    """合併新配對入 data/map_news.json/.js，刪除超過一年嘅記錄。回傳 payload。"""
    now = now or datetime.now(timezone.utc)
    cfg = load_json(ROOT / "config/malls.json", {"malls": [], "radius_m": 300, "retention_days": 365})
    prev = load_json(DATA / "map_news.json", {})
    locations0, _ = load_locations()
    existing = []
    for e in prev.get("items", []):
        title = e.get("title", "")
        # 清理既有錯誤標記：比喻盜竊、迪士尼人物活動、一般策略／政策訪問、評論／社論、多店匯總、公仔趣聞
        if C.is_commentary(e) or C.is_supermarket_roundup(e) or C.is_plush_trivia(title) or map_excluded(title) or any(x in title for x in HARD_EXCLUDE):
            continue
        if "迪士尼" in title and any(w in title for w in DISNEY_ACTIVITY):
            continue
        existing.append(e)
    for e in existing:
        e.setdefault("scope", "mall"); e.setdefault("location_name", e.get("mall_name"))
        if (e.get("summary") or "").strip() == (e.get("title") or "").strip():
            e["summary"] = ""
        if re.search(r"巡.*檢控|提\d*宗檢控", e.get("title", "")):
            e["type"] = "inspection"
        # 既有標記按現行規則重算類型（紅色目擊／藍色政府排查）
        typ = classify_type(e)
        if typ:
            e["type"] = typ
        # 既有全港標記按標題地點覆核定位（標題具體地點優先於舊正文定位）
        if e.get("scope") == "hk":
            found = match_location(e.get("title", ""), locations0)
            if found and not found[0]["name"].endswith("區") and found[0]["name"] != e.get("location_name"):
                loc, kw = found
                e.update({"mall_name": loc["name"], "location_name": loc["name"],
                          "lat": loc["lat"], "lng": loc["lng"],
                          "matched_keyword": kw, "located_via": "title",
                          "key": f"hk|{e.get('id')}|{loc['name']}"})
    by_key = {e["key"]: e for e in existing if e.get("key")}
    mall_entries = to_map_entries(published_items, cfg["malls"])
    for e in mall_entries:
        by_key[e["key"]] = e
    locations, non_hk = load_locations()
    body_checked = set(prev.get("body_checked", []))
    hk_entries, hk_stats = to_hk_entries(published_items, locations, non_hk, body_checked)
    # 來源對賬：既有標記如誤載其他事件（不同地點）的來源，移除之，
    # 令每個來源只留在其自身事件地點的標記
    fresh_by_url = {}
    for e in mall_entries + hk_entries:
        for s in e.get("sources", []):
            fresh_by_url[s["url"]] = e
    for e in list(by_key.values()):
        kept = []
        for s in e.get("sources", []):
            fresh = fresh_by_url.get(s["url"])
            if fresh and fresh.get("id") != e.get("id") \
                    and fresh.get("location_name") != e.get("location_name"):
                continue
            kept.append(s)
        if kept:
            e["sources"] = kept
    mall_item_ids = {e.get("id") for e in by_key.values() if e.get("scope") == "mall"}
    for e in hk_entries:
        if e.get("id") not in mall_item_ids:  # 已有商場標記嘅新聞唔重複標全港
            by_key[e["key"]] = e
    if search:
        for e in search_mall_news(cfg["malls"]):
            by_key.setdefault(e["key"], e)
    items = merge_duplicates(prune(list(by_key.values()), now, cfg.get("retention_days", 365)))
    for e in items:
        if (e.get("summary") or "").strip() == (e.get("title") or "").strip():
            e["summary"] = ""
        e["report_count"] = len(e.get("sources", [])) or e.get("report_count", 1)
    items.sort(key=lambda e: e["date"], reverse=True)
    payload = {"generated": now.isoformat(), "radius_m": cfg.get("radius_m", 300),
               "retention_days": cfg.get("retention_days", 365),
               "malls": [{k: m[k] for k in ("id", "name", "lat", "lng")} for m in cfg["malls"]],
               "count": len(items), "hk_stats": hk_stats, "body_checked": sorted(x for x in body_checked if x)[-2000:], "items": items}
    DATA.mkdir(parents=True, exist_ok=True)
    (DATA / "map_news.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    (DATA / "map_news.js").write_text("window.MAP_DATA = " + json.dumps(payload, ensure_ascii=False) + ";",
                                      encoding="utf-8")
    return payload
