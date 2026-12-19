"""Freebie Radar core logic (NERDCONF Merry Shipmas, 2026-12-15 prototype).

Pipeline: candidate giveaways/free-credit offers in
  -> dedupe against the shared entry log and within the batch
     (link+account, title+account)
  -> score by deadline urgency and prize value
  -> sorted action queue + winner checks that are due

Pure standard library, no personal data: the demo log below is fictional.
The Agentverse wrapper and the Nebius Token Factory classifier plug into
`evaluate()` / `classify_offer()` without changing this core.
"""
import csv
import io
import re
from dataclasses import dataclass, field
from datetime import date
from typing import Optional
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

TRACKING_PARAMS = {"igsh", "igshid", "fbclid", "gclid", "ref", "source"}


def normalize_url(url: str) -> str:
    """Canonical form so the same post shared with tracking junk dedupes."""
    p = urlparse((url or "").strip())
    host = p.netloc.lower().removeprefix("www.")
    path = re.sub(r"/+$", "", p.path)
    # Tracking params are matched case-insensitively (UTM_SOURCE, FBCLID, ...)
    # and the survivors are sorted: ?a=1&b=2 and ?b=2&a=1 are the same post.
    kept = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True)
            if not k.lower().startswith("utm_")
            and k.lower() not in TRACKING_PARAMS]
    query = urlencode(sorted(kept))
    return urlunparse(("", host, path, "", query, ""))


def normalize_title(title: str) -> str:
    return re.sub(r"[\s\W_]+", "", (title or "").lower())


def _norm_account(account: str) -> str:
    return (account or "").strip().lower().lstrip("@")


@dataclass
class Offer:
    title: str
    url: str
    account: str            # account that would enter
    deadline: date
    prize: str = ""
    value_usd: float = 0.0  # rough prize/credit value for ranking
    announcement: Optional[date] = None
    kind: str = "giveaway"  # giveaway | free_credit | survey


@dataclass
class Verdict:
    offer: Offer
    status: str             # enter | duplicate | expired
    score: float = 0.0
    reason: str = ""


def load_log(csv_text: str) -> list[dict]:
    """Parse the shared entry log (응모공유로그.csv column layout).

    Excel exports may carry a UTF-8 BOM and padded headers, and short rows
    come back with None values; normalize the keys so " 이벤트명" or a BOM'd
    first column still matches, and drop fully blank rows. Extra columns
    (DictReader's None key) have no header name, so they are discarded.
    """
    rows = []
    for r in csv.DictReader(io.StringIO(csv_text or "")):
        clean = {}
        for k, v in r.items():
            if k is None:
                continue
            clean[k.strip().lstrip(chr(0xFEFF)).strip()] = v
        if any((v or "").strip() for v in clean.values()):
            rows.append(clean)
    return rows


def _log_keys(rows: list[dict]) -> tuple[set, set]:
    by_link, by_title = set(), set()
    for r in rows:
        account = _norm_account(r.get("계정"))
        # Empty/whitespace link or title normalize to "" — indexing those
        # would false-match every other empty offer from the same account.
        link = normalize_url(r.get("링크"))
        if link:
            by_link.add((link, account))
        title = normalize_title(r.get("이벤트명"))
        if title:
            by_title.add((title, account))
    return by_link, by_title


def score(offer: Offer, today: date) -> float:
    """Urgency dominates; value breaks ties. Expired offers score 0."""
    if offer.deadline is None:  # classify_offer() may not find a date
        return 0.0
    days_left = (offer.deadline - today).days
    if days_left < 0:
        return 0.0
    urgency = 100.0 / (days_left + 1)          # due today = 100, +6d ≈ 14
    # $500+ caps at 50; a negative/None value means "unknown", not a penalty.
    value = min(max(offer.value_usd or 0.0, 0.0), 500.0) / 10.0
    return round(urgency + value, 2)


def evaluate(offers: list[Offer], log_rows: list[dict],
             today: date) -> list[Verdict]:
    by_link, by_title = _log_keys(log_rows)
    # Also dedupe within the batch itself: the same candidate arriving twice
    # (e.g. shared by two sources) must not queue two "enter" actions.
    seen_link, seen_title = set(), set()
    verdicts = []
    for o in offers:
        account = _norm_account(o.account)
        link = normalize_url(o.url)
        title = normalize_title(o.title)
        if o.deadline is not None and o.deadline < today:
            verdicts.append(Verdict(o, "expired", 0.0,
                                    f"deadline {o.deadline} already passed"))
        elif link and (link, account) in by_link:
            verdicts.append(Verdict(o, "duplicate", 0.0,
                                    "same link+account already in shared log"))
        elif title and (title, account) in by_title:
            verdicts.append(Verdict(o, "duplicate", 0.0,
                                    "same event+account already in shared log"))
        elif link and (link, account) in seen_link:
            verdicts.append(Verdict(o, "duplicate", 0.0,
                                    "same link+account earlier in this batch"))
        elif title and (title, account) in seen_title:
            verdicts.append(Verdict(o, "duplicate", 0.0,
                                    "same event+account earlier in this batch"))
        else:
            verdicts.append(Verdict(o, "enter", score(o, today),
                                    "not in log; safe to enter"))
            if link:
                seen_link.add((link, account))
            if title:
                seen_title.add((title, account))
    # Action queue first (highest score), then duplicates/expired for audit.
    order = {"enter": 0, "duplicate": 1, "expired": 2}
    return sorted(verdicts, key=lambda v: (order[v.status], -v.score,
                                           v.offer.deadline or date.max))


