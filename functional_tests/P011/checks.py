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

import heapq
from functional_tests.shared.records import RequirementNotObserved

def route_reference(inp):
    g=inp['grid']; start=tuple(inp['start']);goal=tuple(inp['goal']);opts=inp.get('options',{})
    if not g[start[0]][start[1]] or not g[goal[0]][goal[1]]: return None,None
    diagonal=opts.get('diagonal_moves',False); factor=Fraction(opts.get('diagonal_cost',1.0))
    best={start:(Fraction(0),(start,))}; q=[(Fraction(0),(start,),start)]
    while q:
        cost,path,pos=heapq.heappop(q)
        if best[pos]!=(cost,path):continue
        if pos==goal:return [list(v) for v in path],cost
        for dr in (-1,0,1):
            for dc in (-1,0,1):
                if (dr,dc)==(0,0) or (dr and dc and not diagonal):continue
                r,col=pos[0]+dr,pos[1]+dc
                if not (0<=r<len(g) and 0<=col<len(g[0]) and g[r][col]>0):continue
                nxt=(r,col); candidate=(cost+g[r][col]*(factor if dr and dc else 1),path+(nxt,))
                if nxt not in best or candidate<best[nxt]:
                    best[nxt]=candidate;heapq.heappush(q,(candidate[0],candidate[1],nxt))
    return None,None

def _complete_route(actual,input_data,workdir,args):
    path,cost=route_reference(input_data)
    assert actual['path']==path and actual['no_path']==(path is None)
    if path is None:return
    assert len({tuple(v) for v in path})==len(path)
    reported=actual['total_cost']; tolerance=max(Fraction(1,10**9),abs(cost)/10**12)
    assert abs(Fraction(reported)-cost)<=Fraction(tolerance)
    if cost.denominator in (1,2):assert Fraction(reported)==cost


def observed_path_cost(actual, input_data):
    """Validate a concrete path without imposing the independent tie rule."""
    path = actual['path']
    if path is None or actual['no_path']:
        raise RequirementNotObserved('The subject returned no path for a reachable route')
    grid = input_data['grid']
    assert path and path[0] == input_data['start'] and path[-1] == input_data['goal']
    assert len({tuple(cell) for cell in path}) == len(path), 'Path contains a cycle'
    options = input_data.get('options', {})
    factor = Fraction(options.get('diagonal_cost', 1))
    total = Fraction(0)
    for index, (row, col) in enumerate(path):
        assert 0 <= row < len(grid) and 0 <= col < len(grid[0]), 'Path leaves the grid'
        assert grid[row][col] > 0, 'Path enters an obstacle'
        if index:
            dr, dc = abs(row-path[index-1][0]), abs(col-path[index-1][1])
            assert max(dr, dc) == 1 and (dr or dc), 'Path uses a non-neighbor move'
            diagonal = bool(dr and dc)
            assert not diagonal or options.get('diagonal_moves', False), 'Disabled diagonal used'
            total += grid[row][col] * (factor if diagonal else 1)
    return total


def reported_cost(actual, cost):
    reported = actual['total_cost']
    if reported is None:
        raise RequirementNotObserved('The subject omitted the reported path cost')
    assert abs(Fraction(reported)-cost) <= max(Fraction(1,10**9),abs(cost)/10**12)
    if cost.denominator in (1,2):
        assert Fraction(reported) == cost


def route(actual,input_data,workdir,args):
    fr=args.get('fr')
    if not fr:return _complete_route(actual,input_data,workdir,args)
    path,cost=route_reference(input_data)
    if fr in ('FR-02','FR-03'):
        assert path is not None, 'Trusted fixture must have a reachable route'
        # Movement, global optimality and full-path ties are separate rules.
        observed = observed_path_cost(actual,input_data)
        if fr=='FR-03':
            assert observed == cost, 'The returned path is not least-cost'
        reported_cost(actual,observed)
    if fr=='FR-06':
        assert path is not None, 'Trusted tie fixture must have a reachable route'
        try:
            observed=observed_path_cost(actual,input_data)
        except AssertionError as error:
            raise RequirementNotObserved('A valid least-cost path is required to observe the tie rule') from error
        if observed != cost:
            raise RequirementNotObserved('A non-optimal path does not expose the equal-cost tie decision')
        assert actual['path']==path, 'Full-sequence lexicographic tie rule violated'
    if fr=='FR-04':
        assert actual['no_path'] is True and all(actual[k] is None for k in ('path','total_cost','path_length','steps'))
        a,b=input_data['start'],input_data['goal'];g=input_data['grid']
        if not g[a[0]][a[1]] or not g[b[0]][b[1]]:assert actual['explored_count']==0
    if fr=='FR-05':equivalent(actual,{'path':[input_data['start']],'total_cost':0,'path_length':1,'steps':0,'no_path':False,'explored_count':0},0)
    if fr=='FR-09':
        assert 0<=actual['explored_count']<=sum(c>0 for row in input_data['grid'] for c in row)
        if path is not None:
            if actual['path'] is None:
                raise RequirementNotObserved('No returned path from which to verify length and steps')
            assert actual['path_length']==len(actual['path']) and actual['steps']==actual['path_length']-1
