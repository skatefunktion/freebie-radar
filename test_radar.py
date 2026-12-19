from datetime import date

from radar import (DEMO_LOG, Offer, classify_offer, evaluate, load_log,
                   normalize_url, winner_checks_due)

TODAY = date(2026, 12, 15)
LOG = load_log(DEMO_LOG)


def test_tracking_params_dedupe():
    assert normalize_url("https://www.example.com/a/?utm_source=x&igsh=1") \
        == normalize_url("https://example.com/a")


def test_duplicate_by_link_and_title():
    offers = [
        Offer("다른 제목", "https://example.com/hotel-winter?utm_medium=sns",
              "@demo", date(2026, 12, 20)),
        Offer("연말 기프트카드!", "https://example.com/other",
              "@demo", date(2026, 12, 20)),
        Offer("연말 기프트카드", "https://example.com/other",
              "@second-account", date(2026, 12, 20)),
    ]
    statuses = [v.status for v in evaluate(offers, LOG, TODAY)]
    assert statuses.count("duplicate") == 2
    assert statuses.count("enter") == 1  # same event, other account = new


def test_queue_sorted_by_urgency_then_value():
    offers = [
        Offer("먼 마감 큰 경품", "https://example.com/far", "@demo",
              date(2026, 12, 25), value_usd=500),
        Offer("오늘 마감", "https://example.com/today", "@demo",
              date(2026, 12, 15), value_usd=10),
        Offer("지난 마감", "https://example.com/past", "@demo",
              date(2026, 12, 14), value_usd=999),
    ]
    verdicts = evaluate(offers, LOG, TODAY)
    assert [v.offer.title for v in verdicts] == \
        ["오늘 마감", "먼 마감 큰 경품", "지난 마감"]
    assert verdicts[-1].status == "expired"


def test_winner_checks_due():
    due = winner_checks_due(LOG, TODAY)
    assert [r["이벤트명"] for r in due] == ["겨울 호텔 숙박권"]


def test_classify_stub():
    out = classify_offer("무료 크레딧 $25, 마감 2026-12-21")
    assert out == {"deadline": "2026-12-21", "kind": "free_credit",
                   "source": "keyword-stub"}


def test_normalize_url_query_order_and_uppercase_tracking():
    assert normalize_url("https://example.com/a?b=2&a=1") \
        == normalize_url("https://example.com/a?a=1&b=2#section")
    assert normalize_url("https://EXAMPLE.com/a/?UTM_SOURCE=x&FBCLID=1") \
        == normalize_url("https://example.com/a")
    assert normalize_url("") == ""
    assert normalize_url(None) == ""  # malformed / short CSV rows


def test_empty_link_and_title_are_not_duplicates():
    log = [{"계정": "@demo", "링크": "   ", "이벤트명": "!!!"}]
    offers = [
        Offer("!!!", "", "@demo", date(2026, 12, 20)),
        Offer("새 이벤트", "https://example.com/new", "@demo",
              date(2026, 12, 20)),
    ]
    statuses = [v.status for v in evaluate(offers, log, TODAY)]
    assert statuses.count("enter") == 2
    assert statuses.count("duplicate") == 0


def test_intra_batch_duplicates():
    offers = [
        Offer("이벤트 A", "https://example.com/a", "@demo",
              date(2026, 12, 20)),
        Offer("다른 제목", "https://example.com/a?utm_source=x", "@demo",
              date(2026, 12, 20)),  # same link+account as first
        Offer("이벤트 A!", "https://example.com/other", "@demo",
              date(2026, 12, 20)),  # same title+account as first
        Offer("이벤트 A", "https://example.com/a", "@other",
              date(2026, 12, 20)),  # same event, other account = new
    ]
    verdicts = evaluate(offers, [], TODAY)
    statuses = [v.status for v in verdicts]
    assert statuses.count("enter") == 2
    assert statuses.count("duplicate") == 2
    assert {v.offer.title for v in verdicts if v.status == "duplicate"} \
        == {"다른 제목", "이벤트 A!"}


