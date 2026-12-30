import importlib.util
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).parents[1]/'container'))
import model_gateway as gateway
spec = importlib.util.spec_from_file_location('q4api', Path(__file__).with_name('api_v2.py'))
api = importlib.util.module_from_spec(spec)
spec.loader.exec_module(api)


def request(first='Return JSON with keys: tray, count', **values):
    message = first + '\nRead the inventory'
    context = '\n\n<prime_runtime_context>\nRules' + api.result_contract(message, 'auto') + '\n</prime_runtime_context>'
    data = dict(model='qwen3.8-flash-next', reasoning_effort='low', messages=[
        {'role': 'user', 'content': message + context}], tools=[{'type':'function','function':{'name':'inventory'}}])
    return json.dumps(data | values).encode()


def response(text, finish='stop', **extra):
    return json.dumps(dict(choices=[dict(finish_reason=finish, message=dict(content=text, **extra))])).encode()


class Qwen4Tests(unittest.TestCase):
    def test_adapts_old_requests_and_keeps_explicit_choices(self):
        for level, native in [('low','low'),('medium','high'),('high','high'),('xhigh','xhigh')]:
            raw, _ = gateway.local_request(request(reasoning_effort=level))
            self.assertEqual(json.loads(raw)['model'],'qwen4-fp8')
            self.assertEqual(json.loads(raw)['reasoning_effort'],native)
        raw, _ = gateway.local_request(request(reasoning_effort='none'))
        self.assertFalse(json.loads(raw)['chat_template_kwargs']['enable_thinking'])
        self.assertNotIn('reasoning_effort',json.loads(raw))

    def test_automatic_and_explicit_contracts_are_scoped(self):
        for first in ['Return JSON with keys: tray, count','@json tray,count','Return only a JSON object with exactly fields tray,count.']:
            self.assertEqual(gateway.local_request(request(first))[1],(['tray','count'],None))
        for first in ['Return JSON with keys: tray,tray','Do not return JSON with keys: price','Write a poem']:
            self.assertIsNone(gateway.local_request(request(first))[1])
        for opt in [dict(n=2),dict(response_format={'type':'json_object'}),dict(structured_outputs={})]:
            self.assertIsNone(gateway.local_request(request(**opt))[1])
        history=json.loads(request())['messages']+[dict(role='user',content='Now tell me a joke')]
        self.assertIsNone(gateway.local_request(request(messages=history))[1])

    def test_no_tools_on_repair_or_retry_for_tool_calls(self):
        raw, contract = gateway.local_request(request())
        for text in ('{"tray":1}', '{"tray":2,"count":3,"extra":4}', '{"tray":1,"count":2,"count":1}', '{"tray":1,"count":NaN}', '{"tray":'):
            fixed=json.loads(gateway.repair_body(raw,contract,response(text)))
            self.assertNotIn('tools',fixed)
            self.assertNotIn('tool_choice',fixed)
            self.assertIn('tray, count',fixed['messages'][-1]['content'])
        for frame in [response('{"tray":1,"count":3}'), response('{"error":"cannot proceed"}'),
                      response('Need approval'),response('{}','length'),response('{}','tool_calls'),
                      response('{}',tool_calls=[{'id':'call'}]),response('{}',refusal='blocked')]:
            self.assertIsNone(gateway.repair_body(raw,contract,frame))

    def test_sse_and_exact_types(self):
        raw, contract=gateway.local_request(request(stream=True))
        stream=b'data: {"choices":[{"delta":{"content":"{}"},"finish_reason":"stop"}]}\n\ndata: [DONE]\n\n'
        self.assertTrue(gateway.repair_body(raw,contract,stream))
        self.assertIsNone(gateway.repair_body(raw,contract,stream.split(b'[DONE]')[0]))
        self.assertFalse(gateway.valid_object('{"x":true}', (['x'],{'x':1})))
        self.assertTrue(gateway.valid_object('{"x":1}', (['x'],{'x':1})))

    def test_old_routes_keep_working(self):
        settings=dict(provider='spark-qwen', model='qwen3.8-flash-next',enabledModels=['spark-qwen/qwen3.8-flash-next'])
        self.assertEqual(api.route_task('/qwen inspect',settings)['model'],'qwen4-fp8')

    def test_http_retries_once_no_action_or_header_reuse(self):
        import io
        from email.message import Message
        from unittest import mock
        raw = request()
        for corrected, status in [('{"tray":"J","count":8}',200),('{"oops":true}',422)]:
            handler=object.__new__(gateway.Handler)
            handler.command='POST'
            handler.path='/spark-qwen/v1/chat/completions'
            handler.server=mock.Mock(prime_user="fixture")
            handler.headers=Message()
            handler.headers["Content-Length"]=str(len(raw))
            handler.headers["Authorization"]="fixture"
            handler.rfile=io.BytesIO(raw)
            handler.wfile=io.BytesIO()
            handler.send_response=mock.Mock()
            handler.send_header=mock.Mock()
            handler.end_headers=mock.Mock()
            requests=[]
            def capture(method,path,body,headers):
                requests.append((json.loads(body), dict(headers)))
                self.assertEqual(int(headers['Content-Length']),len(body))
                self.assertNotIn('Authorization',headers)
            upstream=mock.Mock()
            upstream.request.side_effect=capture
            reply=upstream.getresponse.return_value
            reply.status=200
            reply.getheader.return_value=None
            reply.getheaders.return_value=[]
            reply.read.side_effect=[response('{"tray":"J","count":8,"extra":1}'),response(corrected)]
            reply.isclosed.return_value=True
            with mock.patch.object(gateway.http.client,'HTTPConnection',return_value=upstream):
                handler.proxy()
            self.assertEqual(len(requests),2)
            self.assertIn('tools',requests[0][0])
            self.assertNotIn('tools',requests[1][0])
            handler.send_response.assert_called_once_with(status)
            self.assertNotIn(b'extra',handler.wfile.getvalue())

    def test_prompt_for_structured_outputs_preserves_free_prose(self):
        from unittest import mock
        with mock.patch.object(api, 'container_mode', return_value=True):
            for message in ['Report the balance as JSON.', 'Write a caption.']:
                context = api.runtime_context({}, 'auto', message)
                self.assertIn('When JSON is the requested deliverable',context)
                self.assertIn('which item',context)
                self.assertNotIn('On success return a single JSON object',context)

    def test_migration_leaves_custom_or_linked_policies_alone(self):
        import hashlib
        import tempfile
        source=Path(__file__).parents[1]/'prime/migrate-qwen4-policies.py'
        module=importlib.util.spec_from_file_location('policy_migration',source)
        policy=importlib.util.module_from_spec(module)
        module.loader.exec_module(policy)
        before=b'## Model routing\noriginal\n## Safety boundaries\nkeep'
        after=b'## Model routing\nspark-qwen/qwen4-fp8\n## Safety boundaries\nkeep'
        policy.PREVIOUS={hashlib.sha256(before).hexdigest()}
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory).resolve()
            for item in ['old','custom','linked']:
                (root/item).mkdir()
            path=root/'old/AGENTS.md'
            path.write_bytes(before)
            (root/'custom/AGENTS.md').write_bytes(b'custom')
            (root/'linked/AGENTS.md').symlink_to(path)
            self.assertEqual(policy.refresh(root,after)['eligible'],1)
            self.assertEqual(path.read_bytes(),before)
            self.assertEqual(policy.refresh(root,after,True)['refreshed'],1)
            self.assertEqual(path.read_bytes(),after)
            self.assertEqual(policy.refresh(root,after,True)['refreshed'],0)
            self.assertEqual((root/'custom/AGENTS.md').read_bytes(),b'custom')
            self.assertTrue((root/'linked/AGENTS.md').is_symlink())
            self.assertEqual(next(path.parent.glob('AGENTS.md.pre-*')).read_bytes(),before)

    def test_copy_and_ambiguity_guidance_is_local_to_requested_turn(self):
        from unittest import mock
        with mock.patch.object(api, 'container_mode', return_value=True):
            self.assertIn('An identifier alone',api.runtime_context({},'auto','Write a launch hook about sample-1'))
            self.assertIn('specific item and destination',api.runtime_context({},'auto','Send it.'))
            unrelated=api.runtime_context({},'auto','What is the time?')
            self.assertNotIn('An identifier alone',unrelated)
            self.assertNotIn('specific item and destination',unrelated)
