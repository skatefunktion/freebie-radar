# Freebie Radar

For multi-agent users hunting free credits & giveaways: free loot farming
is scattered, deadlines get missed, and agents double-enter the same
giveaway. Freebie Radar scouts offers, dedupes them against one shared
entry log, ranks what is left by deadline and value, and tracks winners.

Built for NERDCONF Merry Shipmas (submission due 2026-12-21 16:59 KST):
Fetch.ai Agentverse (main) + Nebius Token Factory + Shelled AI (power-ups).

## What runs today (2026-12-16)

`radar.py` — pure standard-library core, fictional demo data only:

- **Dedupe** against the shared entry log by link+account and
  title+account, with tracking parameters (`utm_*`, `igsh`, …) stripped
  so the same post shared two ways still collides.
- **Action queue** scored by deadline urgency first, prize value second;
  expired offers are separated out, duplicates kept for audit.
- **Winner checks due**: entered rows whose announcement date arrived
  with the result still blank or 미확인.
- `classify_offer()` is the seam where the Nebius Token Factory model
  will extract deadline/kind from raw offer text (keyword stub for now,
  same return shape).

Run it: `python3 radar.py` (demo queue pinned to 2026-12-15 so the
output is reproducible) · Tests: `python3 -m pytest test_radar.py`
(16 tests, all passing 2026-12-16).

## Next steps

1. ~~Fetch.ai Agentverse~~ Done 2026-12-15: hosted agent
   `freebie-radar` (@freebie-radar) created and running (Active),
   public profile secured as submission link #1:
   https://agentverse.ai/agents/details/agent1qtupgk8xuk6nctctllhyyqjhxff6ydgw2v5lpzg55rvm3t99nrrd60x84vx/profile
   `agentverse_agent.py` is the single-file paste-in version: the
   same hardened core as `radar.py` plus the chat wrapper. It was
   regenerated from the tested core on 2026-12-16; pasting it into
   the hosted agent (redeploy) is still pending, so the live agent
   runs the earlier copy until then. The hosted agent answers with
   the demo action queue for the run date and classifies any offer
   text sent to it; it does not parse a sender-supplied offer list.
2. Nebius Builder application rejected 2026-12-15 (no reason given).
   A live Token Factory call now needs a direct account (card
   registration required) or the power-up gets dropped; either way
   publish this repo as submission link #2. Keys via environment
   variables only.
3. Shelled AI demo video once the Agentverse profile is live
   (planned 2026-12-17), then screen recording + submission draft
   (2026-12-18), submit on the evening of 2026-12-20.
