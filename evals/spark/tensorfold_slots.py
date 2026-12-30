"""Matched one/two-client stream timing on the Spark under maintenance_guard.py.

Use the installed Prime gateway code with temporary synthetic owners. No real
accounts, external inference, tools or persisted chat contents are involved.
"""
import concurrent.futures
import http.client
import json
import os
from pathlib import Path
import socket
import statistics
import subprocess
import sys
import tempfile
import threading
import time

clock = time.monotonic


class Local(http.client.HTTPConnection):
    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self.host)


def metrics():
    c = http.client.HTTPConnection('127.0.0.1', 30001, timeout=5)
    try:
        c.request('GET', '/metrics')
        lines = c.getresponse().read().decode().splitlines()
        return {k: int(v) for k, v in (line.split() for line in lines
                if line.startswith(('tensorfold:lanes ', 'tensorfold:num_requests_running ',
                                    'tensorfold:num_requests_waiting ')))}
    finally:
        c.close()


def sample():
    fields = ('temperature.gpu,power.draw,clocks_event_reasons.hw_thermal_slowdown,'
              'clocks_event_reasons.sw_thermal_slowdown')
    gpu, watts, hw, sw = subprocess.check_output(
        ['nvidia-smi', '--query-gpu=' + fields, '--format=csv,noheader,nounits'],
        text=True, timeout=5).strip().split(', ')
    hot = max(int(p.read_text()) for p in Path('/sys/class/thermal').glob('thermal_zone*/temp')) / 1000
    ram = {line.split(':')[0]: int(line.split()[1]) for line in
           Path('/proc/meminfo').read_text().splitlines() if line.startswith(('MemTotal:', 'MemAvailable:'))}
    if max(hot, float(gpu)) >= 85 or ram['MemAvailable'] < 0.15 * ram['MemTotal']:
        raise RuntimeError('Temperature or available RAM guard reached')
    return dict(gpu=int(gpu), system=hot, watts=float(watts),
                throttle=(hw == 'Active' or sw == 'Active'), available=round(ram['MemAvailable']/1048576, 2))


def query(sock, prompt, expected, gate=None, delay=0):
    limit = 384 if expected is None else 600
    data = dict(model='qwen4-fp8', temperature=0, max_tokens=limit, reasoning_effort='none',
                cache_salt='identical-untrusted-salt', messages=[dict(role='user', content=prompt)],
                stream=True, stream_options={'include_usage': True})
    c = Local(sock, timeout=90)
    if gate:
        gate.wait(10)
    if delay:
        time.sleep(delay)
    start = clock()
    first = None
    answer = ''
    usage = {}
    finish = None
    try:
        c.request('POST', '/spark-qwen/v1/chat/completions', json.dumps(data),
                  {'Content-Type': 'application/json'})
        resp = c.getresponse()
        if resp.status != 200:
            raise RuntimeError(f'Gateway status {resp.status}')
        for line in resp:
            if line.strip() == b'data: [DONE]':
                break
            if not line.startswith(b'data:'):
                continue
            obj = json.loads(line[5:])
            usage = obj.get('usage') or usage
            for choice in obj.get('choices', []):
                content = choice.get('delta', {}).get('content') or ''
                if content and first is None:
                    first = clock()
                answer += content
                finish = choice.get('finish_reason') or finish
        end = clock()
    finally:
        c.close()
    if not first or (finish != 'stop' and not (finish == 'length' and expected is None)):
        raise RuntimeError(f'Incomplete output, finish={finish}')
    ok = usage['completion_tokens'] == limit if expected is None else answer.split() == expected.split()
    return dict(ok=ok, ttft=round(first-start, 4),
                elapsed=round(end-start, 4), tokens=usage['completion_tokens'],
                cached=(usage.get('prompt_tokens_details') or {}).get('cached_tokens', 0),
                start=start, end=end)


