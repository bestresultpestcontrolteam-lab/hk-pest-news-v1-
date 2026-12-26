import json
from pathlib import Path
from pipeline import dedupe, classify
from pipeline.run import make_media_filter

ROOT = Path(__file__).resolve().parent.parent
RULES = json.loads((ROOT / "config/rules.json").read_text(encoding="utf-8"))


def cats(t):
    return classify.classify({"title": t, "description": ""}, RULES)["categories"]


def test_similarity():
    assert dedupe.similarity("食環署深水埗展開滅鼠行動 巡查食肆後巷", "食環署深水埗展開滅鼠行動　巡查食肆後巷") > 0.9
    assert dedupe.similarity("沙田屋苑住戶投訴木蝨", "衞生防護中心呼籲市民防蚊") < 0.3


def test_non_pest_removed():
    for t in ["政府公布財政預算案", "立法會討論AI發展", "米老鼠樂園新設施", "新款噴霧髮膠評測", "菜心驗出農藥殘留"]:
        assert cats(t) == [], t
        assert classify.relevance({"title": t}, RULES) == 0, t


def test_pest_with_context():
    assert cats("食環署展開滅鼠行動 檢控食肆") == ["鼠患", "政府政策及執法"]
    assert cats("AI 監察鼠患 試驗計劃") == ["鼠患", "技術及藥劑"]


def test_pest_product_kept():
    assert cats("新款殺蟲劑噴霧評測") == ["技術及藥劑"]
    assert cats("消委會測試蚊怕水") == ["技術及藥劑"]


def test_no_other_category():
    assert "其他蟲害" not in cats("沙田屋苑木蝨")


def test_media_filter():
    ok = make_media_filter(RULES)
    assert not ok("openPR.com") and not ok("UHK 港生活")
    assert ok("明報新聞網") and ok("星島頭條")


def test_topic_fallback():
    it = {"title": "九龍城街市環境惡劣 居民不滿", "description": "", "topic": "鼠患"}
    assert classify.relevance(it, RULES) >= RULES["min_relevance_score"]
    assert classify.classify(it, RULES)["categories"][0] == "鼠患"
    # 冇 topic 嘅一般新聞仍然剔除
    assert classify.relevance({"title": "九龍城街市環境惡劣 居民不滿"}, RULES) == 0


def test_metaphor_theft_and_disney_excluded_real_rat_kept():
    for t in ["飛越南遇機艙老鼠 港女直擊鄰座男摷袋盜竊",
              "港人飛越南直擊飛機老鼠盜竊",
              "米奇老鼠踩入七欖 香港迪士尼與欖球總會首度聯手"]:
        assert cats(t) == [], t
        assert classify.relevance({"title": t}, RULES) == 0, t
    # 「米奇」作真鼠俗稱保留
    assert "鼠患" in cats("東涌冰室米奇陪食飯 老鼠直闖座位旁")


def test_light_rail_high_priority():
    it = classify.classify({"title": "屯門輕鐵現鼠蹤 老鼠沿水渠石隙四竄", "description": ""}, RULES)
    assert it["priority"] == "高"


def test_hkust_maxim_scene_dedupe_prefers_correct_fine():
    a = {"id": "a", "title": "美心科大飯堂湯內含蟑螂 判罰5千元及須繳交化驗費",
         "first_seen": "2026-12-22T10:10:22+00:00", "tier": "media", "priority": "低",
         "sources": [{"title": "美心科大飯堂湯內含蟑螂 判罰5千元及須繳交化驗費",
                      "url": "https://example.com/a", "media": "on.cc東網",
                      "published": "2026-12-22T10:10:22+00:00", "tier": "media"}]}
    b = {"id": "b", "title": "科大美心飯堂中湯內發現蟑螂殘肢 認罪判罰3000元兼賠化驗費",
         "first_seen": "2026-12-22T09:21:24+00:00", "tier": "media", "priority": "低",
         "sources": [{"title": "科大美心飯堂中湯內發現蟑螂殘肢 認罪判罰3000元兼賠化驗費",
                      "url": "https://example.com/b", "media": "星島頭條",
                      "published": "2026-12-22T09:21:24+00:00", "tier": "media"}]}
    events, _, _ = dedupe.merge([], [a, b])
    assert len(events) == 1
    assert "3000" in events[0]["title"] and "5千" not in events[0]["title"]
    assert len(events[0]["sources"]) == 2
