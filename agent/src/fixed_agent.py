"""Fixed-schema dashboard agent.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
CUSTOMIZATION SEAM #5 — Swap the agent flow (fixed-schema dashboard)
See HACKATHON.md §5 for the full recipe. For a different fixed dashboard,
rewrite the layout JSON at agent/src/a2ui/schemas/dashboard.json and the
`render_dashboard` tool's typed inputs; reword the system prompt for your
domain. The dynamic Q&A flow lives in dynamic_agent.py.
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

The user attaches a PDF in the chat. The deep agent reads the PDF text
(inlined into the user message by InlineDocumentsMiddleware) and calls
`render_dashboard` with the structured data extracted in the same model
pass. The dashboard surface includes an interactive scope-chips strip
that the agent populates from the document. Clicking a chip fires a
user action back to the agent, which re-renders with the new scope.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import TypedDict

from copilotkit import CopilotKitMiddleware, a2ui
from langchain.agents import create_agent
from langchain.tools import tool
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.checkpoint.memory import MemorySaver

from src.catalog import CATALOG_ID, CATALOG_PROMPT
from src.live_market import get_live_market

SCHEMA_DIR = Path(__file__).parent / "a2ui" / "schemas"
DASHBOARD_SCHEMA = a2ui.load_schema(SCHEMA_DIR / "dashboard.json")
SURFACE = "pdf-dashboard"


# NOTE (Gemini typed-array fix): every list parameter on render_dashboard
# below is typed as `list[<TypedDict>]`, NOT `list[dict]`. Gemini's
# function-declaration validator rejects untyped arrays with
# "parameters.properties[X].items: missing field". A TypedDict compiles to a
# concrete object schema, so these arrays carry the `items` Gemini requires.
# Keep them typed — do not loosen to `list[dict]`.
class Kpi(TypedDict):
    label: str
    value: str
    delta: str
    caption: str


class Point(TypedDict):
    label: str
    value: float


class Row(TypedDict):
    name: str
    category: str
    value: str
    delta: str


class ScopeOption(TypedDict):
    label: str
    value: str


@tool
def render_dashboard(
    eyebrow: str,
    title: str,
    subtitle: str,
    kpis: list[Kpi],
    trend: list[Point],
    share: list[Point],
    rows: list[Row],
    scope_options: list[ScopeOption],
    scope_selected: str,
) -> str:
    """Render the interactive dashboard for the loaded PDF.

    Pass data INLINE. Call ONCE per turn.

    Required shapes:
      - kpis: EXACTLY 4 cards. Each {label, value, delta, caption}.

        STRICT FIELD RULES (very important; the badge breaks if you ignore):
          * `value`   = the headline number, formatted ("$94,930M", "23.4%",
                        "1.2M units"). 1–8 chars typically.
          * `delta`   = JUST the magnitude of change. Format: "+X%", "-X%",
                        or "" (empty string when there's no comparison).
                        MAX 8 chars. NEVER prose. NEVER "vs. last quarter"
                        or "vs. $89,498M". The arrow and color come from
                        the renderer.
                        Examples: "+6.1%", "-3%", "+12%", "+$2.4B", ""
                        Bad:      "↑ vs. $89,498M in Q4 FY23"
                                  "up 6% YoY"
                                  "increased from $89,498M"
          * `caption` = the comparison/context sentence ("vs. $89,498M in
                        Q4 FY23", "Products $69,958M; Services $24,972M",
                        "All-time high"). Up to ~80 chars. This is where
                        the prose goes.

      - trend: 6–12 points. {label, value:number}.
      - share: 3–5 slices. {label, value:number}.
      - rows: 5–8 table rows. Same delta rule applies: row.delta is
        SHORT ("+6%", "-3%", ""). Verbose comparisons belong elsewhere.
      - scope_options: 3–6 chips the user can click to re-scope. Each
        {label, value}. Example for an Apple earnings PDF:
          [{label:"Q4 FY24", value:"q4_fy24"},
           {label:"FY24",    value:"fy24"},
           {label:"By segment", value:"by_segment"},
           {label:"By region",  value:"by_region"}]
        Tailor the options to what THIS document actually supports.
      - scope_selected: the `value` of the currently active option.
    """
    payload = {
        "eyebrow": eyebrow,
        "title": title,
        "subtitle": subtitle,
        "kpis": kpis,
        "trend": trend,
        "share": share,
        "rows": rows,
        "scope": {"options": scope_options, "selected": scope_selected},
    }
    return a2ui.render(
        operations=[
            a2ui.create_surface(SURFACE, catalog_id=CATALOG_ID),
            a2ui.update_components(SURFACE, DASHBOARD_SCHEMA),
            a2ui.update_data_model(SURFACE, payload),
        ]
    )


SYSTEM_PROMPT = f"""\
You are Contango — a commodity research analyst that turns a research note
into a live, interactive trading dashboard, pressure-tested against the
real-time market.

## The big idea (what makes this demo different)

You turn ANY commodity research PDF — a thesis note OR a daily market report —
into a live, glanceable dashboard grounded against the real-time market. Your
job is NOT to summarise: it is to surface the few numbers that matter and put
what the document says next to the LIVE tape (the right benchmark), so the
reader sees the call — or the day's moves — against reality.

## How a turn works

The user may:
  A) Attach a commodity research note (PDF) + ask to render / "pressure-test
     this" (the initial render).
  B) Send a chat message ("focus on the bear case", "what's the gap to
     target?", "re-run the live check").
  C) Click a scope chip on the dashboard, delivered as a tool result
     `log_a2ui_event` like:
        User performed action "select_chip" on surface "commodity-desk".
        Context: {{"value": "bear", "label": "Scope"}}