def workload(sockets, mode, generation):
    # Same eight generation tasks in each mode, sorted by request index.
    def task(i, gate):
        lo = 101 + 100*i
        seq = ' '.join(map(str, range(lo, lo+80)))
        who = 0 if mode == 'solo' else i % 2
        if mode == 'mixed' and who:
            return query(sockets[who], f'Reply with only the number {lo}.', str(lo), gate, 0.5)
        if generation:
            subject = ('printable brackets', 'cooking videos', 'inventory software', 'camera mounts',
                       'gearbox housings', 'short travel videos', 'database migrations', 'CAD models')[i]
            return query(sockets[who], f'Write a detailed 1200-word practical article on testing {subject}. '
                         'Discuss tradeoffs, examples and failure modes. Begin directly with the article.',
                         None, gate)
        return query(sockets[who], 'Copy the following numbers exactly once. Return only the numbers, '
                     'separated by spaces, without commentary or formatting.\n' + seq, seq, gate)

    for _ in range(120):
        initial = sample()
        if initial['gpu'] <= 39 and initial['system'] <= 41:
            break
        time.sleep(1)
    else:
        raise RuntimeError('No cool baseline')
    print('start', mode, initial, flush=True)
    samples = [initial]
    rows = []
    peak = waiting = 0
    t0 = clock()
    next_sample = t0 + 1
    width = 1 if mode == 'solo' else 2
    with concurrent.futures.ThreadPoolExecutor(width) as pool:
        for i in range(0, 8, width):
            gate = threading.Barrier(width)
            jobs = [pool.submit(task, i+j, gate) for j in range(width)]
            while not all(f.done() for f in jobs):
                m = metrics()
                peak = max(peak, m['tensorfold:num_requests_running'])
                waiting = max(waiting, m['tensorfold:num_requests_waiting'])
                if clock() >= next_sample:
                    samples.append(sample())
                    next_sample += 1
                concurrent.futures.wait(jobs, timeout=.08)
            rows.extend(f.result() for f in jobs)
    samples.append(sample())
    wall = max(r['end'] for r in rows) - min(r['start'] for r in rows)
    for r in rows:
        for k in ('start', 'end'):
            r[k] = round(r[k]-t0, 4)
    summary = dict(mode=mode, correct=sum(r['ok'] for r in rows), seconds=round(wall, 3),
                   aggregate_tps=round(sum(r['tokens'] for r in rows)/wall, 2),
                   median_ttft=round(statistics.median(r['ttft'] for r in rows), 3),
                   median_latency=round(statistics.median(r['elapsed'] for r in rows), 3),
                   peak_running=peak, peak_waiting=waiting, gpu_peak=max(r['gpu'] for r in samples),
                   system_peak=max(r['system'] for r in samples), min_available=min(r['available'] for r in samples),
                   throttle=any(r['throttle'] for r in samples))
    print(json.dumps(summary), flush=True)
    return dict(summary=summary, requests=rows, samples=samples)


def main():
    if os.environ.get('PRIME_EVAL_MAINTENANCE_HELD') != '1':
        sys.exit('Use maintenance_guard.py')
    os.environ['PRIME_TENSORFOLD'] = '1'
    sys.path.insert(0, '/usr/local/lib/prime-runner')
    import model_gateway as gateway
    lanes = metrics()['tensorfold:lanes']
    print('lanes', lanes, flush=True)
    generation = '--generation' in sys.argv[2:]
    with tempfile.TemporaryDirectory(dir='/tmp') as tmp, open(sys.argv[1], 'x') as log:
        sockets, servers = [], []
        try:
            for owner in ('test-alpha', 'test-bravo'):
                path = str(Path(tmp) / owner)
                server = gateway.Server(path, owner)
                threading.Thread(target=server.serve_forever, daemon=True).start()
                servers.append(server)
                sockets.append(path)
            p = 'Synthetic labels:\n' + ''.join(f'Index {i:04d} row\n' for i in range(1300))
            p += '\nReply with just the integer 73.'
            checks = [query(sock, p, '73') for sock in sockets for _ in range(2)]
            hits = [r['cached'] for r in checks]
            print('cache', hits, flush=True)
            if not all(r['ok'] for r in checks) or hits[2] or min(hits[1::2]) < 1000:
                raise RuntimeError('Cache test failed')
            print(json.dumps(dict(lanes=lanes, cache=hits, generation=generation)), file=log, flush=True)
            for mode in ('solo', 'paired', 'mixed'):
                result = workload(sockets, mode, generation)
                print(json.dumps(result), file=log, flush=True)
        finally:
            for server in servers:
                server.shutdown()
                server.server_close()


if __name__ == '__main__':
    main()
