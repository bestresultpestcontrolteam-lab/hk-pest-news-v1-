"""相關度過濾及分類：標題或描述必須出現蟲害／滅蟲字眼，否則一律剔除。"""
import re


def _hits(text, words):
    t = text.lower()
    return [w for w in words if w.lower() in t]


def pest_hits(text, rules):
    return {cat: n for cat, words in rules["pest_categories"].items() if (n := len(_hits(text, words)))}


def tech_hits(text, rules):
    return _hits(text, rules.get("pest_tech_keywords", []))


# 比喻盜竊／卡通人物：短語內的「老鼠」不是真鼠證據，不得繞過排除
METAPHOR_EXCLUDE = ["機艙老鼠", "飛機老鼠", "航班老鼠", "米奇老鼠"]
DISNEY_ACTIVITY = ["米奇", "七欖", "聯手", "合作", "巡遊", "表演", "活動", "登場", "踩入"]
# 本港公共交通模式（過濾靠鼠患字眼觸發，分類／優先級共用此清單）
TRANSPORT = ["港鐵", "輕鐵", "車廂", "巴士", "九巴", "城巴", "龍運", "小巴", "專線小巴",
             "電車", "叮叮", "渡輪", "街渡", "纜車", "的士", "港鐵站", "輕鐵站", "巴士站",
             "車站", "月台", "碼頭", "MTR", "Light Rail", "tram", "ferry", "minibus"]


# 評論／社論報道類型：以欄目形式識別（非單一標題字串）。
# 評論並非具體鼠蹤／排查事件，不列高優先、不上地圖（正文地名不作定位）。
COMMENTARY_PATTERNS = [
    r"[｜|]\s*(評論|社論|時評)\s*([｜|]|$)",
    r"^\s*(正論|社論|評論|時評|筆下風雲|功夫茶|龍門陣|產評|世界視線|神州縱橫)\s*[：:｜|]",
    r"(東方日報正論|正論專欄|社論專欄)",
]


def is_commentary(item):
    """item 可為標題字串或事件 dict；合併事件同時檢查來源標題，
    因主標題可能採用無欄目標記的報章版本。"""
    if isinstance(item, dict):
        titles = [item.get("title", "")] + [s.get("title", "") for s in item.get("sources", [])]
    else:
        titles = [item or ""]
    return any(re.search(pat, t or "") for t in titles for pat in COMMENTARY_PATTERNS)


# 電腦硬件損壞趣聞：硬件字眼與蚊／短路／報銷等同現，屬科技趣聞而非蟲害報道；
# 真正蟲害／滅蟲報道（蚊患、滅蚊、鼠患、食環署行動等）不誤殺
HARDWARE = ["顯示卡", "顯卡", "GPU", "主機板", "主板", "處理器", "CPU",
            "記憶體", "RAM", "硬碟", "SSD", "電源供應器", "電腦硬件"]
HARDWARE_DAMAGE = ["蚊", "短路", "電爆", "報銷", "燒毀", "損壞", "故障", "維修", "bug"]
GENUINE_PEST = ["蚊患", "滅蚊", "蟲患", "蟲害", "鼠患", "老鼠", "蟑螂", "曱甴",
                "登革熱", "基孔肯雅", "食環署", "衞生署", "衛生署", "滅蟲", "除害"]


def is_hardware_trivia(text):
    return bool(_hits(text, HARDWARE) and _hits(text, HARDWARE_DAMAGE)
                and not _hits(text, GENUINE_PEST))


# 公仔／產品趣聞：蟲名公仔、鎖匙扣等產品報道並非蟲害個案；
# 標題無產品字眼時，網上熱話＋入手／笑稱等購買趣聞訊號同樣屬此類。
# 真蟲害訊號（食環署、檢控、橫行、活蟲等）同現時不誤殺
PLUSH_PRODUCT = ["公仔", "毛公仔", "鎖匙扣", "鑰匙扣", "匙扣", "玩偶",
                 "絨毛玩具", "毛絨玩具", "吊飾", "盲盒", "扭蛋", "周邊商品"]
PLUSH_PEST = ["蟑螂", "曱甴", "老鼠", "蜘蛛", "螞蟻", "白蟻", "木蝨", "臭蟲", "蚊子"]
PLUSH_FUN = ["爭相入手", "入手", "搶購", "熱賣", "開箱", "笑稱", "減輕恐懼",
             "心理治療", "療癒", "可愛"]
PLUSH_GENUINE = ["食環署", "檢控", "橫行", "活蟑螂", "活曱甴", "蟲患", "鼠患",
                 "現蹤", "衞生問題", "衛生問題", "消除蟲鼠", "滅蟲", "除害"]


def is_plush_trivia(text):
    if _hits(text, PLUSH_GENUINE):
        return False
    if _hits(text, PLUSH_PRODUCT) and _hits(text, PLUSH_PEST):
        return True
    return bool(_hits(text, ["網上熱話", "熱話"]) and _hits(text, PLUSH_PEST)
                and _hits(text, PLUSH_FUN))