def winner_checks_due(log_rows: list[dict], today: date) -> list[dict]:
    """Entered rows whose announcement date arrived with no result yet."""
    due = []
    for r in log_rows:
        announced = str(r.get("발표일") or "").strip()
        result = str(r.get("결과") or "").strip()
        if not announced or result not in ("", "미확인"):
            continue
        # Excel locales write 2026/12/15 or 2026.12.15, and not always
        # zero-padded; date.fromisoformat(announced[:10]) rejects all of
        # those and would silently drop the row. Invalid dates skip too.
        m = re.search(r"(\d{4})[-./](\d{1,2})[-./](\d{1,2})", announced)
        if not m:
            continue
        try:
            when = date(int(m[1]), int(m[2]), int(m[3]))
        except ValueError:
            continue
        if when <= today:
            due.append(r)
    return due


def classify_offer(text: str) -> dict:
    """Placeholder for the Nebius Token Factory classifier.

    Returns the fields an LLM extraction would fill (title, deadline,
    prize, entry method). Keyword version keeps the demo runnable
    offline; swap the body for a Token Factory call if a direct
    account is opened (Builder application rejected 2026-12-15) —
    the return shape stays the same.
    """
    text = text or ""
    deadline = None
    # First *valid* date wins: real-world text carries junk dates such as
    # 2026-13-40, and date(...) on those used to raise ValueError.
    patterns = (r"(\d{4})[-./](\d{1,2})[-./](\d{1,2})",
                r"(\d{4})\s*년\s*(\d{1,2})\s*월\s*(\d{1,2})\s*일")
    for pat in patterns:
        for m in re.finditer(pat, text):
            try:
                deadline = date(int(m[1]), int(m[2]), int(m[3])).isoformat()
                break
            except ValueError:
                continue
        if deadline:
            break
    if re.search(r"크레딧|credit|\$\s*\d+", text, re.I):
        kind = "free_credit"
    elif re.search(r"설문|survey", text, re.I):
        kind = "survey"
    else:
        kind = "giveaway"
    return {"deadline": deadline, "kind": kind, "source": "keyword-stub"}


DEMO_LOG = """응모일,에이전트,계정,이벤트명,링크,경품,마감일,발표일,동작,댓글,결과,결과확인일,비고
2026-12-12,agent-a,@demo,겨울 호텔 숙박권,https://example.com/hotel-winter,숙박권,2026-12-14,2026-12-15,댓글,,미확인,,
2026-12-13,agent-b,@demo,연말 기프트카드,https://example.com/giftcard,기프트카드,2026-12-18,2026-12-20,댓글,,,,
"""


def demo(today: date = date(2026, 12, 15)) -> str:
    offers = [
        Offer("겨울 호텔 숙박권", "https://www.example.com/hotel-winter/?utm_source=feed",
              "@demo", date(2026, 12, 16), "숙박권", 200),
        Offer("AI API 무료 크레딧 $25", "https://example.com/ai-credit",
              "@demo", date(2026, 12, 21), "$25 credit", 25, kind="free_credit"),
        Offer("서울 스파 이용권", "https://example.com/spa-seoul",
              "@demo", date(2026, 12, 15), "스파 이용권", 60),
        Offer("지난주 마감 이벤트", "https://example.com/old",
              "@demo", date(2026, 12, 10), "굿즈", 10),
    ]
    lines = [f"Freebie Radar — {today} action queue"]
    for v in evaluate(offers, load_log(DEMO_LOG), today):
        lines.append(f"[{v.status:9}] score={v.score:6.2f} "
                     f"due={v.offer.deadline} {v.offer.title} — {v.reason}")
    due = winner_checks_due(load_log(DEMO_LOG), today)
    lines.append(f"Winner checks due today: {len(due)}"
                 + "".join(f"\n  - {r['이벤트명']} (발표 {r['발표일']})" for r in due))
    return "\n".join(lines)


# --- Fetch.ai Agentverse hosted agent wrapper ---
# Paste this whole file into an Agentverse hosted agent. The core above is
# generated from radar.py (16 tests in test_radar.py), so the deployed agent
# runs the same hardened logic that is tested locally. It answers chat
# messages with the ranked action queue for the demo offers, and classifies
# any offer text the sender includes.
from datetime import datetime, timezone
from uuid import uuid4

from uagents import Agent, Context, Protocol
from uagents_core.contrib.protocols.chat import (
    ChatAcknowledgement, ChatMessage, TextContent, chat_protocol_spec)

agent = Agent(name="freebie-radar")
protocol = Protocol(spec=chat_protocol_spec)


@protocol.on_message(ChatMessage)
async def handle_chat(ctx: Context, sender: str, msg: ChatMessage):
    await ctx.send(sender, ChatAcknowledgement(
        timestamp=datetime.now(timezone.utc), acknowledged_msg_id=msg.msg_id))
    try:
        text = "".join(item.text for item in msg.content
                       if isinstance(item, TextContent)).strip()
        reply = demo(date.today())
        if text:
            reply += f"\n\nClassified your offer text: {classify_offer(text)}"
    except Exception:
        ctx.logger.exception("freebie-radar: failed to build reply")
        reply = ("Freebie Radar hit an error reading that message. "
                 "Try sending the offer text again, e.g. "
                 "'free credit $25, deadline 2026-12-21'.")
    await ctx.send(sender, ChatMessage(
        timestamp=datetime.now(timezone.utc), msg_id=uuid4(),
        content=[TextContent(type="text", text=reply)]))


@protocol.on_message(ChatAcknowledgement)
async def handle_ack(ctx: Context, sender: str, msg: ChatAcknowledgement):
    ctx.logger.info(f"ack from {sender}")


agent.include(protocol, publish_manifest=True)

if __name__ == "__main__":
    agent.run()
