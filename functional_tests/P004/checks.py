"""Independent semantic checks for version 2.0; no generated code is imported."""
import math
from fractions import Fraction

def equivalent(actual, expected, tolerance=1e-9):
    if isinstance(expected,dict):
        assert isinstance(actual,dict) and set(expected)<=set(actual)
        for k,v in expected.items(): equivalent(actual[k],v,tolerance)
    elif isinstance(expected,list):
        assert isinstance(actual,list) and len(actual)==len(expected)
        for a,b in zip(actual,expected): equivalent(a,b,tolerance)
    elif type(expected) in (int,float):
        assert type(actual) in (int,float) and (type(actual) is int or math.isfinite(actual))
        assert type(expected) is int or math.isfinite(expected)
        assert abs(Fraction(actual)-Fraction(expected))<=Fraction(tolerance), (actual,expected)
    else: assert type(actual) is type(expected) and actual==expected, (actual,expected)

from packaging.version import Version
from packaging.specifiers import SpecifierSet
from functional_tests.shared.jsonutil import json_equal

def hook_logs(actual, expected):
    equivalent(actual,expected,0)
    for name,entries in expected.items():
        for got,want in zip(actual[name],entries):
            assert json_equal(got['args'],want['args']), 'Hook arguments changed the declared JSON value'

def plugin_reference(inp):
    plugins={p['name']:p for p in inp['plugins']};selected={};blocked=set();cycles=[]
    for n,p in plugins.items():
        grouped={}
        for r in p.get('requires',[]):grouped.setdefault(r['name'],[]).append(r['version'])
        deps=set()
        for interface,ranges in grouped.items():
            eligible=sorted(name for name,q in plugins.items() if any(v['name']==interface and all(SpecifierSet(s).contains(Version(v['version']),prereleases=True) for s in ranges) for v in q.get('provides',[])))
            if not eligible:blocked.add(n)
            else:deps.add(eligible[0])
        selected[n]=deps
    reach={}
    for n in plugins:
        seen={n};todo=[n]
        while todo:
            for d in selected[todo.pop()]:
                if d not in seen:seen.add(d);todo.append(d)
        reach[n]=seen
    done=set()
    for n in sorted(plugins):
        if n in done:continue
        group=sorted(m for m in plugins if m in reach[n] and n in reach[m]);done.update(group)
        if len(group)>1 or n in selected[n]:cycles.append(group);blocked.update(group)
    while True:
        added={n for n in plugins if selected[n]&blocked}-blocked
        if not added:break
        blocked.update(added)
    status={n:'skipped' for n in blocked};logs={n:[] for n in sorted(plugins)};order=[];failed=set()
    pending=set(plugins)-blocked
    while pending:
        cascade={n for n in pending if selected[n]&failed}
        for n in cascade:status[n]='skipped'
        pending-=cascade;failed.update(cascade)
        if not pending:break
        eligible=sorted(n for n in pending if selected[n]<=set(order))
        assert eligible
        n=eligible[0];p=plugins[n];pending.remove(n);status[n]='activated'
        for hook in ('pre_activate','activate','post_activate'):
            if hook not in p['hooks']:continue
            failure=hook in inp.get('failures',{}).get(n,{})
            logs[n].append({'hook':hook,'args':p.get('hook_args',{}).get(hook,{}),'result':'failed' if failure else 'ok'})
            if failure:status[n]='failed';failed.add(n);break
        if status[n]=='activated':order.append(n)
    for event in inp.get('events',[]):
        for n in order:
            p=plugins[n]
            if status[n]=='failed' or 'on_event' not in p['hooks']:continue
            failure='on_event' in inp.get('failures',{}).get(n,{})
            logs[n].append({'hook':'on_event','args':{'event':event,'declared':p.get('hook_args',{}).get('on_event',{})},'result':'failed' if failure else 'ok'})
            if failure:status[n]='failed'
    return {'activation_order':order,'status':dict(sorted(status.items())),'hook_log':logs,'cycles':sorted(cycles)}

