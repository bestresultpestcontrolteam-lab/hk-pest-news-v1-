from pipeline import summarize as S


EVENT = {"title": "屯門街市外爬菜檔 群鼠恐播大鼠戊肝", "districts": ["屯門"],
         "categories": ["鼠患"],
         "sources": [{"media": "東方日報", "title": "屯門街市外爬菜檔 群鼠恐播大鼠戊肝",
                      "url": "https://example.com/a"}]}


def test_select_summary_two_to_three_sentences():
    texts = ["本港鼠患問題持續困擾社區，食物安全及環境衞生再響警鐘。"
             "昨日網上流傳影片顯示，位於屯門一個街市外的菜檔於關門後，至少4隻大肥鼠在濕滑地面穿梭覓食。"
             "不少市民擔心鼠輩污染待售食材，增加感染大鼠戊型肝炎風險，促請食環署加強滅鼠。"
             "相關新聞：訂閱電子報，版權所有，不得轉載。"]
    summary = S.select_summary(texts, EVENT)
    assert S.is_adequate(summary, EVENT["title"]), summary
    assert "訂閱" not in summary and "版權" not in summary
    assert "屯門" in summary


def test_select_summary_single_sentence_gets_context():
    summary = S.select_summary(
        ["食環署在柴灣展開滅鼠排查，巡查55間食物業處所並提出16宗檢控。"], EVENT)
    assert S.is_adequate(summary, EVENT["title"]), summary
    assert S.sentence_count(summary) >= 2


def test_long_sentence_trimmed_not_half_sentence():
    long = "食環署" + "聯同多個部門在區內多個衛生黑點展開大規模巡查及滅鼠行動，" * 4 + "並提出多宗檢控。"
    summary = S.select_summary([long], EVENT)
    assert S.is_adequate(summary, EVENT["title"]), summary
    assert not summary.endswith("…")


def test_fallback_summary_adequate_and_not_title():
    event = {"title": "沙田區議員吳啟泰街站推滅蚊行動 訂製姓名貼紙兼登記流感疫苗",
             "districts": ["沙田"], "categories": ["蚊患及病媒疾病"],
             "sources": [{"media": "BP大平台", "title": "x", "url": "https://example.com/b"}]}
    summary = S.fallback_summary(event)
    assert S.is_adequate(summary, event["title"]), summary
    assert summary != event["title"]


def test_parse_bing_rss_extracts_original_url():
    xml = """<rss><channel><item><title>屯門街市外爬菜檔 群鼠恐播大鼠戊肝</title>
    <link>http://www.bing.com/news/apiclick.aspx?ref=FexRss&amp;url=https%3a%2f%2forientaldaily.on.cc%2fcontent%2fx&amp;c=1</link>
    <description>至少4隻大肥鼠在濕滑地面穿梭覓食，市民擔心感染大鼠戊型肝炎。</description>
    </item></channel></rss>""".encode()
    items = S.parse_bing_rss(xml)
    assert items[0]["url"] == "https://orientaldaily.on.cc/content/x"
    assert "大肥鼠" in items[0]["description"]


def test_inadequate_summaries_rejected():
    for s in ["", "共 2 個來源報道", EVENT["title"], "只有一句。", "太短。太短。"]:
        assert not S.is_adequate(s, EVENT["title"]), s