def test_account_at_sign_and_case_normalized():
    offers = [
        Offer("다른 제목", "https://example.com/hotel-winter", "demo",
              date(2026, 12, 20)),  # log account is "@demo"
        Offer("겨울 호텔 숙박권!", "https://example.com/elsewhere", "@DEMO ",
              date(2026, 12, 20)),
    ]
    statuses = [v.status for v in evaluate(offers, LOG, TODAY)]
    assert statuses.count("duplicate") == 2


def test_classify_invalid_dates_do_not_crash():
    assert classify_offer("마감 2026-13-40")["deadline"] is None
    assert classify_offer("2026-02-30 이벤트")["deadline"] is None
    # junk date first, real deadline second: first *valid* date wins
    assert classify_offer("잘못된 2026-13-40, 진짜 마감 2026-12-21")["deadline"] \
        == "2026-12-21"


def test_classify_korean_date_survey_and_spaced_dollar():
    assert classify_offer("마감 2026년 12월 21일")["deadline"] == "2026-12-21"
    assert classify_offer("설문조사에 참여하세요")["kind"] == "survey"
    assert classify_offer("무료 $ 25")["kind"] == "free_credit"
    assert classify_offer(None) == {"deadline": None, "kind": "giveaway",
                                    "source": "keyword-stub"}


def test_load_log_bom_padded_headers_and_short_rows():
    assert load_log("") == []
    text = (chr(0xFEFF) + "이벤트명, 링크,계정,발표일,결과\n"
            "겨울 호텔 숙박권,https://example.com/hotel, @demo ,2026-12-15,미확인\n"
            "짧은 행\n"
            ",,,,\n")
    rows = load_log(text)
    assert len(rows) == 2  # fully blank row dropped, short row kept
    assert rows[0]["이벤트명"] == "겨울 호텔 숙박권"
    assert rows[0]["링크"].startswith("https://")
    assert rows[1]["계정"] is None  # short row padded with None
    assert [r["이벤트명"] for r in winner_checks_due(rows, TODAY)] \
        == ["겨울 호텔 숙박권"]
    # BOM'd / padded headers still drive title dedupe end to end
    v = evaluate([Offer("겨울 호텔 숙박권", "https://example.com/other",
                         "@demo", date(2026, 12, 20))], rows, TODAY)
    assert v[0].status == "duplicate"


def test_winner_checks_due_date_formats_and_junk():
    rows = [
        {"이벤트명": "슬래시", "발표일": "2026/12/15", "결과": "미확인"},
        {"이벤트명": "점", "발표일": "2026.12.14", "결과": ""},
        {"이벤트명": "자리수 부족", "발표일": "2026-12-9", "결과": " 미확인 "},
        {"이벤트명": "미래", "발표일": "2026/12/16", "결과": "미확인"},
        {"이벤트명": "확인됨", "발표일": "2026-12-10", "결과": "당첨"},
        {"이벤트명": "잘못된 날짜", "발표일": "2026-13-01", "결과": "미확인"},
        {"이벤트명": "날짜 없음", "발표일": "", "결과": "미확인"},
        {"이벤트명": "발표일 없음", "결과": "미확인"},
    ]
    assert [r["이벤트명"] for r in winner_checks_due(rows, TODAY)] \
        == ["슬래시", "점", "자리수 부족"]


def test_negative_value_does_not_penalize_score():
    v = evaluate([Offer("오늘 마감", "https://example.com/today", "@demo",
                         TODAY, value_usd=-100)], [], TODAY)
    assert v[0].status == "enter"
    assert v[0].score == 100.0  # urgency only; negative value clamped to 0


def test_missing_deadline_does_not_crash():
    # classify_offer() returns deadline=None when no date is found; such an
    # offer must queue (score 0, sorted last among enters), not crash.
    offers = [
        Offer("마감일 모름", "https://example.com/unknown", "@demo", None),
        Offer("오늘 마감", "https://example.com/today", "@demo", TODAY),
    ]
    verdicts = evaluate(offers, [], TODAY)
    assert [v.offer.title for v in verdicts] == ["오늘 마감", "마감일 모름"]
    assert verdicts[-1].status == "enter"
    assert verdicts[-1].score == 0.0


def test_expired_takes_precedence_over_duplicate():
    offers = [Offer("겨울 호텔 숙박권", "https://example.com/hotel-winter",
                    "@demo", date(2026, 12, 14))]
    v = evaluate(offers, LOG, TODAY)
    assert v[0].status == "expired"
