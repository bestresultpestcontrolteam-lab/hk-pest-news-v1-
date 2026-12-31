import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from pipeline import mapdata

ROOT = Path(__file__).resolve().parent.parent
MALLS = json.loads((ROOT / "config/malls.json").read_text(encoding="utf-8"))["malls"]


def item(title, summary="", days_ago=0):
    d = datetime.now(timezone.utc) - timedelta(days=days_ago)
    return {"id": title, "title": title, "summary": summary, "first_seen": d.isoformat(),
            "status": "published", "sources": [{"media": "測試媒體", "url": "https://example.com", "title": title}]}


def test_mall_name_match_sighting():
    e = mapdata.to_map_entries([item("奧海城食肆發現老鼠")], MALLS)
    assert len(e) == 3 and all(x["type"] == "sighting" for x in e)


def test_nearby_street_match_inspection():
    e = mapdata.to_map_entries([item("食環署巡查櫻桃街公園鼠患")], MALLS)
    assert e and all(x["type"] == "inspection" for x in e)


def test_broad_area_word_no_match():
    assert mapdata.to_map_entries([item("尖沙咀食肆發現老鼠")], MALLS) == []
    assert mapdata.to_map_entries([item("屯門超市發現老鼠")], MALLS) == []


def test_non_rat_no_match():
    assert mapdata.to_map_entries([item("奧海城蚊患嚴重")], MALLS) == []


def test_prune_over_one_year():
    now = datetime.now(timezone.utc)
    entries = [{"key": "a", "date": (now - timedelta(days=364)).isoformat()},
               {"key": "b", "date": (now - timedelta(days=366)).isoformat()}]
    assert [e["key"] for e in mapdata.prune(entries, now, 365)] == ["a"]


def test_eleven_malls():
    assert len(MALLS) == 11


def test_duplicate_reports_count_once():
    items = [item("櫻桃街公園爆鼠患 老鼠亂竄"), item("大角咀櫻桃街公園現鼠患 食環署巡查")]
    e = mapdata.merge_duplicates(mapdata.to_map_entries(items, MALLS))
    oc1 = [x for x in e if x["mall_id"] == "olympian-city-1"]
    assert len(oc1) == 1 and oc1[0]["report_count"] == 2


def test_hk_location_longest_keyword():
    locations, non_hk = mapdata.load_locations()
    assert len(locations) >= 80
    e, st = mapdata.to_hk_entries([item("食環署於柴灣新翠商場食肆採取防治鼠患措施")], locations, non_hk)
    assert len(e) == 1 and e[0]["location_name"] == "新翠商場" and e[0]["type"] == "inspection"


def test_hk_non_hk_and_unlocated_skipped():
    locations, non_hk = mapdata.load_locations()
    e, st = mapdata.to_hk_entries([item("東莞老鼠偷零食")], locations, non_hk, body_checked=set())
    assert e == [] and st["non_hk"] == 1


def test_hk_body_location(monkeypatch=None):
    locations, non_hk = mapdata.load_locations()
    orig = mapdata.fetch_body_text
    mapdata.fetch_body_text = lambda it: "事發於旺角一間食肆，食環署到場巡查鼠患。"
    try:
        e, st = mapdata.to_hk_entries([item("食肆驚現老鼠 食環署巡查")], locations, non_hk)
    finally:
        mapdata.fetch_body_text = orig
    assert len(e) == 1 and e[0]["location_name"] == "旺角" and e[0]["located_via"] == "body"


def test_metaphor_and_strategy_off_map_real_rat_on_map():
    assert mapdata.classify_type(item("港人飛越南直擊飛機老鼠盜竊")) is None
    assert mapdata.classify_type(item("米奇老鼠踩入七欖 香港迪士尼與欖球總會首度聯手")) is None
    assert mapdata.classify_type(item("謝展寰：採取策略性滅鼠措施目標年底前鼠患黑點減六成")) is None
    assert mapdata.classify_type(item("東涌冰室米奇陪食飯 老鼠直闖座位旁")) == "sighting"


def test_commentary_off_map_real_market_rat_on_map():
    assert mapdata.classify_type(
        item("正論：忽然積極清街市卻對鼠患不作為｜評論｜港澳｜on.cc東網")) is None
    assert mapdata.classify_type(
        item("東張西望報料｜天瑞街市老鼠大搖大擺現身 寒流下米奇照出巡惹衞生關注 - 東張+")) == "sighting"


def test_supermarket_roundup_off_map_single_store_on_map():
    # 多店匯總（兩間連鎖＋屢現）不上地圖，避免標作其中一店的新事件
    assert mapdata.classify_type(
        item("百佳一田超市屢現鼠蹤 市民斥衞生問題嚴重")) is None
    # 單一超市具體鼠蹤仍上地圖
    assert mapdata.classify_type(
        item("新蒲崗一田超市發現老鼠穿梭蔬菜貨架")) == "sighting"


def test_title_location_beats_body_and_victoria_park():
    locations, non_hk = mapdata.load_locations()
    e, _ = mapdata.to_hk_entries(
        [item("康文署維園展開綜合防治鼠患 邀食環署聯合視察")], locations, non_hk)
    assert len(e) == 1 and e[0]["location_name"] == "維多利亞公園" and e[0]["type"] == "inspection"


def test_kam_on_court_inspection_marker():
    locations, non_hk = mapdata.load_locations()
    e, _ = mapdata.to_hk_entries(
        [item("李貞儀聯同食環署視察錦鞍苑鼠患 提三項改善建議")], locations, non_hk)
    assert len(e) == 1 and e[0]["location_name"] == "錦鞍苑" and e[0]["type"] == "inspection"


def test_cross_word_polyu_not_matched_real_polyu_on_map():
    locations, non_hk = mapdata.load_locations()
    # 「處理大隴街」跨字「理大」不配對理大，改標大角咀（大隴街）
    e, _ = mapdata.to_hk_entries(
        [item("郭芙蓉回顧2026年滅蚊滅鼠工作 促跨部門處理大隴街鼠患")], locations, non_hk)
    assert len(e) == 1 and e[0]["location_name"] == "大角咀"
    assert e[0]["matched_keyword"] == "大隴街"
    # 真理大個案仍上圖
    for t in ["理大校園餐廳驚現鼠蹤 老鼠橫行陪食",
              "東張西望跟進｜理大飯堂再有「米奇」陪食飯 學生食到尾先知有老鼠"]:
        e, _ = mapdata.to_hk_entries([item(t)], locations, non_hk)
        assert len(e) == 1 and e[0]["location_name"] == "理大", t
