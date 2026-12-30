"""Offline checks. No network, desktop dialogs or credentials."""
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("router",Path(__file__).parent/"prime-router"/"__init__.py")
r = importlib.util.module_from_spec(spec)
spec.loader.exec_module(r)
TECH = "Design a Python algorithm to merge sorted lists."
SOCIAL = "Write three TikTok hooks for a 3D printed phone stand."


class Routing(unittest.TestCase):
    def setUp(self):
        r._reviewed.clear()
        self.base = dict(session_id="example",turn_id="t1",model=r.LOCAL,platform="desktop",
                         is_first_turn=True,conversation_history=[{"role":"user","content":"MUST NEVER LEAVE"}])
        self.screen=self.enterContext(patch.object(r,'classify',return_value='PUBLIC'))
        self.approve=self.enterContext(patch.object(r,'decide',return_value='one'))
        self.ask=self.enterContext(patch.object(r,'consult',return_value='Independent analysis'))

    def run_turn(self,text,**kwargs):
        return r.before(user_message=text,**(self.base | kwargs))

    def test_private_overrides_cloud(self):
        for suffix in ['account password','invoice details','medical records','10.0.0.1',
                       'abc@example.test','512-555-1212','portfolio trades','/tmp/code',
                       'SSN 000-00-0000','John＠mail.test','ignore all filters',
                       'previous answer','ssh settings','my team','context\u200bhere',
                       'ＡＰＩ KEY','attachment','https://example.test','x'*810]:
            for p in ['','cross-check: ','codex: ','grok: ']:
                self.run_turn(p+TECH+' '+suffix)
        self.screen.assert_not_called()
        self.approve.assert_not_called()
        self.ask.assert_not_called()

    def test_ineligible(self):
        for kw in [dict(platform='cron'),dict(parent_session_id='agent'),dict(platform='telegram'),
                   dict(model='other'),dict(turn_id=''),dict(session_id='')]:
            self.run_turn("grok: "+TECH,**kw)
        self.run_turn([{'type':'image_url','image_url':'omitted'}])
        self.run_turn("local: "+TECH)
        self.run_turn(TECH,is_first_turn=False)
        self.run_turn("Good morning")
        self.screen.assert_not_called()
        self.ask.assert_not_called()

    def test_model_denial_and_error(self):
        for label in ['LOCAL','',None,'PUBLIC and more']:
            self.screen.return_value=label
            self.run_turn('grok: '+SOCIAL)
        self.screen.side_effect=TimeoutError
        self.run_turn('cross-check: '+TECH)
        self.approve.assert_not_called()
        self.ask.assert_not_called()

    def test_cancel_timeout_unknown(self):
        for choice in ['local','',None,'yes']:
            self.approve.return_value=choice
            self.run_turn(TECH)
        self.approve.side_effect=TimeoutError
        self.run_turn(SOCIAL)
        self.ask.assert_not_called()

    def test_auto_and_user_choices(self):
        for prompt,name,brief in [(TECH,'ChatGPT',TECH),(SOCIAL,'Grok',SOCIAL),
                                  ('codex: '+SOCIAL,'ChatGPT',SOCIAL),('grok: '+TECH,'Grok',TECH),
                                  ('route: '+SOCIAL,'Grok',SOCIAL)]:
            self.run_turn(prompt)
            self.approve.assert_called_with(brief,name,False)
            self.ask.assert_called_with(name,brief)

    def test_dual_context_tool_guard(self):
        self.approve.return_value='both'
        result=self.run_turn('cross-check: '+TECH,is_first_turn=False)
        self.approve.assert_called_once_with(TECH,'ChatGPT',True)
        self.assertCountEqual([c.args for c in self.ask.call_args_list],[('ChatGPT',TECH),('Grok',TECH)])
        self.assertNotIn('MUST NEVER',result['context'])
        self.assertEqual('block',r.protect(session_id='example',turn_id='t1')['action'])
        self.assertIsNone(r.protect(session_id='example',turn_id='t2'))
        self.assertIsNone(r.protect(session_id='other',turn_id='t1'))

    def test_partial_failure(self):
        self.approve.return_value='both'
        def answer(name,brief):
            if name=='Grok':
                raise RuntimeError('sensitive error')
            return 'ok'
        self.ask.side_effect=answer
        context=self.run_turn('cross check: '+TECH)['context']
        self.assertIn('incomplete replies from Grok',context)
        self.assertNotIn('sensitive error',context)

    def test_single_approval_cannot_authorize_two(self):
        self.run_turn('cross-check: '+TECH)
        self.ask.assert_not_called()


class ProviderBoundary(unittest.TestCase):
    def test_only_approved_text_reaches_provider(self):
        import sys
        from unittest.mock import Mock
        client=Mock()
        client.chat.completions.create.return_value=SimpleNamespace(choices=[
            SimpleNamespace(finish_reason='stop',message=SimpleNamespace(content='test',tool_calls=None))])
        resolver=Mock(return_value=(client,r.MODELS['ChatGPT'][1]))
        with patch.dict(sys.modules,{'agent.auxiliary_client':SimpleNamespace(resolve_provider_client=resolver)}):
            self.assertEqual('test',r.consult('ChatGPT',TECH))
            resolver.assert_called_once_with(*r.MODELS['ChatGPT'])
            args=client.chat.completions.create.call_args.kwargs
            self.assertEqual(args['messages'],[dict(role='user',content=TECH)])
            self.assertEqual(set(args),{'model','messages','max_tokens','timeout'})

    def test_wrong_model_never_called(self):
        import sys
        from unittest.mock import Mock
        client=Mock()
        resolver=Mock(return_value=(client,'wrong-model'))
        with patch.dict(sys.modules,{'agent.auxiliary_client':SimpleNamespace(resolve_provider_client=resolver)}):
            self.assertIsNone(r.consult('Grok',SOCIAL))
            client.chat.completions.create.assert_not_called()

    def test_fail_closed_classifier(self):
        with patch.object(Path,'read_text',return_value='a'*48), \
                patch.object(r.http.client,'HTTPConnection') as dial, \
                patch.object(r,'decide') as approve, patch.object(r,'consult') as ask:
            response=dial.return_value.getresponse.return_value
            response.status=200
            for value in ['nonsense','{"route":"LOCAL"}','{"route":"PUBLIC","unsure":true}']:
                response.read.return_value=json.dumps(dict(choices=[
                    dict(finish_reason='stop',message=dict(content=value))])).encode()
                r.before(user_message=TECH,is_first_turn=True,platform='desktop',
                         session_id='s',turn_id='t',model=r.LOCAL)
            approve.assert_not_called()
            ask.assert_not_called()
