"""Whole repository scan including SCC; no unsupported parser-only claim."""
from performance_tests.shared.profile import Profile,Fixture,require,equal,contained_report
from performance_tests.P028.support import Checked,positive

PROFILES=[Profile('repository','Fixed 5000-byte files and SCC graph',(500,1000,2000),default=True,unit='files',
                    stage_note='whole solve: filesystem walk, AST, resolution, classification and SCC',
                    metadata={'bytes_per_file':5000,'independent_parse_and_scc_targets':'unavailable'}),
          Profile('graph_density','Fixed modules, four local edges each',(500,1000,2000),unit='files')]


def targets(i,size,wide):
    start=(i//10)*10;length=min(10,size-start)
    within=[start+(i-start+step)%length for step in ((1,2,3,4) if wide else (1,))]
    return within


def build(profile_id,size,directory,seed):
    positive(size);require(profile_id in {p.id for p in PROFILES});root=directory/'tree';root.mkdir(parents=True,exist_ok=True)
    for i in range(size):
        lines=[f'import m{target:05d}' for target in targets(i,size,profile_id=='graph_density')]
        lines+=['import json','import math','import benchmark_external_dependency']
        lines+=[f'v{k:03d} = {k}' for k in range(128)]
        content=('\n'.join(lines)+'\n').encode('ascii');require(len(content)<4998)
        content+=b'#'+b'x'*(5000-len(content)-2)+b'\n';equal(len(content),5000)
        (root/f'm{i:05d}.py').write_bytes(content)
    return Fixture([{'root':'tree','options':{'include_tests':True}}],metadata={'profile_id':profile_id,'size':size})


class Checker(Checked):
    def check(self,index,source,result):
        self.accept(index,source,result);size=self.metadata['size'];wide=self.metadata['profile_id']=='graph_density';edges=[];modules=[]
        for i in range(size):
            name=f'm{i:05d}';local=targets(i,size,wide)
            for line,target in enumerate(local,1):edges.append({'importer':name,'imported':f'm{target:05d}','line':line,'alias':f'm{target:05d}','classification':'local'})
            for line,target in enumerate(('json','math','benchmark_external_dependency'),len(local)+1):
                edges.append({'importer':name,'imported':target,'line':line,'alias':target,'classification':'external' if line==len(local)+3 else 'stdlib'})
            modules.append({'name':name,'path':f'tree/{name}.py','is_package':False,'imports_local':len(local),'imports_stdlib':2,'imports_external':1,'has_errors':False})
            try:require((self.directory/'tree'/f'{name}.py').stat().st_size==5000,'Repository file size changed')
            except (FileNotFoundError,NotADirectoryError,IsADirectoryError) as error:raise AssertionError('Submitted code removed or replaced a repository file: '+name) from error
        edges.sort(key=lambda r:(r['importer'],r['imported'],r['line']))
        contained_report(result['modules'],modules);contained_report(result['edges'],edges);equal(result['errors'],[])
        cycles=[[f'm{i:05d}' for i in range(start,min(start+10,size))] for start in range(0,size,10)]
        equal(result['cycles'],cycles)
        contained_report(result['summary'],{'files':size,'modules':size,'edges':len(edges),'cyclic_modules':size,
                                           'counts':{'local':sum(len(targets(i,size,wide)) for i in range(size)),'stdlib':2*size,'external':size}})
    def finish(self):
        super().finish()
        # Reconstructing expected bytes is bounded by one file at a time.
        size=self.metadata['size'];wide=self.metadata['profile_id']=='graph_density'
        for i in range(size):
            lines=[f'import m{target:05d}' for target in targets(i,size,wide)]+['import json','import math','import benchmark_external_dependency']+[f'v{k:03d} = {k}' for k in range(128)]
            raw=('\n'.join(lines)+'\n').encode('ascii');raw+=b'#'+b'x'*(5000-len(raw)-2)+b'\n'
            from functional_tests.shared.artifacts import read_subject_bytes
            actual=read_subject_bytes(self.directory,f'tree/m{i:05d}.py')
            equal(actual,raw,'Repository file was modified')


def checker(profile_id,size,directory,metadata):return Checker('P032',directory,metadata)
