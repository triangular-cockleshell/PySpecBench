import json
from functional_tests.shared.jsonutil import json_equal


def encoded(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'), sort_keys=True)


def static_warning_oracle(machine):
    reachable = {machine['initial']}
    while True:
        expanded = reachable | {t['to'] for t in machine['transitions'] if t['from'] in reachable}
        if expanded == reachable: break
        reachable = expanded
    states = sorted(set(machine['states']) - reachable)
    edges = sorted((t['from'], t['event'], t['to']) for t in machine['transitions'] if t['to'] not in reachable)
    return ['unreachable_state:' + encoded(s) for s in states] + ['unreachable_transition:' + encoded(list(t)) for t in edges]


def context_references(guard):
    if guard['op'] in ('and', 'or', 'not'):
        return set().union(*(context_references(g) for g in guard['operands']))
    return {v[8:] for v in (guard['left'], guard['right']) if type(v) is str and v.startswith('context.')}


def guard_value(guard, context):
    """Tiny interpreter used only for independent warning/small guard fixtures."""
    if context_references(guard) - context.keys(): return False
    op = guard['op']
    if op in ('and', 'or', 'not'):
        values = [guard_value(g, context) for g in guard['operands']]
        return all(values) if op == 'and' else any(values) if op == 'or' else not values[0]
    def value(v):
        return context[v[8:]] if type(v) is str and v.startswith('context.') else v
    left, right = value(guard['left']), value(guard['right'])
    if op in ('eq', 'neq'):
        equal = json_equal(left, right)
        return equal if op == 'eq' else not equal
    if op == 'contains':
        if type(left) is str: return type(right) is str and right in left
        if type(left) is list: return any(json_equal(v, right) for v in left)
        if type(left) is dict: return type(right) is str and right in left
        return False
    comparable = (type(left) in (int, float) and type(right) in (int, float)) or (type(left) is str and type(right) is str)
    if not comparable: return False
    if op == 'gt': return left > right
    if op == 'gte': return left >= right
    if op == 'lt': return left < right
    if op == 'lte': return left <= right
    raise AssertionError('Invalid trusted guard fixture')


def runtime_warning_oracle(input_data):
    machine = input_data['machine']; state = machine['initial']; context = {}; warnings = []
    transitions = {(t['from'], t['event']): t for t in machine['transitions']}
    for index, entry in enumerate(input_data['script']):
        context.update(entry.get('context_delta', {})); transition = transitions.get((state, entry['event']))
        if transition is None:
            warnings.append('unhandled_event:' + str(index) + ':' + encoded(entry['event']))
            continue
        guard = transition.get('guard')
        if guard is not None:
            missing = sorted(context_references(guard) - context.keys())
            warnings.extend('missing_context:' + str(index) + ':' + encoded(key) for key in missing)
            if missing or not guard_value(guard, context): continue
        state = transition['to']
    return warnings
def static_warnings(actual, input_data, workdir, args):
    assert json_equal(actual['validation']['errors'], [])
    assert json_equal(actual['validation']['warnings'], static_warning_oracle(input_data['machine']))


def runtime_warnings(actual, input_data, workdir, args):
    assert json_equal(actual['warnings'], runtime_warning_oracle(input_data))
