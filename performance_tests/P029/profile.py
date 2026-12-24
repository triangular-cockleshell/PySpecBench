"""Batch money operations; IPC/call-loop costs are not multiplied a million times."""
from fractions import Fraction
from performance_tests.shared.profile import Profile, Fixture, require, equal
from performance_tests.P028.support import Checked, positive

PROFILES=[Profile('arithmetic','Batch add and multiply',(50000,100000,250000),default=True,unit='operations'),
          Profile('million_arithmetic','Original million-operation scale',(1000000,),kind='stress',metadata={'workload_class':'stress','original_target_seconds':10}),
          Profile('allocation','Signed allocation',(25000,50000,100000)),
          Profile('conversion','Exact conversion lookups',(2500,5000,10000),metadata={'rates_per_operation':4,'original_target_seconds':2})]


def amount(minor):
    return ('-' if minor<0 else '')+f'{abs(minor)//100}.{abs(minor)%100:02d}'


def build(profile_id,size,directory,seed):
    positive(size);require(profile_id in {p.id for p in PROFILES})
    money=lambda minor,currency='USD':{'amount':amount(minor),'currency':currency}
    if profile_id=='allocation':ops=[{'op':'allocate','amount':money(-123456789),'parts':size,'rule':'half_even'}]
    elif profile_id=='conversion':
        rates={'USD/EUR':'0.875','EUR/GBP':'0.8','USD/GBP':'0.7','GBP/JPY':'190'}
        ops=[{'op':'convert','amount':money(i-5000),'to':'EUR','rates':dict(rates),'rule':'half_even'} for i in range(size)]
    else:
        ops=[]
        for i in range(size):
            minor=(i%1000000)-500000
            if i%2==0:ops.append({'op':'add','a':money(minor),'b':money(101)})
            else:ops.append({'op':'mul','amount':money(minor),'scalar':'1.5','rule':'half_even'})
    return Fixture([{'operations':ops,'default_rule':'half_even'}],metadata={'profile_id':profile_id,'size':size})


def round_even(value):
    sign=-1 if value<0 else 1; num=abs(value.numerator);den=value.denominator;q,r=divmod(num,den)
    return sign*(q+int(2*r>den or (2*r==den and q%2==1)))


class Checker(Checked):
    def check(self,index,source,result):
        self.accept(index,source,result);equal(len(result['results']),len(source['operations']))
        for op,out in zip(source['operations'],result['results']):
            name=op['op'];equal(out['op'],name)
            parse=lambda m:Fraction(m['amount'])*100
            if name=='allocate':
                total=int(parse(op['amount']));n=op['parts'];base=round_even(Fraction(total,n));equal(len(out['parts']),n)
                for i,part in enumerate(out['parts']):equal(part,{'amount':amount(base+(total-n*base if i==0 else 0)),'currency':'USD'})
            else:
                if name=='add':minor=int(parse(op['a'])+parse(op['b']));currency='USD'
                elif name=='mul':minor=round_even(parse(op['amount'])*Fraction(op['scalar']));currency='USD'
                else:minor=round_even(parse(op['amount'])*Fraction(op['rates']['USD/EUR']));currency='EUR'
                equal(out['value'],{'amount':amount(minor),'currency':currency})


def checker(profile_id,size,directory,metadata):return Checker('P029',directory,metadata)
