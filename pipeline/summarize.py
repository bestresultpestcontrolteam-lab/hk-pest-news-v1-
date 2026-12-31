"""步驟5：每則新聞 2 至 3 句總結（約 60 至 120 字，書面語）。

生成次序（每日自動更新可持續運作，不依賴付費服務）：
1. 已設定 AI key 時用 AI（並驗證句數／字數，不合格改用規則式）；
2. 來源描述（政府 RSS 等）；
3. Bing 新聞 RSS 以標題搜尋，取報道摘要片段及原文連結；
4. 原文正文段落（直接連結，或 Google News 連結解碼後開啟）；
5. 後備：按標題、類別、地區及來源寫事實摘要，不虛構未確認內容。
抽取式總結只選與事件相關的關鍵句，清洗導航／廣告／相關新聞雜訊，
控制句數及字數，避免整段照抄及截斷半句。"""
import html, json, os, re, time, urllib.parse, urllib.request
import xml.etree.ElementTree as ET

from . import dedupe as D, fetch

PROMPT = """你是香港蟲害管理新聞編輯。只可根據以下提供的標題及描述，
以繁體中文書面語寫 2 至 3 句、共 60 至 120 字的客觀總結，寫明地點、發生何事、
涉及人物或部門及結果或跟進；不可加入資料沒有提及的數字、原因或結論，不可照抄標題。
再寫一句「管理提示」（30字內）；如資料不足，寫「資料不足，請參閱原文」。
只輸出 JSON：{"summary": "...", "management_note": "..."}

報道：
"""

SUMMARY_VERSION = 3  # 生成邏輯改進時遞增，令後備總結重新生成一次

PEST_WORDS = ["老鼠", "鼠患", "鼠蹤", "滅鼠", "防鼠", "捕鼠", "活鼠", "死鼠", "鼠群", "群鼠",
              "蚊患", "滅蚊", "防蚊", "登革熱", "基孔肯雅", "蟑螂", "曱甴", "木蝨", "白蟻",
              "蟲害", "害蟲", "除害", "誘蚊器", "大鼠戊型肝炎", "鼠洞", "鼠糞"]
ACTOR_WORDS = ["食環署", "衞生署", "衛生署", "衞生防護中心", "民政處", "民政事務處", "康文署",
               "漁護署", "區議員", "議員", "市民", "居民", "街坊", "網民", "目擊者", "店員",
               "食肆", "商戶", "管理處", "政府", "部門", "專家", "房協", "領展"]
ACTION_WORDS = ["巡查", "巡視", "視察", "排查", "檢控", "捉", "捕獲", "發現", "現身", "出沒",
                "投訴", "反映", "促請", "呼籲", "提醒", "公布", "表示", "指出", "跟進",
                "清理", "封堵", "噴霧", "宣傳", "街站", "感染", "確診", "新增", "回落"]
BOILERPLATE = ["相關新聞", "相關報道", "延伸閱讀", "熱門新聞", "推薦閱讀", "訂閱", "版權所有",
               "版權屬", "分享至", "分享到", "登入", "註冊", "留言", "廣告", "資料圖片",
               "圖片來源", "新聞來源", "責任編輯", "編輯：", "攝影：", "記者：", "點擊",
               "下載", "手機應用程式", "私隱政策", "使用條款", "聯絡我們", "關於我們",
               "首頁", "即時新聞", "港聞", "要聞港聞", "Copyright", "All rights reserved"]
SENT_SPLIT = re.compile(r"[^。！？!?]+[。！？!?]")


