"""Validate the MARKET REPORT (snapshot) branch on the Platts gas daily. Temp."""
import json
from dotenv import load_dotenv
load_dotenv()
from pypdf import PdfReader  # noqa: E402
from src.fixed_agent import graph  # noqa: E402

PDF = r"C:/Users/choib/Downloads/European Gas Daily_12 Jun 2026.pdf"
text = "\n".join((p.extract_text() or "") for p in PdfReader(PDF).pages)[:60000]
msg = (f"[Document: European Gas Daily_12 Jun 2026.pdf]\n{text}\n\n"
       "Pressure-test this against the live market.")
state = graph.invoke({"messages": [("user", msg)]},
                     config={"configurable": {"thread_id": "gas1"}, "recursion_limit": 50})

calls, payload = [], None
for m in state["messages"]:
    for tc in (getattr(m, "tool_calls", None) or []):
        calls.append((tc["name"], tc.get("args") or {}))
    if type(m).__name__ == "ToolMessage" and getattr(m, "name", "") == "render_dashboard":
        payload = m.content if isinstance(m.content, str) else str(m.content)

print("TOOLCALLS:", [c[0] for c in calls])
for n, a in calls:
    if n == "get_live_market":
        print("LIVE ARGS:", a)
    if n == "render_dashboard":
        print("EYEBROW :", a.get("eyebrow"))
        print("TITLE   :", a.get("title"))
        print("SUBTITLE:", a.get("subtitle"))
        print("KPIS    :", json.dumps(a.get("kpis")))
        print("SCOPE   :", [o.get("label") for o in (a.get("scope_options") or [])])
        print("ROWS    :", json.dumps(a.get("rows"))[:500])
fc = state["messages"][-1].content
print("FINAL   :", fc if isinstance(fc, str) else (fc[0].get("text") if fc and isinstance(fc, list) else fc))
print("A2UI_OK :", bool(payload) and ("createSurface" in payload or "create_surface" in payload))
