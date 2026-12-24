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

import re,itertools,datetime
from packaging.version import Version
from packaging.specifiers import SpecifierSet
from functional_tests.shared.records import RequirementNotObserved

def requirement(text):
    m=re.fullmatch(r'([A-Za-z0-9][A-Za-z0-9._-]*)(.*)',text.strip());assert m
    return m[1],m[2].strip()

def clauses(text):return [s.strip().replace(' ','') for s in text.split(',') if s.strip()]

def plans(inp,roots=None,pins=None):
    registry=inp['registry'];roots=inp['roots'] if roots is None else roots;pins=inp.get('pins',{}) if pins is None else pins
    parsed=[requirement(r) for r in roots]
    if any(name not in registry for name,_ in parsed):return []
    names=sorted(registry);total=1
    for name in names:total*=len(registry[name])+1
    assert total<=131072,'Exhaustive oracle is intentionally restricted to small functional registries'
    valid=[]
    for vector in itertools.product(*[[None]+list(registry[name]) for name in names]):
        plan={name:ver for name,ver in zip(names,vector) if ver is not None};active=list(parsed);reachable={name for name,_ in parsed};pending=list(reachable)
        ok=True
        while pending:
            name=pending.pop()
            if name not in plan:ok=False;break
            for dep in registry[name][plan[name]]['dependencies']:
                d,s=requirement(dep);active.append((d,s))
                if d not in reachable:reachable.add(d);pending.append(d)
        if not ok or set(plan)!=reachable:continue
        active.extend((name,'=='+ver) for name,ver in pins.items() if name in reachable)
        if all(name in plan and SpecifierSet(spec).contains(Version(plan[name]),prereleases=True) for name,spec in active):valid.append((plan,active))
    return valid

def timestamp(raw):
    if raw is None:return (1,0)
    d=datetime.datetime.fromisoformat(raw.replace('Z','+00:00'))
    if d.tzinfo is None:d=d.replace(tzinfo=datetime.timezone.utc)
    epoch=datetime.datetime(1970,1,1,tzinfo=datetime.timezone.utc)
    delta=d-epoch
    return (0,(delta.days*86400+delta.seconds)*1000000+delta.microseconds)

def preferred(inp,valid):
    names=sorted(inp['registry']);allowed=inp.get('prerelease_allowed',{})
    def rank(item):
        plan=item[0];penalty=sum(Version(v).is_prerelease and not allowed.get(n,False) for n,v in plan.items())
        vector=tuple((1,Version(plan[n])) if n in plan else (0,Version('0')) for n in names)
        return -penalty,vector
    best_rank=max(rank(v) for v in valid);candidates=[v for v in valid if rank(v)==best_rank]
    def tie(item):
        plan=item[0]
        return tuple((timestamp(inp['registry'][n][plan[n]].get('released_at')),plan[n]) if n in plan else ((1,0),'') for n in names)
    return min(candidates,key=tie)

def cycle_groups(plan,registry):
    graph={n:{requirement(d)[0] for d in registry[n][v]['dependencies']} for n,v in plan.items()}
    def reach(start):
        seen={start};todo=[start]
        while todo:
            for n in graph[todo.pop()]:
                if n not in seen:seen.add(n);todo.append(n)
        return seen
    reaches={n:reach(n) for n in graph};groups=[];done=set()
    for n in sorted(graph):
        if n in done:continue
        group=sorted(m for m in graph if m in reaches[n] and n in reaches[m]);done.update(group)
        if len(group)>1 or n in graph[n]:groups.append(group)
    return sorted(groups)

def _complete_resolution(actual,input_data,workdir,args):
    valid=plans(input_data)
    if valid:
        plan,active=preferred(input_data,valid);assert actual['status']=='resolved'
        constraints={name:','.join(sorted(set(c for n,s in active if n==name for c in clauses(s)))) for name in sorted(plan)}
        assert actual['plan']==dict(sorted(plan.items())) and actual['constraints']==constraints
        assert actual['cycles']==cycle_groups(plan,input_data['registry']) and actual['conflicts']==[]
        if not input_data['roots']:assert actual['diagnostics']==[]
    else:
        assert actual['status']=='unsatisfiable'
        original=set(input_data['roots']);pinstrings={n+'=='+v:n for n,v in input_data.get('pins',{}).items()};conflicts=actual['conflicts']
        assert set(conflicts)<=original|set(pinstrings) and conflicts==sorted(set(conflicts)) and conflicts
        def feasible(candidate):
            roots=[r for r in candidate if r in original]
            pins={pinstrings[r]:input_data['pins'][pinstrings[r]] for r in candidate if r not in original}
            return bool(plans(input_data,roots,pins))
        assert not feasible(conflicts)
        assert all(feasible(conflicts[:i]+conflicts[i+1:]) for i in range(len(conflicts)))
        assert actual['diagnostics'] and all(s.strip() for s in actual['diagnostics'])