def _complete_plugins(actual,input_data,workdir,args):
    expected=plugin_reference(input_data);equivalent(actual,expected,0)
    hook_logs(actual['hook_log'],expected['hook_log'])
    required_diagnostics=set()
    for plugin in input_data['plugins']:
        grouped={}
        for requirement in plugin.get('requires',[]):
            grouped.setdefault(requirement['name'],[]).append(requirement['version'])
        for interface,ranges in grouped.items():
            compatible=any(
                provision['name']==interface and all(
                    SpecifierSet(version).contains(Version(provision['version']),prereleases=True)
                    for version in ranges)
                for provider in input_data['plugins'] for provision in provider.get('provides',[]))
            if not compatible:
                required_diagnostics.add(plugin['name'])
    required_diagnostics.update(name for name,log in expected['hook_log'].items()
                                if any(entry['result']=='failed' for entry in log))
    for name in required_diagnostics:
        assert any(d['plugin']==name and d['message'].strip() for d in actual['diagnostics']), (
            'Missing diagnostic for an unsatisfied provider or executed hook failure',name)
    # Cycle membership and skipped status already explain a cycle-only failure.
    # The frozen contract does not require a second, nonempty diagnostic for it.
    # The empty-registry contract fixes an empty diagnostic list. A successful
    # nonempty registry may still report explanatory warnings.
    if not input_data['plugins']:
        assert actual['diagnostics']==[]


def _selected_dependencies(inp):
    selected = {}
    for plugin in inp['plugins']:
        grouped = {}
        for requirement in plugin.get('requires', []):
            grouped.setdefault(requirement['name'], []).append(requirement['version'])
        dependencies = set()
        for interface, ranges in grouped.items():
            eligible = sorted(provider['name'] for provider in inp['plugins'] if any(
                provision['name'] == interface and all(
                    SpecifierSet(version).contains(Version(provision['version']), prereleases=True)
                    for version in ranges) for provision in provider.get('provides', [])))
            if eligible:
                dependencies.add(eligible[0])
        selected[plugin['name']] = dependencies
    return selected


def plugins(actual,input_data,workdir,args):
    fr=args.get('fr')
    if not fr:return _complete_plugins(actual,input_data,workdir,args)
    expected=plugin_reference(input_data)
    if fr in ('FR-02','FR-09','FR-10'):equivalent(actual['status'],expected['status'],0)
    if fr=='FR-03':
        for plugin in input_data['plugins']:
            if plugin.get('requires'):
                assert actual['status'][plugin['name']]==expected['status'][plugin['name']]
    if fr in ('FR-04','FR-10'):equivalent(actual['activation_order'],expected['activation_order'],0)
    if fr=='FR-05':
        equivalent(actual['cycles'],expected['cycles'],0)
        affected={name for cycle in expected['cycles'] for name in cycle}
        selected=_selected_dependencies(input_data)
        while True:
            more={name for name,deps in selected.items() if deps & affected}-affected
            if not more:break
            affected.update(more)
        # A separate missing provider/lifecycle failure is not a cycle failure.
        assert all(actual['status'].get(name)=='skipped' for name in affected)
    if fr in ('FR-06','FR-10'):hook_logs(actual['hook_log'],expected['hook_log'])
    if fr=='FR-07':
        failed={name for name,entries in expected['hook_log'].items()
                if any(e['result']=='failed' and e['hook']!='on_event' for e in entries)}
        selected=_selected_dependencies(input_data)
        affected=set(failed)
        while True:
            more={name for name,deps in selected.items() if deps & affected}-affected
            if not more:break
            affected.update(more)
        for name in affected:
            assert actual['status'][name]==expected['status'][name]
            got=[(e['hook'],e['result']) for e in actual['hook_log'][name]]
            want=[(e['hook'],e['result']) for e in expected['hook_log'][name]]
            assert json_equal(got,want), 'Lifecycle failure/stop/dependent behavior differs'
    if fr=='FR-08':
        # Failure isolation concerns retained activations and event stopping.
        # Argument values belong to FR-06; activation ordering belongs to FR-04.
        assert set(actual['activation_order'])==set(expected['activation_order'])
        for name in expected['activation_order']:
            assert actual['status'][name]==expected['status'][name]
            got=[(e['hook'],e['result']) for e in actual['hook_log'][name] if e['hook']=='on_event']
            want=[(e['hook'],e['result']) for e in expected['hook_log'][name] if e['hook']=='on_event']
            assert json_equal(got,want), 'Event failure isolation/stopping differs'
    if fr=='FR-09':
        for declaration in args.get('diagnostics',[]):
            candidates=[d['message'] for d in actual['diagnostics'] if d['plugin']==declaration['plugin']]
            assert any(all(t in m for t in declaration['contains']) and m.strip() for m in candidates)
    if fr=='FR-10':
        names=sorted(p['name'] for p in input_data['plugins']);assert list(actual['status'])==list(actual['hook_log'])==names
        assert actual['diagnostics']==sorted(actual['diagnostics'],key=lambda d:(d['plugin'],d['level'],d['message']))
