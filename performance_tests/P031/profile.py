from performance_tests.shared.profile import Profile, Fixture, equal, require, contained_report
from performance_tests.P028.support import Checked, positive

PROFILES=[Profile('events','Indexed guarded state-machine events',(25000,50000,100000),default=True,unit='events'),
          Profile('wide_machine','Machine validation and sparse transition lookup',(128,256,512),unit='states')]


def build(profile_id,size,directory,seed):
    positive(size);require(profile_id in {p.id for p in PROFILES})
    states=min(512,max(2,size)) if profile_id=='events' else size
    names=[f's{i:04d}' for i in range(states)]
    transitions=[]
    for i,name in enumerate(names):
        for j in range(4):
            transitions.append({'from':name,'to':names[(i+j+1)%states],'event':f'e{j}',
                                'guard':None if j==0 else {'op':'eq','left':'context.allow','right':True},'log':f'event-{j}'})
    count=size if profile_id=='events' else 1000
    script=[{'event':f'e{i%4}','context_delta':{'allow':i%3!=0}} for i in range(count)]
    return Fixture([{'machine':{'name':'fixed','initial':names[0],'states':names,'transitions':transitions},'script':script}],metadata={'profile_id':profile_id,'size':size})


class Checker(Checked):
    def check(self,index,source,result):
        self.accept(index,source,result);n=len(source['machine']['states']);state=0;visited=[0];seen={0}
        equal(len(result['history']),len(source['script']))
        for i,(event,out) in enumerate(zip(source['script'],result['history'])):
            j=i%4;allowed=j==0 or i%3!=0;before=state
            if allowed:
                state=(state+j+1)%n
                if state not in seen:seen.add(state);visited.append(state)
            contained_report(out,{'event':f'e{j}','state_before':f's{before:04d}','state_after':f's{state:04d}',
                                  'transitioned':allowed,'guard_evaluated':j!=0,'guard_result':None if j==0 else allowed,
                                  'reason':'ok' if allowed else 'guard_false','log':f'event-{j}' if allowed else None})
        equal(result['final_state'],f's{state:04d}');equal(result['visited_states'],[f's{i:04d}' for i in visited])
        equal(result['warnings'],[]);contained_report(result['validation'],{'errors':[],'warnings':[]})


def checker(profile_id,size,directory,metadata):return Checker('P031',directory,metadata)
