"""Independent source-line parser; messages are deliberately not golden text."""
import datetime
import re

def reference(inp):
    lines = inp["markdown"].replace("\r\n","\n").replace("\r","\n").split("\n")
    if lines and lines[-1] == "": lines.pop()
    out = dict(preamble="", versions=[], links={}, warnings=[], errors=[])
    pre, version, section, seen, fence, discard = [], None, None, set(), None, False
    discarded_token=None
    def diagnostic(kind, line, code): out[kind].append({"line":line,"code":code})
    def content(line):
        if discard: return
        if version is None: pre.append(line)
        elif section is None: version["notes"].append(line)
        else: section["notes"].append(line)
    for number, line in enumerate(lines,1):
        run = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$",line)
        if fence:
            char, length, opening, retained = fence
            content(line)
            if run and run[1][0] == char and len(run[1]) >= length and not run[2].strip(): fence = None
            continue
        if run and (run[1][0] != "`" or "`" not in run[2]):
            fence=(run[1][0],len(run[1]),number,not discard)
            content(line)
            continue
        heading = re.fullmatch(r"## \[([^\s\[\]]+)\](?: - (.*?))?[ \t]*",line)
        if heading and (heading[2] is None or heading[2].strip(" \t")):
            token, date = heading[1], (heading[2] or "").rstrip(" \t")
            if discard and token==discarded_token: continue
            if token in seen:
                diagnostic("errors",number,"duplicate_version")
                discard=True;discarded_token=token
                continue
            discard=False
            seen.add(token)
            version={"version":token,"date":date,"notes":[],"sections":[],"line":number}
            section=None
            out["versions"].append(version)
            if not date:
                if token != "Unreleased": diagnostic("warnings",number,"missing_date")
            else:
                try:
                    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}",date)
                    datetime.date.fromisoformat(date)
                except (ValueError,AssertionError): diagnostic("warnings",number,"invalid_date")
            continue
        if discard: continue
        if line.startswith("## ["): diagnostic("warnings",number,"malformed_heading")
        link = re.fullmatch(r"\[([^\s\[\]]+)\]:[ \t]+(\S+)[ \t]*",line)
        if link:
            if link[1] in out["links"]: diagnostic("warnings",number,"duplicate_link")
            else: out["links"][link[1]]=link[2]
            # Orphan is evaluated after all headings have been seen.
            out.setdefault("_link_lines",[]).append((link[1],number))
            continue
        if version is not None and line.startswith("### ") and line[4:].strip():
            section={"name":line[4:].strip(),"items":[],"notes":[]}
            version["sections"].append(section)
            continue
        bullet=re.fullmatch(r"([ \t]*)[-*][ \t]+(.*)",line)
        if section is not None and bullet:
            indent=0
            for char in bullet[1]: indent = indent+1 if char == " " else (indent//4+1)*4
            section["items"].append({"text":bullet[2],"indent":indent})
        else: content(line)
    if fence and fence[3]: diagnostic("warnings",fence[2],"unclosed_fence")
    for token, number in out.pop("_link_lines",[]):
        if token not in seen: diagnostic("warnings",number,"orphan_link")
    while pre and not pre[0].strip(): pre.pop(0)
    while pre and not pre[-1].strip(): pre.pop()
    out["preamble"]="\n".join(pre)
    for key in ("warnings","errors"): out[key].sort(key=lambda x:(x["line"],x["code"]))
    return out

def check_parse(actual,input_data,workdir=None,args=None):
    wanted=reference(input_data)
    for key in ("preamble","versions"): assert_report_projection(actual[key],wanted[key])
    assert projection_equal(actual["links"],wanted["links"]), "links"
    for key in ("warnings","errors"):
        assert [{"line":x["line"],"code":x["code"]} for x in actual[key]] == wanted[key], key

# Assertions for individual functional requirements.
_full_check_parse=check_parse
FR_PROJECTORS={
"FR-01": lambda o:[(v["version"],v["date"],v["line"]) for v in o["versions"]],
"FR-02": lambda o:[[s["name"] for s in v["sections"]] for v in o["versions"]],
"FR-03": lambda o:[[[i["text"] for i in s["items"]] for s in v["sections"]] for v in o["versions"]],
"FR-04": lambda o:(o["links"],[(d["line"],d["code"]) for d in o["warnings"] if d["code"] in ("orphan_link","duplicate_link")]),
"FR-05": lambda o:o["preamble"],
"FR-06": lambda o:[(v["notes"],[s["notes"] for s in v["sections"]]) for v in o["versions"]],
"FR-07": lambda o:[[s["items"] for s in v["sections"]] for v in o["versions"]],
"FR-08": lambda o:(o["versions"],[(d["line"],d["code"]) for d in o["errors"]]),
"FR-09": lambda o:([(v["version"],v["date"]) for v in o["versions"]],[(d["line"],d["code"]) for d in o["warnings"] if d["code"] in ("invalid_date","malformed_heading")]),
"FR-10": lambda o:([(v["version"],[s["name"] for s in v["sections"]]) for v in o["versions"]],[(d["line"],d["code"]) for d in o["warnings"]])
}
def check_parse(actual,input_data,workdir=None,args=None):
    fr=(args or {}).get("fr")
    if fr is None: return _full_check_parse(actual,input_data,workdir,args)
    assert fr in FR_PROJECTORS, fr
    expected=reference(input_data)
    if fr=="FR-04":
        assert projection_equal(actual["links"],expected["links"]), "links"
        assert_report_projection(FR_PROJECTORS[fr](actual)[1],FR_PROJECTORS[fr](expected)[1])
    else: assert_report_projection(FR_PROJECTORS[fr](actual),FR_PROJECTORS[fr](expected))


from functional_tests.P015.oracle_util import projection_equal,assert_report_projection
