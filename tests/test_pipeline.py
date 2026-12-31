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


def test_hardware_trivia_excluded_real_mosquito_kept():
    for t in ["世上最貴電蚊拍？網民顯示卡遭蚊子電爆報銷｜揭秘「Bug」的由來",
              "蚊子飛入機箱令主機板短路 GPU報銷"]:
        assert cats(t) == [], t
        assert classify.relevance({"title": t}, RULES) == 0, t
    # 真正香港蚊患／滅蟲報道保留
    assert cats("食環署加強滅蚊 巡查屋苑蚊患黑點")
    assert cats("消委會測試電蚊拍滅蚊效能")


def test_supermarket_rat_high_priority_no_rat_not_high():
    it = classify.classify(
        {"title": "百佳一田超市屢現鼠蹤 市民斥衞生問題嚴重", "description": ""}, RULES)
    assert it["priority"] == "高"
    it = classify.classify(
        {"title": "屯門百佳肉檔現碩鼠搵食 爬上砧板播菌", "description": ""}, RULES)
    assert it["priority"] == "高"
    # 超市無鼠跡不高優先；評論提及超市鼠患仍不高優先
    it = classify.classify(
        {"title": "百佳超市推出新春優惠 市民排隊搶購", "description": ""}, RULES)
    assert it["priority"] != "高"
    it = classify.classify(
        {"title": "正論：超市鼠患屢現卻無人問責｜評論", "description": ""}, RULES)
    assert it["priority"] != "高"


def test_light_rail_high_priority():
    it = classify.classify({"title": "屯門輕鐵現鼠蹤 老鼠沿水渠石隙四竄", "description": ""}, RULES)
    assert it["priority"] == "高"


def test_commentary_not_high_priority_real_market_rat_still_high():
    it = classify.classify(
        {"title": "正論：忽然積極清街市卻對鼠患不作為｜評論｜港澳｜on.cc東網",
         "description": ""}, RULES)
    assert it["priority"] != "高"
    # 主標題用報章版本、來源標題有欄目標記，仍識別為評論
    it = classify.classify(
        {"title": "忽然積極清街市 卻對鼠患不作為", "description": "",
         "sources": [{"title": "正論：忽然積極清街市卻對鼠患不作為｜評論｜港澳｜on.cc東網"}]},
        RULES)
    assert it["priority"] != "高"
    # 真正街市鼠蹤報道維持高優先
    it = classify.classify(
        {"title": "東張西望報料｜天瑞街市老鼠大搖大擺現身 寒流下米奇照出巡惹衞生關注 - 東張+",
         "description": ""}, RULES)
    assert it["priority"] == "高"


def test_market_stall_swarm_scene_dedupe():
    a = {"id": "a", "title": "鼠蹤處處 街市收檔變老鼠食堂",
         "first_seen": "2026-12-26T20:00:48+00:00", "tier": "media", "priority": "高",
         "sources": [{"title": "鼠蹤處處 街市收檔變老鼠食堂",
                      "url": "https://example.com/a", "media": "on.cc東網",
                      "published": "2026-12-26T20:00:48+00:00", "tier": "media"}]}
    b = {"id": "b", "title": "屯門街市外爬菜檔 群鼠恐播大鼠戊肝",
         "first_seen": "2026-12-27T19:51:50+00:00", "tier": "media", "priority": "高",
         "sources": [{"title": "屯門街市外爬菜檔 群鼠恐播大鼠戊肝",
                      "url": "https://example.com/b", "media": "東方日報",
                      "published": "2026-12-27T19:51:50+00:00", "tier": "media"}]}
    events, _, _ = dedupe.merge([], [b, a])
    assert len(events) == 1
    assert events[0]["title"] == b["title"]
    assert len(events[0]["sources"]) == 2
    # 不同街市的真鼠報道不誤併
    c = dict(a, id="c", title="天瑞街市老鼠大搖大擺現身",
             sources=[dict(a["sources"][0], title="天瑞街市老鼠大搖大擺現身",
                           url="https://example.com/c")])
    events, _, _ = dedupe.merge([], [dict(b, sources=list(b["sources"])), c])
    assert len(events) == 2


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


def test_plush_trivia_excluded_real_cockroach_kept():
    for t in ["網上熱話｜DAISO驚見「曱甴家族」 網民爭相入手笑稱心理治療減輕恐懼",
              "結業潮︱火炭AEON $12蚊店結業限時7日全場半價 1公斤裝白米低至$6/蟑螂公仔$10",
              "新推蟑螂毛公仔鎖匙扣 網民搶購"]:
        assert cats(t) == [], t
        assert classify.relevance({"title": t}, RULES) == 0, t
    # 真正蟑螂蟲害報道保留（食環署／檢控／橫行訊號）
    assert cats("食環署巡查食肆發現活蟑螂 提檢控")
    assert cats("網上熱話｜食肆驚見曱甴橫行 食環署到場檢控")
