"""Live market grounding — the Contango differentiator.

Grounds a research note's call against the live market. Two sources, layered:

  1. Yahoo Finance futures (no key, always on) -> the EXACT live spot price +
     today's move. This makes the "gap to target" KPI precise and bulletproof.
  2. Linkup (sponsor; needs a funded key) -> today's market-moving headlines +
     sourced context, layered on top when available.

If Linkup has no credits/key, we still return the live spot from Yahoo, so the
core demo (report target vs live spot vs the gap) works regardless. If a
commodity isn't mapped to a futures ticker, we lean on Linkup alone.

Linkup REST: POST https://api.linkup.so/v1/search (outputType=sourcedAnswer).
Free key: https://www.linkup.so/  ->  set LINKUP_API_KEY in .env
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from urllib.parse import quote, urlparse

from langchain.tools import tool

try:  # httpx ships transitively with the Google GenAI SDK; guard anyway.
    import httpx
except Exception:  # pragma: no cover
    httpx = None

LINKUP_URL = "https://api.linkup.so/v1/search"
YAHOO_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"

# commodity keyword -> (Yahoo futures symbol, unit label). Order matters:
# more specific keywords first ("brent" before "crude"/"oil").
_TICKERS = [
    ("brent", "BZ=F", "/bbl"),
    ("wti", "CL=F", "/bbl"),
    ("west texas", "CL=F", "/bbl"),
    ("crude", "CL=F", "/bbl"),
    ("oil", "CL=F", "/bbl"),
    ("natural gas", "NG=F", "/MMBtu"),
    ("nat gas", "NG=F", "/MMBtu"),
    ("lng", "NG=F", "/MMBtu"),
    ("gas", "NG=F", "/MMBtu"),
    ("gold", "GC=F", "/oz"),
    ("silver", "SI=F", "/oz"),
    ("platinum", "PL=F", "/oz"),
    ("palladium", "PA=F", "/oz"),
    ("copper", "HG=F", "/lb"),
    ("aluminium", "ALI=F", "/t"),
    ("aluminum", "ALI=F", "/t"),
    ("wheat", "ZW=F", "/bu"),
    ("corn", "ZC=F", "/bu"),
    ("soybean", "ZS=F", "/bu"),
    ("coffee", "KC=F", "/lb"),
    ("cocoa", "CC=F", "/lb"),
    ("sugar", "SB=F", "/lb"),
    ("cotton", "CT=F", "/lb"),
]


def _domain(url: str) -> str:
    try:
        return urlparse(url).netloc.replace("www.", "")
    except Exception:
        return ""


def _ticker_for(commodity: str):
    c = (commodity or "").lower()
    # Gas needs the REGIONAL benchmark, not just US Henry Hub. A European gas
    # report (TTF / NBP / PEG / THE / PSV) must not be priced off US NG=F.
    if "gas" in c or "lng" in c or "ttf" in c:
        if any(
            k in c
            for k in ("ttf", "dutch", "europe", "nbp", "uk ", "britain",
                      "peg", "ztp", "psv", "mwh", "german", "italian")
        ):
            return "TTF=F", "/MWh"  # Dutch TTF — the European gas benchmark
        return "NG=F", "/MMBtu"  # US Henry Hub
    for kw, sym, unit in _TICKERS:
        if kw in c:
            return sym, unit
    return None, ""


def _yahoo_spot(commodity: str):
    """Exact live spot from Yahoo Finance futures (no key). dict or None."""
    if httpx is None:
        return None
    sym, unit = _ticker_for(commodity)
    if not sym:
        return None
    try:
        r = httpx.get(
            YAHOO_URL.format(symbol=quote(sym)),
            params={"interval": "1d", "range": "5d"},
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=12.0,
        )
        r.raise_for_status()
        result = r.json()["chart"]["result"][0]
        meta = result["meta"]
        price = meta.get("regularMarketPrice")
        # True prior-SESSION close: prefer the daily close series so the move
        # is a daily move, not a multi-day one (range=5d gives us the series).
        prev = None
        try:
            closes = [c for c in result["indicators"]["quote"][0]["close"]
                      if c is not None]
            if price is None and closes:
                price = closes[-1]
            if len(closes) >= 2:
                prev = closes[-2]
        except Exception:
            pass
        if prev is None:
            prev = meta.get("previousClose") or meta.get("chartPreviousClose")
        if price is None:
            return None
        move = ""
        if prev:
            move = f"{(price - prev) / prev * 100:+.1f}%"
        return {
            "symbol": sym,
            "price": float(price),
            "unit": unit,
            "move": move,
            "currency": meta.get("currency", "USD"),
        }
    except Exception:
        return None


def _linkup_context(commodity: str, report_view: str, api_key: str):
    """Headlines + sourced context from Linkup (needs a funded key). dict|None."""
    if httpx is None or not api_key:
        return None
    query = (
        f"What are the most important market-moving headlines for {commodity} "
        f"today, and the latest price context?"
    )
    if report_view:
        query += f" (A research note is {report_view}.)"
    try:
        r = httpx.post(
            LINKUP_URL,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={"q": query, "depth": "standard", "outputType": "sourcedAnswer"},
            timeout=25.0,
        )
        r.raise_for_status()
        data = r.json()
    except Exception:
        return None
    answer = (data.get("answer") or "").strip()
    headlines = []
    for s in (data.get("sources") or [])[:4]:
        if isinstance(s, dict) and (s.get("name") or "").strip():
            headlines.append(
                {
                    "title": s["name"].strip()[:120],
                    "source": _domain(s.get("url", "")),
                    "url": s.get("url", ""),
                }
            )
    if not answer and not headlines:
        return None
    return {"answer": answer, "headlines": headlines}


@tool
def get_live_market(commodity: str, report_view: str = "") -> str:
    """Fetch the LIVE spot price and today's market-moving headlines for a
    commodity, grounded in live data (Yahoo Finance futures + Linkup web search).

    Call this ONCE per dashboard render, right after you identify which
    commodity the research note covers (e.g. "Brent crude oil", "gold",
    "copper", "natural gas", "wheat"). Use the result to ground the dashboard:
    put the note's target next to `spot_price`, compute the gap, and list the
    `headlines`.

    Args:
        commodity: The commodity the report covers, e.g. "Brent crude oil".
        report_view: Optional one-line summary of the report's call + target.

    Returns a JSON string:
      {
        "commodity":    str,
        "spot_price":   str,   # EXACT live price, e.g. "USD 87.33/bbl" ("" if none)
        "spot_move":    str,   # today's move, e.g. "+1.2%" ("" if unknown)
        "live_summary": str,   # one-line price sentence + any Linkup context
        "headlines":    [ {"title": str, "source": str, "url": str} ],  # up to 4
        "as_of":        str,   # date, e.g. "Jun 13, 2026"
        "ok":           bool   # false => no live data, render report-only
      }
    Prefer `spot_price` / `spot_move` for the Live Spot KPI (they are exact).
    """
    as_of = datetime.now(timezone.utc).strftime("%b %d, %Y")
    spot = _yahoo_spot(commodity)
    ctx = _linkup_context(commodity, report_view, os.getenv("LINKUP_API_KEY"))

    spot_price = ""
    spot_move = ""
    summary_parts = []
    if spot:
        spot_price = f"{spot['currency']} {spot['price']:.2f}{spot['unit']}"
        spot_move = spot["move"]
        mv = f", {spot_move} on the day" if spot_move else ""
        summary_parts.append(
            f"{commodity} ({spot['symbol']}) is trading at {spot_price}{mv} (live)."
        )
    if ctx and ctx["answer"]:
        summary_parts.append(ctx["answer"])

    headlines = ctx["headlines"] if ctx else []
    live_summary = " ".join(summary_parts).strip()

    note = ""
    if not spot:
        note += "no futures ticker mapped for this commodity; "
    if ctx is None:
        note += "Linkup headlines unavailable (no credits/key)."

    return json.dumps(
        {
            "commodity": commodity,
            "spot_price": spot_price,
            "spot_move": spot_move,
            "live_summary": live_summary,
            "headlines": headlines,
            "as_of": as_of,
            "ok": bool(live_summary or headlines),
            "note": note.strip(),
        }
    )
