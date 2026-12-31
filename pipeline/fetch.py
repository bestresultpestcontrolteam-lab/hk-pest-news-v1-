"""步驟1：抓取 RSS / Google News 搜尋 RSS（只用標準庫）。"""
import html, re, time, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

UA = "HKPestIntelBot/1.0 (+internal monitoring)"


def google_news_url(query, lang="zh"):
    q = urllib.parse.quote(query)
    if lang == "en":
        return f"https://news.google.com/rss/search?q={q}&hl=en-HK&gl=HK&ceid=HK:en"
    return f"https://news.google.com/rss/search?q={q}&hl=zh-HK&gl=HK&ceid=HK:zh-Hant"


def source_url(src):
    if src["type"] == "google_news":
        return google_news_url(src["query"], src.get("lang", "zh"))
    return src["url"]


def download(url, retries=3, timeout=20):
    last = None
    for i in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception as e:  # noqa
            last = e
            # 429 Too Many Requests：等耐啲再試（15、30、60秒）
            wait = 15 * (2 ** i) if "429" in str(e) else 3 * (i + 1)
            if i < retries:
                time.sleep(wait)
    raise last


def strip_html(text):
    text = re.sub(r"<[^>]+>", " ", text or "")
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def parse_date(s):
    if not s:
        return None
    try:
        d = parsedate_to_datetime(s)
    except Exception:
        try:
            d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        except Exception:
            return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.astimezone(timezone.utc)


def parse_feed(xml_bytes, src):
    root = ET.fromstring(xml_bytes)
    items = []
    atom = "{http://www.w3.org/2005/Atom}"
    nodes = root.findall(".//item") or root.findall(f".//{atom}entry")
    for n in nodes:
        def g(tag):
            el = n.find(tag)
            if el is None:
                el = n.find(atom + tag)
            return el
        title = strip_html(g("title").text if g("title") is not None else "")
        link_el = g("link")
        link = ""
        if link_el is not None:
            link = (link_el.text or link_el.get("href") or "").strip()
        desc_el = g("description") if g("description") is not None else g("summary")
        desc = strip_html(desc_el.text if desc_el is not None else "")
        date_el = g("pubDate") if g("pubDate") is not None else g("updated")
        published = parse_date(date_el.text if date_el is not None else None)
        # Google News：<source> 為實際媒體名稱；標題尾 " - 媒體" 要拆走
        media = src["name"]
        s_el = n.find("source")
        if s_el is not None and s_el.text:
            media = s_el.text.strip()
            suffix = " - " + media
            if title.endswith(suffix):
                title = title[: -len(suffix)].strip()
            if desc.startswith(title):
                desc = desc[len(title):].strip(" -")
            if desc.endswith(media):
                desc = desc[: -len(media)].strip(" -")
        if not title or not link:
            continue
        items.append({
            "title": title, "url": link, "description": desc,
            "published": published.isoformat() if published else None,
            "media": media, "source_id": src["id"], "tier": src.get("tier", "media"),
            "topic": src.get("topic"),
        })
    return items


def fetch_all(sources, log=print):
    out, errors = [], []
    for src in sources:
        if not src.get("enabled", True):
            continue
        try:
            items = parse_feed(download(source_url(src)), src)
            log(f"  [OK] {src['name']}: {len(items)} 則")
            out.extend(items)
        except Exception as e:
            log(f"  [失敗] {src['name']}: {e}")
            errors.append({"source": src["id"], "error": str(e)})
        time.sleep(4)  # 禮貌間隔，減少 429
    return out, errors


# ---------- 原文抽取（供摘要及地圖正文定位共用） ----------
import json as _json

BROWSER_UA = "Mozilla/5.0 (compatible; HKPestIntelBot/1.0)"


def fetch_url_text(url, timeout=10):
    req = urllib.request.Request(url, headers={"User-Agent": BROWSER_UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read(900000)
    return raw.decode("utf-8", "ignore")


def decode_google_news(url, timeout=8):
    """Google News RSS 連結解碼為原文連結（batchexecute）；失敗回傳空字串。"""
    try:
        page = fetch_url_text(url, timeout)
        sg = re.search(r'data-n-a-sg="([^"]+)"', page).group(1)
        ts = re.search(r'data-n-a-ts="([^"]+)"', page).group(1)
        aid = url.split("/articles/")[1].split("?")[0]
        inner = (f'["garturlreq",[["en-US","en-US",["FINANCE_TOP_INDICES","WEB_TEST_1_0_0"],'
                 f'null,null,1,1,"US:en",null,180,null,null,null,null,null,0,null,null,'
                 f'[1608992183,723341000]],"en-US","US",1,[2,3,4,8],1,0,"655000234",0,0,null,0],'
                 f'"{aid}",{ts},"{sg}"]')
        data = urllib.parse.urlencode({"f.req": _json.dumps([[["Fbv4je", inner]]])}).encode()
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


def extract_paragraphs(page_html):
    """由原文 HTML 抽取描述及正文段落，清洗導航／廣告／相關新聞等雜訊。"""
    out = []
    for pat in (r'<meta[^>]+(?:name|property)=["\'](?:description|og:description)["\'][^>]+content=["\']([^"\']+)["\']',
                r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:name|property)=["\'](?:description|og:description)["\']'):
        for m in re.finditer(pat, page_html, flags=re.I):
            out.append(strip_html(m.group(1)))
    for m in re.finditer(r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
                         page_html, flags=re.S | re.I):
        try:
            data = _json.loads(m.group(1))
        except Exception:
            continue
        stack = [data]
        while stack:
            cur = stack.pop()
            if isinstance(cur, dict):
                for k in ("articleBody", "description"):
                    if isinstance(cur.get(k), str) and len(cur[k]) > 30:
                        out.append(strip_html(cur[k]))
                stack.extend(cur.values())
            elif isinstance(cur, list):
                stack.extend(cur)
    body = re.sub(r"<script.*?</script>|<style.*?</style>|<nav.*?</nav>|<header.*?</header>|"
                  r"<footer.*?</footer>|<aside.*?</aside>", " ", page_html, flags=re.S | re.I)
    for m in re.finditer(r"<p[^>]*>(.*?)</p>", body, flags=re.S | re.I):
        t = strip_html(m.group(1))
        if len(t) >= 20:
            out.append(t)
    seen, cleaned = set(), []
    for t in out:
        t = re.sub(r"\s+", " ", t).strip()
        if t and t not in seen:
            seen.add(t)
            cleaned.append(t)
    return cleaned
