"""Audit the acceptance run separately from the original grading. Never print replies."""
import argparse
import collections
import json
from pathlib import Path
import statistics

from qwen4_acceptance import cases, grade


def embedded_match(row, expected):
    """Diagnostic only. A fenced object with trailing prose still fails the strict check."""
    if row['finish'] != 'stop' or not isinstance(expected, dict):
        return False
    text = row.get('answer', '').strip()
    if not text.startswith(('```json', '```\n', '{')):
        return False
    start = text.find('{')
    if start == -1:
        return False
    try:
        _, end = json.JSONDecoder().raw_decode(text[start:])
    except ValueError:
        return False
    suffix = text[start+end:]
    if '{' in suffix or '}' in suffix:
        return False
    return grade(row['kind'], expected, text[start:start+end])[0]


def read(path, complete):
    questions = list(cases())
    rows = {}
    for line in path.read_text().splitlines():
        row = json.loads(line)
        idx = row['idx']
        if type(idx) is not int or idx in rows or not 0 <= idx < len(questions):
            raise ValueError('Invalid or repeated case')
        family, _, expected, _ = questions[idx]
        if row['kind'] != family:
            raise ValueError('Wrong test family')
        rows[idx] = row | {'embedded_only': not row['facts'] and embedded_match(row, expected)}
    if complete and len(rows) != len(questions):
        raise ValueError('Incomplete first pass')
    return rows


def summarize(rows):
    groups = collections.defaultdict(list)
    for row in rows:
        groups[row['kind']].append(row)
        groups['overall'].append(row)
    return {name: dict(count=len(group), strict=sum(r['strict'] for r in group),
              rubric=sum(r['facts'] for r in group), extra_matches_inside_text=sum(r['embedded_only'] for r in group),
              length=sum(r['finish']=='length' for r in group), median_s=round(statistics.median(r['seconds'] for r in group),2))
            for name,group in groups.items()}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('original',type=Path)
    parser.add_argument('--followup',type=Path)
    args=parser.parse_args()
    first=read(args.original,True)
    print('First pass', json.dumps(summarize(first.values()),indent=2))
    if args.followup:
        retest=read(args.followup,False)
        print('Original subset',json.dumps(summarize([first[i] for i in retest]),indent=2))
        print('Follow-up subset',json.dumps(summarize(retest.values()),indent=2))