# 多店舊案匯總：標題同時提及兩間或以上超市連鎖，或「屢現／屢揭」＋超市，
# 並非單一地點新事件，不上地圖（避免把匯總當成其中一店的新事件）
SUPERMARKET_CHAINS = ["百佳", "惠康", "一田", "華潤萬家", "大昌食品", "U購", "759阿信屋"]


def is_supermarket_roundup(item):
    title = item.get("title", "") if isinstance(item, dict) else (item or "")
    chains = _hits(title, SUPERMARKET_CHAINS)
    if len(chains) >= 2 and _hits(title, ["鼠", "蟑螂", "曱甴"]):
        return True
    return bool(re.search(r"(屢現|屢揭|屢爆)", title)
                and _hits(title, ["超市", "超級市場"] + SUPERMARKET_CHAINS))


def _excluded(text, rules):
    if _hits(text, METAPHOR_EXCLUDE):
        return True
    if is_hardware_trivia(text):
        return True
    if is_plush_trivia(text):
        return True
    # 迪士尼人物／合作活動報道排除；樂園內真鼠報道（無人物活動字眼）不誤殺
    if "迪士尼" in text and _hits(text, DISNEY_ACTIVITY):
        return True
    hits = _hits(text, rules["exclude_keywords"])
    # 「米奇」作老鼠俗稱時（標題同時有老鼠／鼠患／鼠蹤）不排除
    if hits == ["米奇"] and _hits(text, ["老鼠", "鼠患", "鼠蹤"]):
        return False
    return bool(hits)


def relevance(item, rules):
    title, desc = item["title"], item.get("description", "")
    text = title + " " + desc
    if _excluded(text, rules):
        return 0
    if not (pest_hits(text, rules) or tech_hits(text, rules)):
        return 0
    score = 3 * len(_hits(title, rules["core_keywords"])) + len(_hits(desc, rules["core_keywords"]))
    if _hits(text, rules["districts"]) or "香港" in text or "Hong Kong" in text:
        score += 2
    if item.get("tier") == "official":
        score += 1
    return score


def classify(item, rules):
    text = item["title"] + " " + item.get("description", "")
    excluded = _excluded(text, rules)
    pests = {} if excluded else pest_hits(text, rules)
    cats = [c for c, _ in sorted(pests.items(), key=lambda x: -x[1])]
    if not cats and not excluded and tech_hits(text, rules):
        cats = ["技術及藥劑"]
    if cats:
        cats += [c for c, words in rules["context_categories"].items() if _hits(text, words)]
    item["categories"] = list(dict.fromkeys(cats))
    item["districts"] = [d for d, al in rules.get("district_map", {}).items() if _hits(text, al)] or _hits(text, rules["districts"])
    high = _hits(text, rules["high_priority_keywords"])
    # 場所字眼（商場、學校等）本身不構成高優先，須標題同時出現蟲鼠跡象
    venue = {"商場","廣場","食肆","酒樓","街市","熟食","屋苑","學校","醫院",
             "超市","超級市場","百佳","惠康","一田"}
    if high and all(w in venue for w in high) and not _hits(item["title"], ["老鼠","鼠蹤","鼠患","鼠屍","碩鼠","巨鼠","活鼠","死鼠","鼠群","群鼠","現鼠","蟑螂","曱甴","蚊患","蟲患","白蟻","登革熱","基孔肯雅"]):
        high = []
    # 立法會質詢類不列高優先（Lau 指示）
    if "立法會" in item["title"] and _hits(item["title"], ["鼠"]):
        high = []
    # 公共交通工具現鼠蹤列高優先
    if _hits(item["title"], TRANSPORT) and _hits(item["title"], ["老鼠","鼠蹤","鼠患","鼠屍","死鼠","活鼠","鼠群","群鼠","現鼠"]):
        high = high or ["公共交通工具現鼠蹤"]
    # 純海外登革熱不列高優先（香港／外地傳入個案維持）
    if "登革熱" in text and not _hits(text, ["香港","本港","本地","外地傳入","傳入","輸入","衞生署","衞生防護中心","食環署"]):
        high = [w for w in high if w not in ("登革熱","本地個案","基孔肯雅熱")]
    # 演習、會議、指數回落不列高優先
    if _hits(item["title"], ["演習","聯席會議"]) or ("指數" in item["title"] and _hits(item["title"], ["回落","下降"])):
        high = []
    # 評論／社論不列高優先（場所字眼＋鼠患字眼同現亦不例外）
    if is_commentary(item):
        high = []
    med = _hits(text, rules["medium_priority_keywords"])
    if high:
        item["priority"], item["priority_reason"] = "高", "、".join(high[:3])
    elif med:
        item["priority"], item["priority_reason"] = "中", "、".join(med[:3])
    else:
        item["priority"], item["priority_reason"] = "低", "一般資訊"
    return item
