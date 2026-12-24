"""CSV source coordinates and typed transformations checked through stdlib CSV parsing."""
import csv, io
from performance_tests.shared.profile import Profile, Fixture, BaseChecker, require, equal, contained_report

PROFILES=(
    Profile('transforms','Ten-column CSV with quoted multiline fields and transforms',(25000,50000,100000),default=True,unit='rows',metadata={'target_seconds':5,'columns':10,'quoted_fraction':.05}),
    Profile('errors','Single-cell conversion errors mixed with valid rows',(10000,50000,100000),unit='rows',metadata={'target_seconds':None,'error_fraction':.1}),
    Profile('stress','Larger transformed CSV',(200000,),kind='stress',unit='rows',metadata={'target_seconds':None,'stress':True}),
)
NAMES=['id','qty','weight','enabled','day','label','region','notes','left','right']
TYPES=['int','int','float','bool','date','string','string','string','string','string']
def _input(profile_id,size):
    require(size>0); out=io.StringIO(newline=''); writer=csv.writer(out,lineterminator='\n');writer.writerow(NAMES)
    for i in range(size):
        writer.writerow([i, 'bad' if profile_id=='errors' and i%10==0 else i%17, '1.5','yes' if i%2 else 'no','2024-02-29',f' item {i} ','' if i%20==0 else 'east', 'a,"b"\n中文\u2028c' if i%20==0 else 'plain',f'L{i}',f'R{i}'])
    return {'csv':out.getvalue(),'schema':[{'name':n,'type':t,'required':n not in ('region',)} for n,t in zip(NAMES,TYPES)],'transforms':[{'type':'rename','column':'label','to':'title'},{'type':'default','column':'region','value':'world'},{'type':'cast','column':'qty','to':'string'},{'type':'derive','column':'pair','from':['left','right'],'separator':':'}]}

def build(profile_id,size,directory,seed):
    require(profile_id in {p.id for p in PROFILES});inp=_input(profile_id,size)
    return Fixture([inp],metadata={'rows':size,'columns':10,'csv_bytes':len(inp['csv'].encode()),'seed':seed})

def reference(inp):
    records=csv.reader(io.StringIO(inp['csv']),strict=True);equal(next(records),NAMES)
    rows=[];errors=[]
    for line,cells in enumerate(records,1):
        i=int(cells[0]); qty=cells[1].strip()
        if qty=='bad':
            errors.append({'row':line,'column':2,'name':'qty','code':'cast_failed'});continue
        rows.append({'id':i,'qty':str(int(qty)),'weight':float(cells[2]),'enabled':cells[3]=='yes','day':cells[4],'title':cells[5].strip(),'region':cells[6].strip() or 'world','notes':cells[7].strip(),'pair':cells[8].strip()+':'+cells[9].strip()})
    return {'columns':['id','qty','weight','enabled','day','title','region','notes','pair'],'rows':rows,'errors':errors}

class Checker(BaseChecker):
    def check(self,index,input_data,result):
        expected=reference(input_data); require(type(result) is dict)
        equal(result.get('columns'),expected['columns']);equal(result.get('rows'),expected['rows'])
        for row in result['rows']:
            require(type(row['id']) is int,'integer schema column was coerced to another runtime type')
            require(type(row['enabled']) is bool,'boolean schema column was coerced to a number')
        contained_report(result.get('errors'),expected['errors'])
        for error in result['errors']: require(type(error.get('message')) is str and bool(error['message'].strip()),'error cause is absent')

def checker(profile_id,size,directory,metadata):return Checker()