def _call_ai(text):
    if os.getenv("AZURE_OPENAI_ENDPOINT") and os.getenv("AZURE_OPENAI_KEY"):
        url = (f"{os.environ['AZURE_OPENAI_ENDPOINT'].rstrip('/')}/openai/deployments/"
               f"{os.environ['AZURE_OPENAI_DEPLOYMENT']}/chat/completions?api-version=2024-06-01")
        headers = {"api-key": os.environ["AZURE_OPENAI_KEY"], "Content-Type": "application/json"}
        body = {}
    elif os.getenv("OPENAI_API_KEY"):
        url = "https://api.openai.com/v1/chat/completions"
        headers = {"Authorization": f"Bearer {os.environ['OPENAI_API_KEY']}", "Content-Type": "application/json"}
        body = {"model": os.getenv("OPENAI_MODEL", "gpt-4o-mini")}
    else:
        return None
    body.update({"messages": [{"role": "user", "content": PROMPT + text}], "temperature": 0.1,
                 "response_format": {"type": "json_object"}})
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers)
    with urllib.request.urlopen(req, timeout=60) as r:
        content = json.loads(r.read())["choices"][0]["message"]["content"]
    return json.loads(content)


def sentence_count(text):
    return len(re.findall(r"[。！？]", text or ""))


def is_adequate(summary, title=""):
    """總結須 2 至 3 句、約 60 至 120 字、非空、不等於標題、不截斷半句。"""
    s = (summary or "").strip()
    return (55 <= len(s) <= 130 and 2 <= sentence_count(s) <= 3
            and s != (title or "").strip() and "…" not in s and "（共 " not in s
            and not s.endswith(("...", "，", "、"))
            and not re.fullmatch(r"共 \d+ 個來源報道", s))


def clean_sentence(s):
    s = fetch.strip_html(s or "")
    s = re.sub(r"^(【[^】]{0,12}】|\[[^\]]{0,12}\])\s*", "", s)
    s = re.sub(r"\s+", "", s) if len(re.findall(r"[\u4e00-\u9fff]", s)) > len(s) * 0.5 else s
    return s.strip(" -–—|｜")


def split_sentences(text):
    text = re.sub(r"\s+", " ", fetch.strip_html(text or "")).strip()
    parts = SENT_SPLIT.findall(text)
    tail = text[sum(len(p) for p in parts):].strip()
    if tail and len(tail) >= 15 and not tail.endswith(("…", "...")):
        parts.append(tail + "。")
    return [clean_sentence(p) for p in parts if clean_sentence(p)]


def _score(sentence, event, index):
    if len(sentence) < 14 or len(sentence) > 260:
        return -99
    if any(b in sentence for b in BOILERPLATE):
        return -99
    if "http" in sentence or sentence.count("|") >= 2:
        return -99
    score = 0.0
    score += 3 * sum(w in sentence for w in PEST_WORDS)
    score += 2 * sum(w in sentence for w in ACTOR_WORDS)
    score += 1.5 * sum(w in sentence for w in ACTION_WORDS)
    score += 2 * sum(d in sentence for d in event.get("districts") or [])
    if re.search(r"\d", sentence):
        score += 1.5
    # 與標題共享詞彙代表切題；幾乎完全重複標題則扣分
    sim = D.similarity(sentence, event.get("title", ""))
    score += 4 * sim if sim < 0.85 else -6
    score += max(0, 2.5 - index * 0.35)  # 原文靠前通常是導語
    if 25 <= len(sentence) <= 65:
        score += 1.5
    return score


def _trim_sentence(sentence, limit=72):
    if len(sentence) <= limit:
        return sentence
    core = sentence.rstrip("。！？")
    cut = max(core.rfind(sep, 30, limit) for sep in ("，", "；", "、"))
    if cut >= 30:
        return core[:cut] + "。"
    return core[:limit - 1].rstrip("，、；：") + "。"


def context_sentence(event):
    cats = "、".join(event.get("categories") or ["蟲害管理"])
    districts = "、".join(event.get("districts") or [])
    media = "、".join(list(dict.fromkeys(s.get("media", "") for s in event.get("sources", []) if s.get("media")))[:2])
    where = f"{districts}的" if districts else ""
    by = f"來源為{media}，" if media else ""
    return f"該報道{by}涉及{where}{cats}議題，具體經過、涉事地點及後續跟進見原文連結。"


