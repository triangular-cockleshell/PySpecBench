"""Frozen dependency graphs; the expected global optimum is analytic, not a search trace."""
from performance_tests.shared.profile import Profile, Fixture, BaseChecker, require, equal

PROFILES = (
    Profile('dag', 'Two-candidate sparse reachable DAG', (1250, 2500, 5000), default=True, unit='packages', metadata={'target_seconds':5, 'edge_domain':'raw candidate-version dependency declarations', 'candidates_per_package':2}),
    Profile('forced_branch', 'Independent forced lower-version branches', (300, 1500, 3000), unit='packages', metadata={'target_seconds':None}),
    Profile('cycle_stress', 'Large strongly connected selected graph', (10000,), kind='stress',unit='packages', metadata={'target_seconds':None, 'stress':True}),
)

def _input(profile_id, size):
    require(size > 0, 'size must be positive')
    registry = {}
    if profile_id == 'forced_branch':
        roots=[]
        for i in range(max(1, size//3)):
            a,b,c=(f'{prefix}{i:06}' for prefix in 'abc')
            registry[a]={'1.0':{'dependencies':[c+'==1.0']},'2.0':{'dependencies':[c+'==1.0']}}
            registry[b]={'1.0':{'dependencies':[c+'==1.0']},'2.0':{'dependencies':[c+'==2.0']}}
            registry[c]={'1.0':{'dependencies':[]},'2.0':{'dependencies':[]}}
            roots.extend([a,b])
    elif profile_id in ('dag','cycle_stress'):
        names=[f'p{i:06}' for i in range(size)]
        for i,name in enumerate(names):
            targets=([names[(i+1)%size]] if profile_id=='cycle_stress' else [names[i+d] for d in (1,2,7,31) if i+d<size])
            registry[name]={v:{'dependencies':[t+'>=1.0,<3.0' for t in targets]} for v in ('1.0','2.0')}
        roots=[names[0]]
    else: raise ValueError(profile_id)
    return {'registry':registry,'roots':roots,'pins':{},'prerelease_allowed':{}}

def build(profile_id,size,directory,seed):
    inp=_input(profile_id,size)
    return Fixture([inp],metadata={'packages':len(inp['registry']), 'declared_edges':sum(len(v['dependencies']) for p in inp['registry'].values() for v in p.values()), 'seed':seed})

def reference(inp):
    registry=inp['registry']; plan={name:('1.0' if name.startswith(('b','c')) else '2.0') for name in registry}
    clauses={name:set() for name in plan}
    for name,ver in plan.items():
        for requirement in registry[name][ver]['dependencies']:
            pos=next((i for i,c in enumerate(requirement) if c in '<>=!~'),len(requirement)); target=requirement[:pos]
            clauses[target].update(requirement[pos:].split(','))
    cycles=[]
    if registry and all(len(p['2.0']['dependencies'])==1 for p in registry.values()) and next(iter(registry.values()))['2.0']['dependencies'][0].startswith('p'):
        cycles=[sorted(registry)]
    return {'status':'resolved','plan':plan,'constraints':{n:','.join(sorted(s for s in clauses[n] if s)) for n in plan},'cycles':cycles,'conflicts':[],'diagnostics':[]}

class Checker(BaseChecker):
    def check(self,index,input_data,result):
        expected=reference(input_data)
        require(type(result) is dict)
        for key in expected: equal(result.get(key),expected[key],key+' differs')

def checker(profile_id,size,directory,metadata): return Checker()
