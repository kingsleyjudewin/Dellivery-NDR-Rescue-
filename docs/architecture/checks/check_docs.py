"""Checks that the documents agree with each other. Usage: python3 check_docs.py   (needs: pip install pyyaml)"""
import re, sys, pathlib, yaml, string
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
dg = T["DIAGRAMS.md"]; st = lambda h: set(re.findall(r"\b([a-z_]+) -->|--> ([a-z_]+)", dg[dg.index(h):].split("```")[1]))
fl = lambda s: {x for t in s for x in t if x}
chk("stages: schema = diagram 10", stage == fl(st("## 10.")), fl(st("## 10.")))
chk("write status: schema = diagram 7", status == fl(st("## 7.")), fl(st("## 7.")))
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
chk("12 diagrams", dg.count("```mermaid") == 12)
print(f"\n{len(bad)} problems"); sys.exit(bool(bad))