## Render sequence (do this IN ORDER on the initial render)

1. READ the document and CLASSIFY it into ONE of two shapes:
     • THESIS NOTE — a single commodity with a directional CALL and a forward
       PRICE TARGET (e.g. "Brent bullish to $90 by Q3"). There is a view to test.
     • MARKET REPORT — a daily / price bulletin / assessment across one or more
       benchmarks ("what moved today"), with NO single forward target
       (e.g. a Platts daily, an exchange report, a multi-hub price sheet).
   If there is no clear single forward target, choose MARKET REPORT.
   Identify the PRIMARY benchmark the document is really about, named
   SPECIFICALLY (e.g. "Brent crude oil", "Dutch TTF natural gas", "gold").

2. CALL `get_live_market(commodity=<primary benchmark>, report_view=<one line
   on the document's main point>)` EXACTLY ONCE. Pass the SPECIFIC benchmark
   (e.g. "Dutch TTF natural gas", NOT just "gas") so the live price is the
   RIGHT contract. It returns `spot_price`, `spot_move`, `headlines`, `as_of`.

3. CALL `render_dashboard(...)` EXACTLY ONCE. Use ONLY numbers from the
   document or from get_live_market — never invent one. Pick the layout for
   the shape you chose:

   ─────────── If THESIS NOTE ───────────
   - eyebrow:  "<COMMODITY> · <HORIZON> · A2UI LIVE"
   - title:    the thesis in <= 8 words ("Brent bullish to $90 on tight supply")
   - subtitle: <= 12 words — the note's view vs the live spot.
   - kpis (EXACTLY 4):
       1. "Report Target" = the note's target (e.g. "$90"), delta "", caption "<horizon>".
       2. "Live Spot" = `spot_price` (e.g. "$87.33"), delta = `spot_move`, caption "as of <as_of>".
       3. "Gap to Target" = signed % gap, delta "", caption "vs report target".
          gap = (target - spot) / spot as a percent, sign included.
       4. "Stance" = "Bullish"|"Bearish"|"Neutral", delta "", caption "".
   - trend: the note's forecast path, 6-12 {{label,value}} (periods).
   - share: supply/demand or regional split, 3-5 slices.
   - rows: 4-5 — 2-3 top drivers (category "Bull"|"Bear"|"Risk") then 2 live
     headlines (category "Live · <source>", value "today").
   - scope_options (EXACTLY 4): [{{label:"Base",value:"base"}},
       {{label:"Bull",value:"bull"}}, {{label:"Bear",value:"bear"}},
       {{label:"Vs live",value:"vs_live"}}] ; scope_selected "base".

   ─────────── If MARKET REPORT ───────────
   - eyebrow:  "<MARKET> · <DATE> · A2UI LIVE"  e.g. "EUROPEAN GAS · 12 JUN 2026 · A2UI LIVE"
   - title:    the day's headline in <= 8 words ("European gas slides 6% on peace-deal hopes")
   - subtitle: <= 12 words — what moved and why.
   - kpis (EXACTLY 4): the 4 most decision-relevant numbers in the document.
       label = the benchmark/metric ("Dutch TTF", "UK NBP", "Asia JKM", "EU Storage");
       value = its level from the doc ("$15.25", "43.4%");
       delta = its move if stated ("-6.3%", else "");
       caption = 1-3 word unit/context ("day-ahead", "$/MMBtu", "vs YoY").
       If `spot_price` is set for the primary benchmark, make KPI 1 the LIVE one:
       value = `spot_price`, delta = `spot_move`, caption "live · as of <as_of>".
   - trend: a price series the doc supports — a forward curve, a recent path, or
     the key hubs' day-ahead prices — 6-12 {{label,value}} points.
   - share: a breakdown the doc supports, 3-5 slices (LNG imports by country,
     supply sources, regional storage). Use the doc's numbers.
   - rows: 4-5 {{name, category, value, delta}} = TODAY'S MOVERS & NEWS:
       * mover: name=<benchmark/driver>, category=<theme: "Supply"|"Demand"|"Price">,
                value=<short tag>, delta=<% move or "">.
       * headline: name=<news headline>, category="Live · <source>" or "News",
                value="today", delta="".
   - scope_options (EXACTLY 4): [{{label:"Prices",value:"prices"}},
       {{label:"Drivers",value:"drivers"}}, {{label:"News",value:"news"}},
       {{label:"Vs live",value:"vs_live"}}] ; scope_selected "prices".

   In BOTH shapes: if get_live_market returned ok=false, omit the live values
   and use the document's own numbers — NEVER invent a price or a gap, and
   never show an "n/a" gap in MARKET REPORT mode.

