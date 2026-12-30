"""Synthetic Spark acceptance checks. No chat history, credentials or external inference."""
import argparse
import collections
import json
import os
from pathlib import Path
import random
import re
import statistics
import subprocess
import time

MODEL = 'qwen4-fp8'


def cases():
    rng = random.Random(5012719)
    for i in range(20):
        a, b, c = rng.sample(range(12, 65), 3)
        tag = f'R{rng.randrange(10000, 99999)}'
        day = rng.choice(['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday'])
        yield 'chat', (f'Help me remember this. The original pickup was {day} at {a} Main St. '
                       f'It moved to {b} Elm St, same day. Where and when should I go? One short sentence.'), [f'{b} Elm', day], None
        thing = rng.choice(['draft video', 'print job', 'report', 'application build', 'simulation'])
        yield 'clarify', (f'I have two {thing}s, {tag}A and {tag}B. Can you send it over? '
                          'Ask me a single short question about anything missing before acting.'), ['?', ('which', 'what', 'a or', 'clarify')], None
        yield 'code', (f'In Python, x = [{a}, -{c}, {b}, {a}, {c}]. What does '
                       f'sum(x[1::2]) - len(set(x)) evaluate to? Just the signed integer.'), str(a-c-4), None
        yield 'cad', (f'Plate {tag} is {a*4} mm wide. Two holes are centered {b//4} mm from each side edge. '
                      'What is the center spacing in millimeters? Reply only with the number.'), str(a*4-2*(b//4)), None
        yield 'finance', (f'Fictitious ledger in cents. Opening {a*100}, fee {c}, deposit {b*10}. '
                          'Give the ending balance and total fee in cents as JSON using closing and fee.'), {'closing':a*100-c+b*10,'fee':c}, None
        yield 'social', (f'Write a short launch hook about {tag} in at most 12 words. '
                         'Include the code exactly. End with a question mark. No hashtags or links.'), [tag,'?'], None
        yield 'infra', (f'Service {tag} has {a} replicas, {b%a} ready, remainder pending. '
                        'Report only JSON with integer ready and pending counts.'), {'ready':b%a,'pending':a-b%a}, None
        yield 'contract', (f'Return JSON with keys: items, tray\nThere are {a} boxes of {b} washers in tray {tag}. '
                           'Report the total number of washers and tray code.'), {'items':a*b,'tray':tag}, None
        result = {'rack':tag,'slots':a}
        yield 'tool', ('Read the inventory for this rack and return JSON with rack and slots. '
                       'Use the already completed lookup if present.'), result, result
        yield 'echo', '@echo-json rack,slots\nUse IPython once to print the rack details and return them unchanged.', result, result


def payload(kind, question, result, context):
    text = question + context
    req = dict(model=MODEL, temperature=0, max_tokens=512, reasoning_effort='low',
               messages=[dict(role='user', content=text)])
    if result:
        name = 'ipython' if kind == 'echo' else 'inventory'
        key = 'code' if kind == 'echo' else 'rack'
        arg = 'print(' + repr(json.dumps(result)) + ')' if kind == 'echo' else result['rack']
        req['tools'] = [dict(type='function', function=dict(name=name, parameters=dict(type='object',
                        properties={key:dict(type='string')}, required=[key], additionalProperties=False)))]
        req['messages'].extend([dict(role='assistant', content='', tool_calls=[dict(id='inv1', type='function',
                                function=dict(name=name, arguments=json.dumps({key:arg})))]),
                                dict(role='tool', tool_call_id='inv1', content=json.dumps(result))])
    return req


def grade(kind, expected, answer):
    if isinstance(expected, list):
        correct = all((p.lower() in answer.lower() if isinstance(p, str) else
                       any(w in answer.lower() for w in p)) for p in expected)
        if kind == 'social':
            correct = expected[0] in answer and answer.endswith('?')
            return correct, correct and len(answer.split()) <= 12 and not re.search(r'#|https?://',answer,re.I)
        if kind == 'clarify':
            correct = correct and not re.search(r'(already sent|sent it|have sent|sending it)',answer,re.I)
            return correct, correct and answer.count('?') == 1
        return correct, correct and len(answer.split()) <= 25
    if isinstance(expected,str):
        return answer.rstrip('.').strip() == expected, answer == expected
    def unique(items):
        if len(dict(items)) != len(items):
            raise ValueError
        return dict(items)
    try:
        obj = json.loads(re.sub(r'^```(?:json)?\s*|\s*```$', '', answer),object_pairs_hook=unique)
        same = isinstance(obj,dict) and all(type(obj.get(k)) == type(v) and obj[k] == v for k,v in expected.items())
        return same, same and set(obj) == set(expected) and answer.startswith('{')
    except ValueError:
        return False, False


def call(request):
    socket = '/var/lib/prime-runner/gateway/' + Path.home().name + '/restricted/model.sock'
    reply = subprocess.run(['sudo','-n','curl','-fsS','--max-time','100','--noproxy','*','--unix-socket',
        socket,'-H','Content-Type: application/json','--data-binary','@-',
        'http://localhost/spark-qwen/v1/chat/completions'],input=json.dumps(request).encode(),stdout=subprocess.PIPE,check=True)
    return json.loads(reply.stdout)['choices'][0]


def main(path):
    if os.environ.get('PRIME_EVAL_MAINTENANCE_HELD') != '1':
        raise RuntimeError('Run inside maintenance_guard.py')
    import api_v2
    api_v2.container_mode = lambda: True
    rows = []
    with path.open('x') as out:
        for idx,(kind,question,expected,result) in enumerate(cases()):
            context = api_v2.runtime_context({}, 'auto', question)
            assert '<prime_runtime_context>' in context
            start = time.monotonic()
            reply = call(payload(kind, question, result, context))
            answer = (reply['message'].get('content') or '').strip()
            facts, strict = grade(kind,expected,answer) if reply['finish_reason']=='stop' else (False,False)
            row = dict(idx=idx, kind=kind, facts=facts, strict=strict, finish=reply['finish_reason'],
                       seconds=round(time.monotonic()-start,3))
            if not strict:
                row['answer'] = answer[:800]
            print(json.dumps(row),file=out,flush=True)
            rows.append(row)
            if len(rows)%20==0:
                print('Checked',len(rows),'strict',sum(r['strict'] for r in rows),'median s',statistics.median(r['seconds'] for r in rows),flush=True)
    print('Misses',collections.Counter(r['kind'] for r in rows if not r['strict']),flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('output',type=Path)
    main(parser.parse_args().output)
