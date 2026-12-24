from performance_tests.shared.profile import Profile,Fixture,require,equal,contained_report
from performance_tests.P028.support import Checked,positive

PROFILES=[Profile('events','Eight-cache coherence event stream',(25000,50000,100000),default=True,unit='events'),
          Profile('address_memory','Address-state growth at fixed events',(64,4096,65536),kind='memory',unit='addresses',
                  metadata={'memory_scope':'total process observation; no exact auxiliary subtraction'})]


def build(profile_id,size,directory,seed):
    positive(size);require(profile_id in {p.id for p in PROFILES})
    addresses=(4096 if size>=4096 else max(1,size//8)) if profile_id=='events' else size
    count=size if profile_id=='events' else max(100000,addresses) if size>=64 else size*8
    events=[{'t':i,'cache':(i//addresses)%8,'op':('read','read','write','evict')[(i//addresses)%4],'address':f'a{i%addresses:07d}'} for i in range(count)]
    return Fixture([{'num_caches':8,'events':events}],metadata={'profile_id':profile_id,'size':size})


class Checker(Checked):
    def check(self,index,source,result):
        self.accept(index,source,result)
        from functional_tests.P035.checks import reference
        expected=reference(source)
        contained_report(result['trace'],expected['trace']);equal(result['final_states'],expected['final_states'])
        contained_report(result['stats'],expected['stats']);equal(result['violations'],[])


def checker(profile_id,size,directory,metadata):return Checker('P035',directory,metadata)
