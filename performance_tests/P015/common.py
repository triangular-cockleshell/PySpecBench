"""Trusted performance checks. No generated implementation is imported here."""
from performance_tests.shared.checks import validate_output
from performance_tests.shared.profile import BaseChecker
from functional_tests.P015.oracle_util import assert_report_projection
from functional_tests.shared.jsonutil import json_equal

def equal(actual,expected): assert json_equal(actual,expected)
def subset(actual,expected): assert_report_projection(actual,expected)

class Check(BaseChecker):
    def __init__(self,task,total,directory,fn):
        self.task,self.total,self.directory,self.fn=task,total,directory,fn;self.seen=0
    def validate(self,inp,out):
        validate_output(self.task, out, inp, self.directory)
    def check(self,index,input_data,result):
        assert index==self.seen, 'missing or repeated timed call'
        self.validate(input_data,result);self.fn(index,input_data,result);self.seen+=1
    def finish(self): assert self.seen==self.total, 'missing timed output'