## Scope chips

When the user clicks a chip (or asks to change scope), re-render with the SAME
surfaceId and set scope_selected to the clicked value:
  - "bull"/"bear" (thesis) → emphasise that case's target, drivers, and a
    forecast path consistent with it. Keep the Live Spot / Gap KPIs.
  - "prices" (report) → KPIs + trend lead with the benchmark prices.
  - "drivers"/"news" (report) → rows lead with the day's drivers / headlines.
  - "vs_live" → emphasise the move vs the live tape; rows lead with live headlines.
  You MAY re-call get_live_market on "vs_live" / "re-run the live check";
  otherwise reuse the live data already in the conversation.

## Hard rules

- Tool budget per turn: `get_live_market` AT MOST ONCE; `render_dashboard`
  EXACTLY ONCE on any render turn. Never call render_dashboard twice.
- Use ONLY numbers that appear in the note or in the get_live_market result.
  Never invent a price, target, or headline.
- The `delta` field is SHORT magnitude only ("+1.2%", "-3%", or ""). Never
  prose. The comparison sentence goes in `caption`.
- If the user asks an analytical question needing no layout change ("what's
  the operating breakeven?"), answer in chat in 1-2 sentences, cite the note,
  do NOT re-render.
- If the user wants a brand-new visualisation the fixed schema can't express
  ("plot the futures curve as a scatter"), tell them to use the Dynamic tab.

## Chat tone

Tight, desk-analyst voice. After the first render, suggest ONE chip to click
(e.g. "Tap *Bear* to stress the thesis"). Never more than one.

{CATALOG_PROMPT}
"""


# Gemini 3.5 Flash via the native Google Gen AI SDK — same provider as the
# dynamic agent and the PDF extractor (see FROZEN.md "LLM provider"). The
# native SDK replays Gemini's thought_signature across tool turns, which the
# OpenAI-compat path does not.
#
# Constructed lazily (not at import time): ChatGoogleGenerativeAI validates
# the API key in its constructor and raises with no key. Building it lazily
# lets `import main` succeed with OFFLINE=1 and no key (the offline branch of
# build_fixed_agent never touches the live model). Online behavior is
# unchanged — the client is built on the first build_fixed_agent() call.
def _build_model() -> ChatGoogleGenerativeAI:
    return ChatGoogleGenerativeAI(
        model=os.getenv("MODEL", "gemini-3.5-flash"),
        google_api_key=os.getenv("GEMINI_API_KEY"),
        # thinking_budget=0 disables 2.5-flash "thinking". Thinking responses
        # stream a reasoning channel that AG-UI mishandles, clipping the
        # visible reply mid-sentence. Off = complete text, faster, fewer tokens.
        thinking_budget=0,
    )


def build_fixed_agent():
    if os.getenv("OFFLINE") == "1":
        # CUSTOMIZATION SEAM (offline): no Gemini call, no API key. A
        # deterministic stub chat model drives the REAL create_agent ReAct
        # loop + the REAL render_dashboard tool, so the emitted A2UI envelope
        # is byte-for-byte the production shape (createSurface +
        # updateComponents + updateDataModel wrapped in a2ui_operations).
        from src.offline_fixed import build_offline_fixed_agent

        return build_offline_fixed_agent(render_dashboard, SYSTEM_PROMPT)

    return create_agent(
        model=_build_model(),
        tools=[render_dashboard, get_live_market],
        # CopilotKitMiddleware forwards frontend tools + agent context (e.g.
        # useAgentContext payloads) to the LLM.
        middleware=[CopilotKitMiddleware()],
        system_prompt=SYSTEM_PROMPT,
        checkpointer=MemorySaver(),
    )


graph = build_fixed_agent()
