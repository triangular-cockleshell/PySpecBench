"""Independent checks for the task requirements."""
import copy
import json
import re
from pathlib import Path
import pytest
from functional_tests.shared.client import SubjectValueError
from functional_tests.shared.records import check
from functional_tests.P007.checks import archive

CASES = json.loads((Path(__file__).parent / "cases" / "properties_cases.json").read_text(encoding="utf-8"))


def _evaluate(solve, workdir, requirement, case):
    if case.get("expect_error"):
        with pytest.raises(ValueError) as error:
            solve(case["input"])
        message = str(error.value)
        assert message.strip(), case["name"]
        for text in case.get("error_contains", []):
            assert text.lower() in message.lower(), (case["name"], message)
        position = case.get("error_position")
        if position:
            line, column = position["line"], position["column"]
            labelled = re.search(rf"(?is)line\s*[:=]?\s*{line}\b.*?(?:column|col)\s*[:=]?\s*{column}\b", message)
            compact = re.search(rf"\b{line}\s*:\s*{column}\b", message)
            assert labelled or compact, (case["name"], message)
        paths = case.get("sorted_error_paths")
        if paths:
            positions = [message.index(path) for path in paths]
            assert positions == sorted(positions)
        return
    actual = solve(case["input"])
    archive(actual, case["input"], workdir, {**case.get("args", {}), "fr": requirement})


@pytest.mark.parametrize("requirement", list(CASES), ids=list(CASES))
def test_requirement(solve, workdir, requirement):
    assert CASES[requirement], "A scored requirement needs a concrete fixture"
    failures = []
    for case in CASES[requirement]:
        failure = check(case["name"] + "[" + requirement + "]",
                        lambda c=case: _evaluate(solve, workdir, requirement, c), [requirement])
        if failure:
            failures.append(case["name"] + ": " + failure)
    assert not failures, "\n".join(failures)


DOMAIN_PROBES = ("nan", "infinity", "lookup-not-list", "record-id-type")


def _declared_domain_pair(probe):
    timestamp = "2026-01-01T00:00:00Z"
    control = {
        "records": [{"id": "r", "timestamp": timestamp, "content": "A"}],
        "config": {"compression_level": 3, "target_chunk_bytes": 4096},
        "queries": {"lookup": ["0" * 64], "range": {"start": timestamp, "end": timestamp}},
    }
    malformed = copy.deepcopy(control)
    if probe == "nan":
        malformed["config"]["compression_level"] = float("nan")
    elif probe == "infinity":
        malformed["config"]["target_chunk_bytes"] = float("inf")
    elif probe == "lookup-not-list":
        malformed["queries"]["lookup"] = {"key": control["queries"]["lookup"][0]}
    elif probe == "record-id-type":
        # Record id is explicitly a non-empty string, not an extension field.
        malformed["records"][0]["id"] = 7
    else:
        raise AssertionError(f"Unknown trusted fixture: {probe}")
    return control, malformed


@pytest.mark.parametrize("probe", DOMAIN_PROBES)
def test_declared_field_json_domain(solve, subject_session, probe):
    control, malformed = _declared_domain_pair(probe)
    # Test input acceptance independently of the archive report's other FRs.
    subject_session.call("solve", control)
    with pytest.raises(SubjectValueError):
        solve(malformed)


@pytest.mark.parametrize('requirement',['FR-06','FR-07','FR-09'],ids=['FR-06','FR-07','FR-09'])
def test_archive_roundtrip_merge_and_replay(solve, workdir, requirement):
    from functional_tests.P007.checks import key
    early={'id':'early','timestamp':'2026-01-01T00:00:00Z','content':'A'}
    late={'id':'late','timestamp':'2026-01-01T00:00:01Z','content':'界'}
    duplicate_content={'id':'other','timestamp':'2026-01-01T01:00:00+01:00','content':'A'}
    left=solve({'records':[late,early]});right=solve({'records':[early,duplicate_content]})
    queries={'lookup':[key('A'),key('界'),'0'*64],'range':{'start':'2026-01-01T00:00:00Z','end':'2026-01-01T00:00:01Z'}}
    merged_input={'archives':[left['archive'],right['archive']],'records':[dict(early)],'queries':queries}
    merged=solve(merged_input)
    archive(merged,merged_input,workdir,{'fr':requirement,'records':[late,early,early,duplicate_content,early]})
    roundtrip_input={'archive':merged['archive'],'queries':queries}
    reread=solve(roundtrip_input)
    archive(reread,roundtrip_input,workdir,{'fr':requirement,'records':[late,early,duplicate_content]})
    if requirement=='FR-06':
        assert [(e['key'],e['content']) for e in reread['lookup']]==[(e['key'],e['content']) for e in merged['lookup']]
        assert reread['range']==merged['range']
    elif requirement=='FR-09':
        # Content storage order is fixed; physical placement/report metadata may differ after re-encoding.
        assert [e['key'] for e in reread['index']['keys']]==[e['key'] for e in merged['index']['keys']]
        assert reread['range']==merged['range']
    self_merge_input={'archives':[merged['archive'],merged['archive']],'queries':queries}
    self_merged=solve(self_merge_input)
    archive(self_merged,self_merge_input,workdir,{'fr':requirement,'records':[late,early,duplicate_content]})
    if requirement=='FR-06':
        assert [(e['key'],e['content']) for e in self_merged['lookup']]==[(e['key'],e['content']) for e in merged['lookup']]
        assert self_merged['range']==merged['range']
    elif requirement=='FR-09':assert self_merged['range']==['early','other','late']


def test_archive_integrity_rejects_truncation(solve):
    import base64
    valid=solve({'records':[{'id':'r','timestamp':'2026-01-01T00:00:00Z','content':'payload'}]})
    raw=base64.b64decode(valid['archive'],validate=True)
    assert raw
    corrupted=base64.b64encode(raw[:-1]).decode('ascii')
    with pytest.raises(ValueError) as error:solve({'archive':corrupted})
    assert str(error.value).strip()


def test_archive_bytes_deterministic_for_same_input(solve):
    inp={'records':[{'id':'r','timestamp':'2026-01-01T00:00:00Z','content':'界'*20}], 'config':{'target_chunk_bytes':1}}
    assert solve(inp)['archive']==solve(copy.deepcopy(inp))['archive']


def test_duplicate_empty_content_deduplicates(solve):
    """FR-01 ingestion only: do not couple this regression to lookup/range queries."""
    from functional_tests.P007.checks import key
    inp = {'records': [
        {'id': 'empty-first', 'timestamp': '2026-01-01T00:00:00Z', 'content': ''},
        {'id': 'empty-second', 'timestamp': '2026-01-01T00:00:01Z', 'content': ''},
    ]}
    actual = solve(inp)
    assert [entry['key'] for entry in actual['index']['keys']] == [key('')]
    assert actual['stats']['duplicates'] == 1