def select_summary(texts, event):
    """由候選文本選 2 至 3 句關鍵句，組成約 60 至 120 字總結；無合適句子回傳空字串。"""
    candidates = []
    for text in texts:
        for i, s in enumerate(split_sentences(text)):
            sc = _score(s, event, i)
            if sc > 0:
                candidates.append((sc, len(candidates), s))
    # 去除近乎重複的句子，保留分數較高者
    uniq = []
    for cand in sorted(candidates, key=lambda c: -c[0]):
        if all(D.similarity(cand[2], u[2]) < 0.8 for u in uniq):
            uniq.append(cand)
    if not uniq:
        return ""
    chosen, total = [], 0
    for sc, order, s in sorted(uniq, key=lambda c: -c[0]):
        s = _trim_sentence(s)
        if chosen and total + len(s) > 120:
            continue
        chosen.append((order, s))
        total += len(s)
        if len(chosen) >= 3 or total >= 95:
            break
    sentences = [s for _, s in sorted(chosen)]
    if len(sentences) == 1 or total < 60:
        sentences.append(context_sentence(event))
    summary = "".join(sentences[:3])
    while len(summary) > 125 and len(sentences) > 2:
        sentences.pop()
        summary = "".join(sentences)
    if len(summary) > 130:
        summary = _trim_sentence(sentences[0], 70) + context_sentence(event)
    return summary


def fallback_summary(event):
    """原文未能取得時的後備事實摘要：只用標題、類別、地區及來源，不虛構。"""
    title = (event.get("title") or "").strip()
    core = re.sub(r"\s*[-–—]\s*[^|｜]{2,12}$", "", title)
    core = re.sub(r"[｜|]\s*(有片|附圖|圖輯|港澳|要聞)\s*$", "", core).strip()
    core = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "，", core)
    core = re.sub(r"\s+", "", core).strip("，")
    if re.search(r"評論|社論|正論", title):
        first = f"評論文章圍繞「{core}」提出意見，屬評論性質，並非單一鼠蹤事件。"
        summary = first + context_sentence(event)
    else:
        # 標題分句改寫為陳述句，避免整段照抄標題形式
        clauses = [re.sub(r"[？！?!]", "，", c).strip("，")
                   for c in core.split("，") if len(c.strip()) >= 4]
        if len(clauses) >= 3 and sum(len(c) for c in clauses[:3]) >= 48:
            summary = "。".join(_trim_sentence(c + "。", 55).rstrip("。")
                                 for c in clauses[:3]) + "。"
        elif len(clauses) >= 2:
            summary = "。".join(_trim_sentence(c + "。", 60).rstrip("。")
                                 for c in clauses[:2]) + "。"
            if len(summary) < 95:
                summary += context_sentence(event)
        else:
            summary = f"報道指，{core}。" + context_sentence(event)
    n = len(event.get("sources", []))
    extras = [f"事件共獲{n}個來源報道。" if n > 1 else "讀者可按原文連結查閱詳情。",
              "有關地點、經過及後續跟進，以原文報道為準。"]
    for extra in extras:
        if len(summary) >= 60 or sentence_count(summary) >= 3:
            break
        summary += extra
    if len(summary) < 60:
        summary = summary.replace("見原文連結。", "見原文連結，讀者可按連結查閱完整報道。")
    if len(summary) > 130:
        summary = _trim_sentence(summary.split("。")[0] + "。", 72) + context_sentence(event)
    return summary


def parse_bing_rss(xml_bytes):
    root = ET.fromstring(xml_bytes)
    out = []
    for n in root.findall(".//item"):
        link = n.findtext("link") or ""
        m = re.search(r"[?&]url=([^&]+)", link)
        out.append({"title": fetch.strip_html(n.findtext("title") or ""),
                    "url": urllib.parse.unquote(m.group(1)) if m else link,
                    "description": fetch.strip_html(n.findtext("description") or "")})
    return out


