from fractions import Fraction
from performance_tests.shared.profile import Profile,Fixture
from performance_tests.P015.common import Check,subset
PROFILES=(Profile('primary','Unique-line sparse replacements',(2500,5000,10000),default=True,unit='lines'),Profile('pressure','Original 10000-line comparison',(10000,),unit='lines',metadata={'original_target_seconds':5,'target_calibration':'uncalibrated'}),Profile('character_prefix','Character detail with long common prefix',(4096,65536,1048576),unit='total UTF8 bytes'),Profile('character_suffix','Character detail with long common suffix',(4096,65536,1048576),unit='total UTF8 bytes'))
def build(profile_id,size,directory,seed):
    assert profile_id in {p.id for p in PROFILES} and type(size) is int and size>0, 'unknown profile or invalid size'
    if profile_id.startswith('character_'):
        assert size>=8 and size%2==0;length=size//2-1;common='a'*(length//2)+'b'*(length-1-length//2)
        old,new=(common+'c',common+'d') if profile_id.endswith('prefix') else ('c'+common,'d'+common)
        options={'diff_mode':'line_plus_char','context_lines':3,'similarity_threshold':.6,'case_sensitive':True}
    else:
        old='\n'.join(f'line {i:06d} tokenA tokenB' for i in range(size));new='\n'.join(f'{"changed" if i%10==0 else "line"} {i:06d} tokenA tokenB' for i in range(size));options={'diff_mode':'line','context_lines':3,'similarity_threshold':.6,'case_sensitive':True}
    return Fixture(calls=[{'old_text':old+'\n','new_text':new+'\n','options':options}],metadata={'call_count':1,'seed':seed,'input_utf8_bytes':len(old.encode())+len(new.encode())+2})
def rnd(a,b):return float(round(Fraction(a,b),6))
def expected(inp):
    a=inp['old_text'].splitlines();b=inp['new_text'].splitlines();n=len(a);blocks=[]
    if inp['options']['diff_mode']=='line_plus_char':
        old,new=a[0],b[0];L=len(old);prefix=old[0]==new[0];p=L-1 if prefix else 0
        pieces=[]
        def piece(t,s,e):return {'type':t,'old_start':s,'old_end':e,'new_start':s,'new_end':e,'old_text':old[s:e],'new_text':new[s:e]}
        if prefix:pieces=[piece('equal',0,L-1),piece('replace',L-1,L)]
        else:pieces=[piece('replace',0,1),piece('equal',1,L)]
        return {'diff_blocks':[{'old_start':0,'old_end':1,'new_start':0,'new_end':1,'changes':[{'type':'replace','old_lines':a,'new_lines':b,'char_diffs':[{'old_line':0,'new_line':0,'changes':pieces}]}]}],'stats':{'added':0,'removed':0,'changed':1,'unchanged':0,'blocks':1},'similarity':{'overall':0.0,'exact_line_match':0.0,'token_overlap':0.0}}
    changed=list(range(0,n,10))
    for pos in changed:
        start=max(0,pos-3);end=min(n,pos+4);changes=[]
        if start<pos:changes.append({'type':'equal','old_lines':a[start:pos],'new_lines':b[start:pos],'char_diffs':[]})
        changes.append({'type':'replace','old_lines':[a[pos]],'new_lines':[b[pos]],'char_diffs':[]})
        if pos+1<end:changes.append({'type':'equal','old_lines':a[pos+1:end],'new_lines':b[pos+1:end],'char_diffs':[]})
        blocks.append({'old_start':start,'old_end':end,'new_start':start,'new_end':end,'changes':changes})
    # Tiny n=1 has no unchanged 'line' token in new text.
    old_words=set(inp['old_text'].split());new_words=set(inp['new_text'].split())
    return {'diff_blocks':blocks,'stats':{'added':0,'removed':0,'changed':len(changed),'unchanged':n-len(changed),'blocks':len(blocks)},'similarity':{'overall':rnd(n-len(changed),n),'exact_line_match':rnd(n-len(changed),n),'token_overlap':rnd(len(old_words&new_words),len(old_words|new_words))}}
def checker(profile_id,size,directory,metadata):return Check('P019',1,directory,lambda i,x,o:subset(o,expected(x)))
