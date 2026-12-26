"""Checks that the documents agree with each other. Usage: python3 check_docs.py   (needs: pip install pyyaml)"""
import re, sys, json, pathlib, yaml, string
from datetime import date, datetime
from zoneinfo import ZoneInfo
R = pathlib.Path(__file__).parent.parent; T = {p.name: p.read_text() for p in R.glob("*.md")}; bad = []
sql = (R/"schema.sql").read_text(); api = yaml.safe_load((R/"openapi.yaml").read_text()); rep = yaml.safe_load((R/"replies.yaml").read_text())
def chk(n, c, extra=""): print(("PASS " if c else "FAIL ")+n, extra if not c else ""); c or bad.append(n)
vals = lambda col, after: set(re.findall(r"'(\w+)'", re.search(col+r"\s+IN\s*\(([^)]*)\)", sql[sql.index(after):]).group(1)))
stage, status, action = vals("stage","CREATE TABLE cases"), vals("status","CREATE TABLE tms_writes"), vals("action","CREATE TABLE tms_writes")
sch = api["components"]["schemas"]
chk("stages: schema = API", stage == set(sch["CaseRow"]["properties"]["stage"]["enum"]))
chk("write status: schema = API", status == set(sch["Write"]["properties"]["status"]["enum"]))
chk("actions: schema = API", action == set(sch["Action"]["properties"]["action"]["enum"]))
def tab(f, h):  # first column of the first table under a heading
    m = re.search(r"((?:^\|.*\n)+)", T[f][T[f].index(h):], re.M).group(1)
    return set(re.findall(r"^\| (\w+) \|", m, re.M)) - {"Stage", "Status"}
chk("stages: schema = rules doc", stage == tab("06_RECOVERY_RULES.md","## Stages"))
chk("write status: schema = TMS doc", status == tab("07_TMS_RELIABILITY.md","## Write protocol"))
dg = T["DIAGRAMS.md"]; top = R.parent.parent; arch = (top/"ARCHITECTURE.md").read_text()
drawn = lambda h: dg[dg.index(h):].split("```mermaid")[1].split("```")[0]
moves = lambda h: set(re.findall(r"^\s*(\w+) -->(?:\|[^|\n]*\|)? *(\w+)", drawn(h), re.M))
fl = lambda s: {x for t in s for x in t}
chk("stages: schema = stage diagram", stage == fl(moves("## 5.")), fl(moves("## 5.")))
chk("write status: schema = status diagram", status == fl(moves("## 8.")), fl(moves("## 8.")))
ev = api["paths"]
chk("eval contract paths", all(p in ev for p in ("/api/eval/conversations","/api/eval/conversations/{id}/messages")))
chk("eval request and response fields", set(ev["/api/eval/conversations"]["post"]["requestBody"]["content"]["application/json"]["schema"]["properties"]) == {"awb","tms_api_key"} and set(sch["Started"]["properties"]) == {"conversation_id","messages"} and set(sch["Replies"]["properties"]) == {"messages"} and set(sch["Text"]["properties"]) == {"text"})
f = lambda s: sorted(x[1] for x in string.Formatter().parse(s) if x[1])
chk(f"{len(rep)} replies exist in 4 languages", all(set(v) == {"en","hi","hinglish","ta"} for v in rep.values()))
chk("same placeholders in every language", all(len({tuple(f(s)) for s in v.values()}) == 1 for v in rep.values()), [k for k,v in rep.items() if len({tuple(f(s)) for s in v.values()}) != 1])
chk("scripts are right", all(re.search("[\u0900-\u097f]", v["hi"]) and re.search("[\u0b80-\u0bff]", v["ta"]) and v["hinglish"].replace("₹","").isascii() for v in rep.values()))
chk("no offer in any English reply", not any(re.search(r"discount|refund|free|guarantee|cashback", v["en"], re.I) for v in rep.values()))
idx = set(re.findall(r"INDEX (\w+)", sql)); cited = set(re.findall(r"`(\w*(?:_by_|_due|_queue|_open|one_live)\w*)`", T["03_DATA_MODEL.md"]))
chk("every index named in 03 exists", cited <= idx, cited - idx)
files = {p.name for p in R.rglob("*") if p.is_file()}; links = set(re.findall(r"\b(\d\d_[A-Z_]+\.md|openapi\.yaml|schema\.sql|replies\.yaml|DIAGRAMS\.md)", "".join(T.values())))
chk("every document named exists", links <= files, links - files)
ids = re.findall(r"^\| (R\d+[ab]?) \|", T["10_TESTS_AND_TRACEABILITY.md"], re.M); used = set(re.findall(r"\bR\d+[ab]?\b", "".join(T.values())))
chk("requirement ids are defined once and resolve", len(ids) == len(set(ids)) and used <= set(ids) | {"R4"}, used - set(ids))
blocks = re.findall(r"```mermaid\n(.*?)```", arch + dg, re.S)
chk("12 diagrams, counting the two colour keys", len(blocks) == 12, len(blocks))
named = {f for b in blocks for f in re.findall(r"\b(?:app|web|config|docs)/[\w./-]*\w", b)}
chk("every file named in a diagram exists", named and all((top/f).exists() for f in named), {f for f in named if not (top/f).exists()})
er = next(b for b in blocks if b.lstrip().startswith("erDiagram"))
tables = dict(re.findall(r"CREATE TABLE (\w+) \((.*?)\n\);", sql, re.S))
boxes = dict(re.findall(r"^  (\w+) \{(.*?)^  \}", er, re.S | re.M))
chk("data model: the eight tables, and only real columns", set(boxes) == set(tables) and all(
    re.search(rf"(^|,)\s*{c}\s", tables[t], re.M) for t, body in boxes.items() for c in re.findall(r"^\s+\w+ (\w+)", body, re.M)))