def _bing_queries(title):
    # Bing 新聞對過長完整標題查詢常回傳零結果，短關鍵詞查詢命中率較高；
    # 採用前仍以標題相似度核實，避免配錯報道
    full = re.sub(r"\s+", " ", title or "").strip()
    cleaned = re.sub(r"【[^】]*】|\[[^\]]*\]|[「」『』《》]", "", full).strip()
    first = re.split(r"\s|｜|\|", cleaned)[0]
    tail = re.sub(r"^[^｜|]*[｜|]", "", cleaned).strip()
    out = []
    for q in (cleaned[:22], first, tail[:30], full):
        q = q[:90].strip()
        if len(q) >= 8 and q not in out:
            out.append(q)
    return out


def fetch_bing(event, timeout=7):
    """以標題搜尋 Bing 新聞 RSS；標題相似度足夠才採用，避免配錯報道。"""
    titles = [event.get("title", "")] + [s.get("title", "") for s in event.get("sources", [])]
    tried = set()
    for title in titles[:2]:
      for q in _bing_queries(title):
        if q in tried:
            continue
        tried.add(q)
        url = ("https://www.bing.com/news/search?format=rss&setlang=zh-HK&q="
               + urllib.parse.quote(q))
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                items = parse_bing_rss(r.read())
        except Exception:
            continue
        best = max(items, key=lambda it: D.similarity(it["title"], title), default=None)
        if best and D.similarity(best["title"], title) >= 0.72 and best["description"]:
            return best
        time.sleep(0.2)
    return None


def fetch_article_texts(url, timeout=10):
    if not url:
        return []
    try:
        return fetch.extract_paragraphs(fetch.fetch_url_text(url, timeout))
    except Exception:
        return []


def fetch_body_texts(event, timeout=6):
    """開啟原文抽取段落：直接連結優先，Google News 連結先解碼。"""
    for s in event.get("sources", [])[:2]:
        u = s.get("url", "")
        if not u:
            continue
        target = fetch.decode_google_news(u, timeout) if "news.google.com" in u else u
        texts = fetch_article_texts(target, timeout)
        if texts:
            return texts
    return []


def summarize(event, log=print):
    text = f"標題：{event['title']}\n描述：{event.get('description', '')}\n" + \
           "\n".join(f"其他來源標題：{s.get('title', '')}（{s.get('media', '')}）"
                  for s in event.get("sources", [])[1:6])
    try:
        res = _call_ai(text)
        if res and is_adequate(res.get("summary"), event["title"]):
            res["summary_method"] = "ai"
            return res
    except Exception as e:
        log(f"  [AI摘要失敗，改用規則式] {event['title'][:30]}: {e}")

    desc = (event.get("description") or "").strip()
    if len(desc) > 30 and desc != event["title"].strip():
        summary = select_summary([desc], event)
        if is_adequate(summary, event["title"]):
            return {"summary": summary, "management_note": "資料不足，請參閱原文",
                    "summary_method": "description"}

    bing = fetch_bing(event)
    if bing:
        texts = [bing["description"]]
        summary = select_summary(texts, event)
        if not is_adequate(summary, event["title"]):
            texts += fetch_article_texts(bing["url"])
            summary = select_summary(texts, event)
        if is_adequate(summary, event["title"]):
            return {"summary": summary, "management_note": "資料不足，請參閱原文",
                    "summary_method": "bing"}

    texts = fetch_body_texts(event)
    if texts:
        summary = select_summary(texts, event)
        if is_adequate(summary, event["title"]):
            return {"summary": summary, "management_note": "資料不足，請參閱原文",
                    "summary_method": "body"}

    return {"summary": fallback_summary(event),
            "management_note": "資料不足，請參閱原文",
            "summary_method": "fallback"}
