"""End-to-end smoke test of the fixed agent: feed the Brent note, confirm it
calls get_live_market + render_dashboard and emits A2UI. Temp file."""
import json
from dotenv import load_dotenv
load_dotenv()  # picks up agent/.env (GEMINI_API_KEY, LINKUP_API_KEY)

from pypdf import PdfReader  # noqa: E402
from src.fixed_agent import graph  # noqa: E402

PDF = r"C:/Users/choib/hack-agui/demo/Brent_Crude_Q3_2026_Outlook.pdf"
pdf_text = "\n".join(p.extract_text() for p in PdfReader(PDF).pages)
msg = (f"[Document: Brent_Crude_Q3_2026_Outlook.pdf]\n{pdf_text}\n\n"
       "Pressure-test this against the live market.")

state = graph.invoke(
    {"messages": [("user", msg)]},
    config={"configurable": {"thread_id": "smoke1"}, "recursion_limit": 50},
)

print("\n===== TURN TRACE =====")
a2ui_payload = None
for m in state["messages"]:
    tcs = getattr(m, "tool_calls", None) or []
    for tc in tcs:
        print("  TOOLCALL ->", tc["name"], "| args keys:", list((tc.get("args") or {}).keys()))
    if type(m).__name__ == "ToolMessage":
        c = m.content if isinstance(m.content, str) else str(m.content)
        has = ("a2ui_operations" in c) or ("createSurface" in c) or ("create_surface" in c)
        print(f"  TOOLRESULT <- {getattr(m,'name','?')} | {len(c)} chars | a2ui={has}")
        if getattr(m, "name", "") == "render_dashboard":
            a2ui_payload = c

print("\n===== FINAL CHAT =====")
fc = state["messages"][-1].content
print(fc[:400] if isinstance(fc, str) else fc)

if a2ui_payload:
    try:
        ops = json.loads(a2ui_payload)
        print("\n===== A2UI OPS =====")
        opsl = ops.get("a2ui_operations") or ops.get("operations") or ops
        print(json.dumps(opsl, indent=2)[:1500])
    except Exception as e:
        print("render_dashboard payload (raw, first 1200):")
        print(a2ui_payload[:1200], "| parse note:", e)
else:
    print("\n!! render_dashboard was NOT called")