def _selected_metadata(actual, inp):
    if actual['status'] != 'resolved':
        raise RequirementNotObserved('No selected plan is available for this requirement')
    selected = actual['plan']
    if not all(n in inp['registry'] and v in inp['registry'][n] for n,v in selected.items()):
        raise RequirementNotObserved('Selected version metadata cannot be interpreted')
    return selected


def _feasible_selection(actual, valid):
    if not any(actual['plan'] == candidate[0] for candidate in valid):
        raise RequirementNotObserved('Preference cannot be observed without a complete feasible selected plan')


def _prerelease_penalty(plan, inp):
    return sum(Version(v).is_prerelease and not inp.get('prerelease_allowed',{}).get(n,False)
               for n,v in plan.items())


def resolution(actual,input_data,workdir,args):
    fr=args.get('fr')
    if not fr:return _complete_resolution(actual,input_data,workdir,args)
    valid=plans(input_data)
    if fr=='FR-05':
        if valid:assert actual['conflicts']==[];return
        original=set(input_data['roots']);pinstrings={n+'=='+v:n for n,v in input_data.get('pins',{}).items()};c=actual['conflicts']
        assert c and c==sorted(set(c)) and set(c)<=original|set(pinstrings)
        def feasible(candidate):
            return bool(plans(input_data,[r for r in candidate if r in original],{pinstrings[r]:input_data['pins'][pinstrings[r]] for r in candidate if r not in original}))
        assert not feasible(c) and all(feasible(c[:i]+c[i+1:]) for i in range(len(c)))
        return
    if fr=='FR-04':assert actual['status']==('resolved' if valid else 'unsatisfiable');return
    if fr=='FR-10':
        # Report consistency follows the returned branch; feasibility belongs to FR-04.
        if actual['status']=='unsatisfiable':
            assert actual['plan']==actual['constraints']=={} and actual['cycles']==[] and actual['conflicts']
            assert actual['diagnostics'] and all(s.strip() for s in actual['diagnostics'])
            return
        selected=_selected_metadata(actual,input_data);registry=input_data['registry']
        selected_active=[requirement(r) for r in input_data['roots']]
        selected_active.extend(requirement(d) for n,v in selected.items() for d in registry[n][v]['dependencies'])
        selected_active.extend((n,'=='+v) for n,v in input_data.get('pins',{}).items() if n in selected)
        selected_constraints={name:','.join(sorted(set(c for n,s in selected_active if n==name for c in clauses(s)))) for name in sorted(selected)}
        assert actual['constraints']==selected_constraints and actual['conflicts']==[]
        if not input_data['roots']:assert actual['plan']=={} and actual['cycles']==actual['diagnostics']==[]
        return
    if not valid:
        if fr=='FR-07':assert actual['status']=='unsatisfiable'
        else:raise RequirementNotObserved('This requirement has no selected-plan observation on infeasible input')
        return
    plan,active=preferred(input_data,valid)
    if fr=='FR-01':
        assert actual['status']=='resolved' and any(actual['plan']==v[0] for v in valid)
    if fr=='FR-08':
        _selected_metadata(actual,input_data);_feasible_selection(actual,valid)
        assert actual['plan']==plan
        assert list(actual['plan'])==sorted(actual['plan']) and list(actual['constraints'])==sorted(actual['constraints'])
    if fr=='FR-09':
        assert actual['status']=='resolved', 'Prereleases remain eligible when no stable complete plan exists'
        _feasible_selection(actual,valid)
        assert _prerelease_penalty(actual['plan'],input_data)==min(_prerelease_penalty(p,input_data) for p,_ in valid)
    if fr=='FR-03':
        selected=_selected_metadata(actual,input_data)
        reachable={requirement(r)[0] for r in input_data['roots']};pending=list(reachable)
        while pending:
            n=pending.pop()
            assert n in selected, 'Reachable package is missing'
            for dep in input_data['registry'][n][selected[n]]['dependencies']:
                child=requirement(dep)[0]
                if child not in reachable:reachable.add(child);pending.append(child)
        assert set(selected)==reachable, 'Plan includes an unreachable package'
    if fr=='FR-06':
        selected=_selected_metadata(actual,input_data);registry=input_data['registry']
        if not {requirement(r)[0] for r in input_data['roots']} <= set(selected):
            raise RequirementNotObserved('Requested roots are missing; there is no complete selected graph to assess')
        if not all(requirement(d)[0] in selected for n,v in selected.items() for d in registry[n][v]['dependencies']):
            raise RequirementNotObserved('Selected graph is not closed; its SCCs cannot yet be assessed')
        assert actual['cycles']==cycle_groups(selected,registry)
    if fr=='FR-07':
        _selected_metadata(actual,input_data)
        _feasible_selection(actual,plans(input_data,pins={}))
        for n,v in input_data.get('pins',{}).items():
            if n in actual['plan']:assert Version(actual['plan'][n])==Version(v)
