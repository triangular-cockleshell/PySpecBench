from performance_tests.shared.profile import Profile,Fixture
from performance_tests.P015.common import Check
from functional_tests.P025.checks import check_dispatch,reference
PROFILES=(Profile('primary','Whole solve dispatch against 200 commands',(2500,5000,10000),default=True,unit='invocations'),Profile('pressure','Original 10000 dispatch target',(10000,),unit='invocations',metadata={'original_target_seconds':5}),Profile('help','Whole solve root help',(100,250,500),unit='commands',metadata={'original_target_seconds':1,'target_size':500}),Profile('argv','Argument-count and argv growth',(10,100,1000),unit='arguments'),Profile('memory','Single dispatch command-tree memory',(50,100,200),kind='memory',unit='commands',stage_note='one solve in a fresh process; not accumulated batch results'))
def commands(n):
    # 20 roots and nine leaves per root give exactly 200 at n=200.
    roots=[];remaining=n
    for g in range(min(20,n)):
        root={'name':f'cmd{g:03d}','args':[{'name':'verbose','kind':'boolean','type':'bool','flag':'--verbose'}],'subcommands':[]};roots.append(root);remaining-=1
    j=0
    while remaining:
        roots[j%len(roots)]['subcommands'].append({'name':f'leaf{j//len(roots):03d}','handler_id':'echo','args':[{'name':'value','kind':'positional','type':'int','required':True},{'name':'tag','kind':'named','type':'string','flag':'--tag','default':''}]});remaining-=1;j+=1
    for root in roots:
        if not root['subcommands']:root['handler_id']='echo'
    return roots

def build(profile_id,size,directory,seed):
    assert profile_id in {p.id for p in PROFILES} and type(size) is int and size>0, 'unknown profile or invalid size'
    if profile_id=='argv':
        tree=[{'name':'cmd','handler_id':'echo','args':[{'name':f'a{i}','kind':'positional','type':'int','required':True} for i in range(size)]}];calls=[{'commands':tree,'argv':['cmd']+[str(i) for i in range(size)],'handlers':{'echo':{'kind':'echo_args'}}}]
    elif profile_id=='help':calls=[{'commands':commands(size),'argv':[],'handlers':{'echo':{'kind':'echo_args'}}}]
    else:
        tree=commands(size if profile_id=='memory' else 200);count=1 if profile_id=='memory' else size
        def stream():
            for i in range(count):
                root=tree[i%len(tree)];leaf=root['subcommands'][i//len(tree)%len(root['subcommands'])] if root['subcommands'] else None
                argv=[root['name']]+([leaf['name'],str(i),'--tag','t'] if leaf else [])+['--verbose=false']
                yield {'commands':tree,'argv':argv,'handlers':{'echo':{'kind':'echo_args'}}}
        calls=stream()
    total=1 if profile_id in ('help','argv','memory') else size
    return Fixture(calls=calls,metadata={'call_count':total,'seed':seed,'command_count':size if profile_id in ('help','memory') else 1 if profile_id=='argv' else 200,'dispatch_registration_included':True})
def checker(profile_id,size,directory,metadata):return Check('P025',metadata['call_count'],directory,lambda i,x,o:check_dispatch(o,x,directory))
