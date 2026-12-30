import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).parents[2]/'deploy/spark/vllm-qwen4'))
import start as q4
import qwen4_acceptance as acceptance


class Qwen4RuntimeTests(unittest.TestCase):
    def test_configuration(self):
        cmd, fingerprint = q4.command()
        self.assertEqual(len(fingerprint),64)
        self.assertIn('127.0.0.1:30001:8000',cmd)
        for key,value in {'--max-model-len':'262144','--max-num-seqs':'1','--kv-cache-dtype':'fp8',
                          '--kv-cache-memory-bytes':'5905580032','--tool-call-parser':'qwen4',
                          '--reasoning-parser':'qwen4','--served-model-name':'qwen4-fp8'}.items():
            self.assertEqual(cmd[cmd.index(key)+1],value)
        self.assertEqual(json.loads(cmd[cmd.index('--speculative-config')+1])['num_speculative_tokens'],3)
        self.assertIn('--memory-swap=98g',cmd)
        self.assertIn('--memory=98g',cmd)

    def test_reject_runtime_drift(self):
        host = dict(PortBindings={'8000/tcp':[dict(HostIp='127.0.0.1',HostPort='30001')]},
                    RestartPolicy=dict(Name='unless-stopped'),Memory=98<<30,MemorySwap=98<<30)
        info = dict(Config=dict(Labels={'prime.runtime-fingerprint':'abc'}), Image='id',HostConfig=host)
        q4.check_runtime(info,'abc','id')
        for bad in [dict(Memory=0),dict(PortBindings={}),dict(RestartPolicy=dict(Name='always'))]:
            with self.assertRaises(RuntimeError):
                q4.check_runtime(dict(info,HostConfig=host|bad),'abc','id')

    def test_grading_and_inputs(self):
        rows=list(acceptance.cases())
        self.assertEqual(len(rows),200)
        self.assertEqual(len({json.dumps(acceptance.payload(k,m,r,''),sort_keys=True) for k,m,e,r in rows}),200)
        self.assertEqual(sum(row[0]=='tool' for row in rows),20)
        for kind,q,expected,result in rows:
            if isinstance(expected,dict):
                self.assertEqual(acceptance.grade(kind,expected,json.dumps(expected)),(True,True))
                self.assertEqual(acceptance.grade(kind,expected,json.dumps(expected|{'surplus':True})),(True,False))
        self.assertEqual(acceptance.grade('tool',{'n':1},'{"n":true}'),(False,False))

    def test_unreviewed_local_code_refused(self):
        import tempfile
        from unittest.mock import patch
        import stage
        with tempfile.TemporaryDirectory() as root,patch.object(stage,'validate',return_value=[]):
            folder=Path(root)
            (folder/'prime-stage-receipt.json').write_text('{}')
            stage.verify(folder, [], False)
            (folder/'unreviewed.py').write_text('')
            with self.assertRaises(ValueError):
                stage.verify(folder, [], False)

    def test_audit_never_promotes_markdown_to_strict_or_picks_between_answers(self):
        from qwen4_report import embedded_match
        row=dict(kind='finance',finish='stop',answer='```json\n{"closing":12}\n```\nThe balance is 12.')
        self.assertTrue(embedded_match(row,{'closing':12}))
        self.assertFalse(acceptance.grade('finance',{'closing':12},row['answer'])[1])
        self.assertFalse(embedded_match(row|{'answer':row['answer']+' {"closing":11}'},{'closing':12}))
        self.assertFalse(embedded_match(row|{'finish':'length'},{'closing':12}))