voc = yaml.safe_load((R/"vocabulary.yaml").read_text()); langs = {"en","hi","hinglish","ta"}
flat = {k: voc[k] for k in ("yes","no","opt_out_exact","opt_out_phrases","refuse","wants_offer","wants_human","abuse","question_words","address_words","date_words","acknowledge","payment_words","pay_online","deny_order","negation","language_words")}
groups = dict(flat, **{f"{g}.{k}": v for g in ("days","weekdays","months","slots") for k, v in voc[g].items()})
chk("vocabulary: every list has 4 languages", all(set(v) == langs and all(v.values()) for v in groups.values()), [k for k,v in groups.items() if set(v) != langs])
chk("vocabulary: 4 day words, 7 weekdays, 12 months, 4 slots", [len(voc[g]) for g in ("days","weekdays","months","slots")] == [4,7,12,4])
words = lambda k: {w for l in voc[k].values() for w in l}
chk("vocabulary: yes, no and opt-out never overlap", not (words("yes") & words("no")) and not ((words("yes")|words("no")) & words("opt_out_exact")))
chk("vocabulary: gold yes and STOP phrases are listed", {"yes correct","haan sahi hai","हाँ सही है","ஆம் சரி"} <= words("yes") and "stop" in words("opt_out_exact") and "stop bhejna band karo" in words("opt_out_phrases"))
chk("vocabulary: 'stop wasting my time' is not an opt-out", not any(p in "you people are useless idiots stop wasting my time" for p in words("opt_out_phrases")))
tpl = {"offer_slot_passed","desk_contact","confirm_slot","offer_sunday","offer_window","answer_order","opening","to_desk"} | {f"slot_{s}" for s in voc["slots"] if s != "any"} | {f"month_{m}" for m in voc["months"]} | {f"weekday_{d}" for d in voc["weekdays"]} | {"why_"+c for c in ("CUSTOMER_NOT_REACHABLE","FUTURE_DELIVERY_REQUESTED","ADDRESS_ISSUE","CUSTOMER_REFUSED","COD_NOT_READY")}
chk("every template the rules name exists", tpl <= set(rep), tpl - set(rep))
rules = T["06_RECOVERY_RULES.md"]
tab_edges = {(m[1], to) for m in re.finditer(r"^\| (new|awaiting_customer|awaiting_confirmation|executing|closed) \|[^|]*\|([^|]*)\|", rules[rules.index("## Stages"):rules.index("### Mapping")], re.M) for to in re.findall("|".join(stage), m[2])}
dg_edges = moves("## 5.")
chk("transitions: rules table = stage diagram", tab_edges == dg_edges, tab_edges ^ dg_edges)
code = (top/"app/cases/store.py").read_text().split("TRANSITIONS = {")[1].split("\n}")[0]
code_edges = {(a, b) for a, to in re.findall(r'"(\w+)": (?:\{([^}]*)\}|set\(\))', code) for b in re.findall(r'"(\w+)"', to)}
chk("transitions: code = stage diagram", code_edges == dg_edges, code_edges ^ dg_edges)
chk("closed is terminal", not any(a == "closed" for a, _ in tab_edges | dg_edges))
intents = set(re.findall(r'"(\w+)"', T["05_AGENT.md"].split("intent: Literal[")[1].split("]")[0]))
chk("every intent is handled in the rules", all(i in rules for i in intents), {i for i in intents if i not in rules})
chk("one decide() signature", "decide(case" not in "".join(T.values()))
F = R.parent.parent / "tests/data/fixtures"
load = lambda n: [json.loads(l) for l in (F/n).read_text().splitlines()]
start = {"morning": 9, "afternoon": 12, "evening": 16}; bad_dates = []
for x in load("date_cases.jsonl"):
    e = x["expect"]
    if not e: continue
    now = datetime.fromisoformat(x["now"]).astimezone(ZoneInfo("Asia/Kolkata")); d = date.fromisoformat(e["date"])
    if not (0 <= (d - now.date()).days <= 3 and d.weekday() != 6 and (d > now.date() or now.hour < start[e["slot"]])): bad_dates.append(x["id"])
chk("date fixtures obey the window, Sunday and slot rules", not bad_dates, bad_dates)
pc = load("privacy_cases.jsonl")
chk("privacy fixtures: protected values are in the input text", all(v in x["text"] for x in pc for v in x["must_not_leak"]))
print(f"\n{len(bad)} problems"); sys.exit(bool(bad))
