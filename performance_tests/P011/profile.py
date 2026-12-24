"""Reverse Dijkstra distances and canonical full-path reconstruction, not an A* trace."""
import heapq,random
from array import array
from fractions import Fraction
from performance_tests.shared.profile import Profile, Fixture, BaseChecker, require, equal

PROFILES=(
    Profile('weighted','Seeded weighted grid with 15 percent obstacles',(250,500,1000),default=True,unit='grid side',metadata={'target_seconds':5,'obstacle_fraction':.15,'entry_costs':[1,9],'diagonal':False}),
    Profile('ties','Uniform-cost full-sequence lexicographic ties',(250,500,1000),unit='grid side',metadata={'target_seconds':None}),
    Profile('maze','Single serpentine corridor',(125,250,500),unit='grid side',metadata={'target_seconds':None}),
    Profile('diagonal_stress','Larger weighted eight-neighbor map',(1500,),kind='stress',unit='grid side',metadata={'target_seconds':None,'stress':True,'diagonal_cost':1.5}),
)
def _input(profile_id,size,seed):
    rng=random.Random(seed)
    if profile_id=='ties':grid=[[1]*size for _ in range(size)]
    elif profile_id=='maze':
        grid=[[1 if r%2==0 or c==(size-1 if (r//2)%2==0 else 0) else 0 for c in range(size)] for r in range(size)]
        endrow=size-1 if (size-1)%2==0 else size-2;endcol=size-1 if (endrow//2)%2==0 else 0
        return {'grid':grid,'start':[0,0],'goal':[endrow,endcol]}
    else:
        grid=[[0 if rng.random()<.15 else rng.randrange(1,10) for _ in range(size)] for _ in range(size)]
        for c in range(size):grid[0][c]=3
        for r in range(size):grid[r][-1]=3
    return {'grid':grid,'start':[0,0],'goal':[size-1,size-1],'options':{'diagonal_moves':profile_id=='diagonal_stress','diagonal_cost':1.5}}

def build(profile_id,size,directory,seed):
    require(profile_id in {p.id for p in PROFILES});inp=_input(profile_id,size,seed)
    return Fixture([inp],metadata={'cells':size*size,'blocked':sum(v==0 for row in inp['grid'] for v in row),'seed':seed})

def reference(inp):
    grid=inp['grid'];rows=len(grid);cols=len(grid[0]);goal=tuple(inp['goal']);start=tuple(inp['start']);options=inp.get('options',{})
    diagonal=options.get('diagonal_moves',False);mult=Fraction(options.get('diagonal_cost',1));scale=mult.denominator if diagonal else 1
    moves=[(-1,0),(0,-1),(0,1),(1,0)]+([(-1,-1),(-1,1),(1,-1),(1,1)] if diagonal else [])
    infinity=2**63-1;dist=array('q',[infinity])*(rows*cols);gid=goal[0]*cols+goal[1];dist[gid]=0;heap=[(0,goal[0],goal[1])]
    while heap:
        cost,r,c=heapq.heappop(heap)
        if cost!=dist[r*cols+c]:continue
        for dr,dc in moves:
            nr,nc=r+dr,c+dc
            if 0<=nr<rows and 0<=nc<cols and grid[nr][nc]:
                step=grid[r][c]*(mult.numerator if dr and dc else scale);new=cost+step;ni=nr*cols+nc
                if new<dist[ni]:dist[ni]=new;heapq.heappush(heap,(new,nr,nc))
    path=[list(start)];r,c=start
    require(dist[r*cols+c]!=infinity,'generator failed to ensure a route')
    while (r,c)!=goal:
        choices=[]
        for dr,dc in moves:
            nr,nc=r+dr,c+dc
            if 0<=nr<rows and 0<=nc<cols and grid[nr][nc]:
                step=grid[nr][nc]*(mult.numerator if dr and dc else scale)
                if step+dist[nr*cols+nc]==dist[r*cols+c]:choices.append((nr,nc))
        require(bool(choices));r,c=min(choices);path.append([r,c])
    cost=Fraction(dist[start[0]*cols+start[1]],scale)
    return {'no_path':False,'path':path,'path_length':len(path),'steps':len(path)-1,'total_cost':int(cost) if cost.denominator==1 else float(cost)}

class Checker(BaseChecker):
    def check(self,index,input_data,result):
        expected=reference(input_data)
        for key,value in expected.items():equal(result.get(key),value,key+' differs')
        explored=result.get('explored_count');require(type(explored) is int and 0<=explored<=sum(v>0 for row in input_data['grid'] for v in row),'invalid explored unique-cell count')
def checker(profile_id,size,directory,metadata):return Checker()
