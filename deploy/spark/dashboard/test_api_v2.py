#!/usr/bin/env python3
import importlib.util
import base64
import io
import json
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile
from unittest import mock
from pathlib import Path

SPEC = importlib.util.spec_from_file_location("prime_dashboard_api_v2", Path(__file__).with_name("api_v2.py"))
api = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(api)


class DashboardV2Tests(unittest.TestCase):
    def test_tensorfold_restart_excludes_competing_engines(self):
        with mock.patch.object(api, "qwen_service", return_value="tensorfold-qwen4"), \
             mock.patch.object(api.subprocess, "run", return_value=mock.Mock(returncode=0)) as run:
            name = "tensorfold-qwen4"
            self.assertEqual(api.request_service_restart(name, name)["status"], "queued")
            for old in ("vllm-qwen4", "llama-qwen38", "vllm-nemotron35"):
                with self.assertRaises(ValueError):
                    api.request_service_restart(old, old)
            self.assertEqual(run.call_count, 1)

    def test_slow_model_restart_is_queued_not_claimed_healthy(self):
        with mock.patch.object(api.subprocess,'run',return_value=mock.Mock(returncode=0)) as run:
            self.assertEqual(api.request_service_restart('vllm-qwen4','vllm-qwen4'),
                {'restartRequested':'vllm-qwen4','status':'queued'})
            self.assertEqual(run.call_args.args[0],['systemctl','--user','restart','--no-block','vllm-qwen4'])
        for name,confirm in (('vllm-qwen4','yes'),('arbitrary','arbitrary')):
            with mock.patch.object(api.subprocess,'run') as run:
                with self.assertRaises(ValueError): api.request_service_restart(name,confirm)
                run.assert_not_called()

    def test_task_connection_capability_is_redacted_from_runtime_logs(self):
        token = 'a'*32 + '.' + 'b'*64
        self.assertNotIn(token, api.safe_runtime_line(json.dumps({'text': token})))
        self.assertNotIn(token, api.safe_runtime_line('PRIME_CONNECTION_TOKEN='+token))
        self.assertEqual(api.redact_runtime_value({'connectionToken': 'opaque'}), {'connectionToken': '[REDACTED]'})

    def test_bmc_runtime_guidance_is_scoped_and_does_not_grant_actions(self):
        with mock.patch.object(api, "container_mode", return_value=True):
            text = api.runtime_context({"profile": "network-operations"})
            for fragment in ("top-level await", "list_sessions()", "PrivateKVMClient.open", "disabled even with confirm=True", "does not carry IPMI/SOL UDP", "trusted host broker when listed", "No reset"):
                self.assertIn(fragment, text)
            general = api.runtime_context({"profile": "general"})
            self.assertIn("Qwen", general)
            self.assertIn("must not generate nontrivial code", general)
            self.assertNotIn("KVM screenshot", general)
            for profile in ("general", "development", "cad", "finance", "review", "network-operations"):
                self.assertIn("model='spark-qwen/qwen4-fp8'", api.runtime_context({"profile": profile}))
        with mock.patch.object(api, "container_mode", return_value=False):
            self.assertEqual(api.runtime_context({"profile": "network-operations"}), "")

    def test_invalid_python_cell_queues_one_correction_and_requires_an_answer(self):
        task_id = "9" * 32
        stdin = io.StringIO()
        task = {"id": task_id, "owner": "alice", "status": "running", "process": mock.Mock(stdin=stdin), "progressEvents": [], "runtimeEvents": []}
        api.TASKS[task_id] = task
        event = {"type": "tool_execution_end", "toolName": "ipython", "result": {"isError": True, "details": {"status": "error", "errorEname": "SyntaxError"}}}
        try:
            api.apply_task_event(task_id, event)
            self.assertEqual(task["lastToolFailure"]["error"], "SyntaxError")
            self.assertFalse(api.queue_unanswered_recovery(task_id))
            api.apply_task_event(task_id, {"type": "agent_end"})
            self.assertTrue(api.queue_unanswered_recovery(task_id))
            queued = json.loads(stdin.getvalue().strip())
            self.assertEqual(queued["type"], "prompt")
            self.assertIn("short Python-only cell", queued["message"])
            self.assertFalse(api.queue_unanswered_recovery(task_id))
            self.assertIn("before completing", api.terminal_task_error(task))
            api.apply_task_event(task_id, {"type": "agent_start"})
            self.assertFalse(task["autoRecoveryPending"])
            api.apply_task_event(task_id, {"type": "message_update", "message": {"role": "assistant", "content": [{"type": "text", "text": "Partial draft"}]}})
            api.apply_task_event(task_id, {"type": "agent_end"})
            self.assertIn("without answering", api.terminal_task_error(task))
            api.apply_task_event(task_id, {"type": "message_end", "message": {"role": "assistant", "content": [{"type": "text", "text": "Corrected and verified."}]}})
            self.assertIsNone(api.terminal_task_error(task))
        finally:
            api.TASKS.pop(task_id, None)

    def test_non_parse_tool_error_does_not_queue_automatic_retry(self):
        task_id = "8" * 32
        stdin = io.StringIO()
        api.TASKS[task_id] = {"id": task_id, "owner": "alice", "status": "running", "process": mock.Mock(stdin=stdin)}
        try:
            event = {"type": "tool_execution_end", "toolName": "ipython", "result": {"details": {"status": "error", "errorEname": "PermissionError"}}}
            api.apply_task_event(task_id, event)
            api.apply_task_event(task_id, {"type": "agent_end"})
            self.assertFalse(api.queue_unanswered_recovery(task_id))
            self.assertEqual(stdin.getvalue(), "")
        finally:
            api.TASKS.pop(task_id, None)

    def test_text_before_a_failed_tool_is_not_mistaken_for_a_final_answer(self):
        task_id = "6" * 32
        stdin = io.StringIO()
        task = {"id": task_id, "owner": "alice", "status": "running", "process": mock.Mock(stdin=stdin)}
        api.TASKS[task_id] = task
        try:
            api.apply_task_event(task_id, {"type": "message_end", "message": {"role": "assistant", "content": [{"type": "text", "text": "I will check."}]}})
            api.apply_task_event(task_id, {"type": "tool_execution_start", "toolName": "ipython"})
            api.apply_task_event(task_id, {"type": "tool_execution_end", "toolName": "ipython", "result": {"isError": True, "details": {"status": "error", "errorEname": "SyntaxError"}}})
            api.apply_task_event(task_id, {"type": "agent_end"})
            self.assertTrue(api.queue_unanswered_recovery(task_id))
        finally:
            api.TASKS.pop(task_id, None)

    def test_successful_tool_work_gets_one_nonduplicating_continuation(self):
        task_id = "5" * 32
        stdin = io.StringIO()
        task = {"id": task_id, "owner": "alice", "status": "running", "process": mock.Mock(stdin=stdin)}
        api.TASKS[task_id] = task
        try:
            api.apply_task_event(task_id, {"type": "tool_execution_end", "toolName": "ipython", "result": {"isError": False, "details": {"status": "ok"}}})
            api.apply_task_event(task_id, {"type": "agent_end"})
            self.assertTrue(api.queue_unanswered_recovery(task_id))
            queued = json.loads(stdin.getvalue().strip())
            self.assertIn("Do not repeat completed", queued["message"])
            self.assertEqual(task["autoRecoveryKind"], "continuation")
            self.assertFalse(api.queue_unanswered_recovery(task_id))
            api.apply_task_event(task_id, {"type": "agent_start"})
            api.apply_task_event(task_id, {"type": "message_end", "message": {"role": "assistant", "stopReason": "stop", "content": [{"type": "text", "text": "Here is the result."}]}})
            api.apply_task_event(task_id, {"type": "agent_end"})
            self.assertIsNone(api.terminal_task_error(task))
        finally:
            api.TASKS.pop(task_id, None)

    def test_monitor_keeps_rpc_open_for_post_turn_compaction_and_resume(self):
        script = '''import json, sys, time
def emit(event):
    print(json.dumps(event), flush=True)
for line in sys.stdin:
    if json.loads(line).get("type") != "prompt":
        continue
    emit({"type": "agent_start"})
    emit({"type": "tool_execution_end", "toolName": "ipython", "result": {"isError": False, "details": {"status": "ok"}}})
    emit({"type": "agent_end"})
    time.sleep(0.2)
    emit({"type": "compaction_start", "reason": "threshold"})
    time.sleep(0.1)
    emit({"type": "compaction_end", "reason": "threshold", "result": {}, "aborted": False})
    emit({"type": "agent_start"})
    emit({"type": "message_end", "message": {"role": "assistant", "stopReason": "stop", "content": [{"type": "text", "text": "Completed after compaction."}]}})
    emit({"type": "agent_end"})
'''
        process = subprocess.Popen([sys.executable, "-u", "-c", script], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True)
        task_id = "4" * 32
        task = {"id": task_id, "owner": "alice", "sessionId": "existing", "status": "running", "process": process, "startedEpoch": time.time(), "_stdinLock": api.threading.Lock()}
        api.TASKS[task_id] = task
        process.stdin.write('{"type":"prompt","message":"check"}\n')
        process.stdin.flush()
        try:
            with tempfile.TemporaryDirectory() as directory, mock.patch.object(api, "AGENT_END_SETTLE_SECONDS", 0.5), mock.patch.object(api, "TASK_LOGS", Path(directory)), mock.patch.object(api, "session_root", return_value=Path(directory)), mock.patch.object(api, "session_stems", return_value=set()), mock.patch.object(api, "append_live_log"), mock.patch.object(api, "recover_failed_task_conversation", return_value=None), mock.patch.object(api, "append_ledger"), mock.patch.object(api, "store_task_route"), mock.patch.object(api, "record_task_finished"), mock.patch.object(api.legacy, "audit"):
                api.monitor_task(task_id, set())
            self.assertEqual(task["status"], "completed")
            self.assertEqual(task["liveResponse"], "Completed after compaction.")
            self.assertFalse(task.get("autoRecoveryCount"))
        finally:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=5)
            api.TASKS.pop(task_id, None)

    def test_agent_that_corrects_its_own_syntax_error_is_not_restarted(self):
        task_id = "7" * 32
        stdin = io.StringIO()
        api.TASKS[task_id] = {"id": task_id, "owner": "alice", "status": "running", "process": mock.Mock(stdin=stdin)}
        try:
            api.apply_task_event(task_id, {"type": "tool_execution_end", "toolName": "ipython", "result": {"details": {"status": "error", "errorEname": "SyntaxError"}}})
            api.apply_task_event(task_id, {"type": "tool_execution_end", "toolName": "ipython", "result": {"details": {"status": "ok"}}})
            api.apply_task_event(task_id, {"type": "message_end", "message": {"role": "assistant", "content": [{"type": "text", "text": "The check now passes."}]}})
            api.apply_task_event(task_id, {"type": "agent_end"})
            self.assertFalse(api.queue_unanswered_recovery(task_id))
            self.assertEqual(stdin.getvalue(), "")
            self.assertIsNone(api.terminal_task_error(api.TASKS[task_id]))
        finally:
            api.TASKS.pop(task_id, None)

    def test_task_poll_keeps_large_logs_out_of_the_refresh_payload(self):
        task_id = "f" * 32
        api.TASKS[task_id] = {
            "id": task_id, "owner": "alice", "status": "completed",
            "started": "2026-01-01T00:00:00Z", "liveLog": [
                {"at": "2026-01-01T00:00:00Z", "line": f"{number}:" + "x" * 2048}
                for number in range(1000)
            ],
        }
        try:
            row = api.task_snapshot("alice")[0]
            self.assertTrue(row["liveLogTruncated"])
            self.assertLessEqual(sum(len(item["line"]) for item in row["liveLog"]), 32 * 1024)
            self.assertLessEqual(len(row["liveLog"]), 32)
            self.assertIn("999:", row["liveLog"][-1]["line"])
            self.assertLess(len(json.dumps(row)), 40 * 1024)
        finally:
            api.TASKS.pop(task_id, None)

    def test_live_task_events_publish_safe_progress_without_reasoning(self):
        task_id = "a" * 32
        api.TASKS[task_id] = {"id": task_id, "owner": "alice", "status": "running", "started": "2026-01-01T00:00:00Z", "startedEpoch": api.time.time(), "progressEvents": [], "sessionId": None}
        try:
            api.apply_task_event(task_id, {"type": "session", "id": "session-live-1234"})
            api.apply_task_event(task_id, {"type": "message_update", "message": {"role": "assistant", "content": [{"type": "thinking", "thinking": "private chain"}, {"type": "text", "text": "Visible draft"}, {"type": "toolCall", "name": "search"}]}})
            row = api.task_snapshot("alice")[0]
            self.assertEqual(row["agentSessionId"], "session-live-1234")
            self.assertEqual(row["liveResponse"], "Visible draft")
            self.assertNotIn("private chain", json.dumps(row))
            self.assertEqual(row["progress"], "Using search")
            self.assertIn("Reasoning in progress", json.dumps(row))
        finally:
            api.TASKS.pop(task_id, None)

    def test_model_error_is_visible_and_marks_task_failed(self):
        task_id = "d" * 32
        api.TASKS[task_id] = {"id": task_id, "owner": "alice", "status": "running", "progressEvents": [], "runtimeEvents": []}
        try:
            api.apply_task_event(task_id, {"type": "message_end", "message": {"role": "assistant", "content": [], "stopReason": "error", "errorMessage": "Connection error."}})
            row = api.TASKS[task_id]
            self.assertEqual(row["rpcError"], "Connection error.")
            self.assertEqual(row["progress"], "Model request failed")
            self.assertEqual(row["runtimeEvents"][-1]["kind"], "error")
        finally:
            api.TASKS.pop(task_id, None)

    def test_runtime_redaction_removes_credentials(self):
        value = api.sanitize_runtime_text("Authorization: Bearer secret-token sk-proj-" + "x" * 30)
        self.assertNotIn("secret-token", value)
        self.assertNotIn("sk-proj-", value)
        pair = api.sanitize_runtime_text('requests.get("https://bmc.example", auth=("operator", "synthetic-private-value"))')
        self.assertNotIn("synthetic-private-value", pair)
        self.assertIn("[REDACTED_CREDENTIALS]", pair)

    def test_streamed_tool_arguments_are_not_retained_in_work_log(self):
        code = 'requests.post("https://bmc.example", auth=("operator", "synthetic-private-value"))'
        event = {"type": "message_update", "message": {"role": "assistant", "content": [{"type": "toolCall", "name": "ipython", "arguments": {"code": code}, "partialArgs": code}]}, "assistantMessageEvent": {"type": "toolcall_delta", "delta": code}}
        logged = api.safe_runtime_line(json.dumps(event))
        self.assertNotIn("synthetic-private-value", logged)
        self.assertNotIn("operator", logged)
        self.assertIn("[REDACTED_TOOL_INPUT]", logged)
        complete = api.safe_runtime_line(json.dumps({"type": "message_end", "message": {"role": "assistant", "content": [{"type": "toolCall", "name": "ipython", "arguments": {"code": code}}]}}))
        self.assertNotIn("synthetic-private-value", complete)
        self.assertIn("ipython", complete)

    def test_full_live_log_redacts_private_reasoning_and_secrets(self):
        task = {}
        api.append_live_log(task, json.dumps({"type": "message_update", "authorization": "Bearer private", "message": {"content": [{"type": "thinking", "thinking": "hidden chain", "text": "also hidden"}, {"type": "text", "text": "visible answer"}]}, "assistantMessageEvent": {"type": "thinking_delta", "delta": "hidden fragment", "content": "hidden ending"}}))
        logged = task["liveLog"][0]["line"]
        self.assertIn("visible answer", logged)
        self.assertIn("[PRIVATE_REASONING]", logged)
        self.assertIn("[REDACTED]", logged)
        self.assertNotIn("hidden chain", logged)
        self.assertNotIn("hidden fragment", logged)
        self.assertNotIn("hidden ending", logged)
        self.assertNotIn("Bearer private", logged)

    def test_complete_log_is_available_while_running_and_owner_scoped(self):
        task_id = "c" * 32
        with tempfile.TemporaryDirectory() as directory:
            with mock.patch.object(api, "TASK_LOGS", Path(directory)):
                task = {"id": task_id, "owner": "alice", "status": "running", "started": "2026-01-01T00:00:00Z", "startedEpoch": api.time.time(), "liveLog": []}
                api.TASKS[task_id] = task
                try:
                    for number in range(3):
                        api.append_live_log(task, json.dumps({"type": "console", "number": number, "password": "very-private"}))
                    first = api.task_log_chunk(task_id, "alice", 0, 45)
                    second = api.task_log_chunk(task_id, "alice", first["nextOffset"], 2000)
                    self.assertIn('"number":0', first["text"])
                    self.assertIn('"number":2', second["text"])
                    self.assertEqual(second["nextOffset"], second["size"])
                    self.assertNotIn("very-private", first["text"] + second["text"])
                    self.assertTrue(task["logAvailable"])
                    self.assertLess(api.task_snapshot("alice")[0]["silentSeconds"], 2)
                    with self.assertRaisesRegex(ValueError, "not found"):
                        api.task_log_chunk(task_id, "bob")
                finally:
                    api.TASKS.pop(task_id, None)

    def test_legacy_tool_arguments_are_redacted_when_log_is_read(self):
        task_id = "f" * 32
        with tempfile.TemporaryDirectory() as directory:
            with mock.patch.object(api, "TASK_LOGS", Path(directory)):
                api.TASKS[task_id] = {"id": task_id, "owner": "alice", "status": "completed"}
                try:
                    legacy = {"type": "message_end", "message": {"role": "assistant", "content": [{"type": "toolCall", "name": "ipython", "arguments": {"code": 'requests.get("https://bmc.example", auth=("operator", "synthetic-private-value"))'}}]}}
                    (Path(directory) / f"{task_id}.log").write_text(json.dumps(legacy) + "\n")
                    result = api.task_log_chunk(task_id, "alice")
                    self.assertIn("ipython", result["text"])
                    self.assertNotIn("synthetic-private-value", result["text"])
                    self.assertEqual(result["nextOffset"], result["size"])
                finally:
                    api.TASKS.pop(task_id, None)

    def test_runtime_stage_is_visible_in_progress(self):
        task_id = "e" * 32
        api.TASKS[task_id] = {"id": task_id, "owner": "alice", "status": "running", "progressEvents": [], "runtimeEvents": []}
        try:
            api.apply_task_event(task_id, {"type": "runtime_stage", "label": "Creating OpenShell sandbox"})
            self.assertEqual(api.TASKS[task_id]["progress"], "Creating OpenShell sandbox")
        finally:
            api.TASKS.pop(task_id, None)

    def test_missing_transcript_returns_empty_history(self):
        with tempfile.TemporaryDirectory() as directory:
            with mock.patch.object(api, "require_conversation_owner"), mock.patch.object(api, "session_root", return_value=Path(directory)):
                self.assertEqual(api.conversation_messages("missing-session-1234", "alice"), [])

    def test_conversation_history_survives_temporary_protection_and_api_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            session_id = "session-alice-1234"
            transcript = root / f"{session_id}.jsonl"
            transcript.write_text(json.dumps({"type": "message", "message": {"id": "m1", "role": "user", "content": [{"type": "text", "text": "Keep this visible"}]}}) + "\n")
            metadata = {"conversations": {session_id: {"owner": "alice"}}}
            with mock.patch.object(api, "MESSAGE_CACHE_DIR", root / "cache"), mock.patch.object(api, "session_root", return_value=root), mock.patch.object(api, "metadata", return_value=metadata):
                api.MESSAGE_CACHE.clear()
                self.assertEqual(api.conversation_messages(session_id, "alice")[0]["text"], "Keep this visible")
                cache = api.message_cache_path(session_id, "alice")
                self.assertTrue(cache.is_file())
                self.assertEqual(cache.stat().st_mode & 0o777, 0o600)
                api.MESSAGE_CACHE.clear()
                with mock.patch.object(api.legacy, "session_path", side_effect=PermissionError("task protected transcript")):
                    self.assertEqual(api.conversation_messages(session_id, "alice")[0]["text"], "Keep this visible")
                with self.assertRaisesRegex(ValueError, "not found"):
                    api.conversation_messages(session_id, "bob")
                api.MESSAGE_CACHE.clear()

    def test_conversation_work_logs_are_owner_scoped_and_persisted(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            good = "a" * 32
            other = "b" * 32
            (root / f"{good}.log").write_text("safe output\n")
            (root / f"{other}.log").write_text("other output\n")
            data = {"conversations": {"session-alice": {"owner": "alice"}}, "tasks": {good: {"owner": "alice", "sessionId": "session-alice", "status": "completed", "createdAt": "2026-09-29T00:00:00Z"}, other: {"owner": "bob", "sessionId": "session-alice", "status": "completed"}}}
            with mock.patch.object(api, "TASK_LOGS", root), mock.patch.object(api, "metadata", return_value=data):
                self.assertEqual([row["id"] for row in api.conversation_task_logs("session-alice", "alice")], [good])

    def test_steering_is_owner_scoped_and_uses_rpc_channel(self):
        task_id = "b" * 32
        stdin = mock.Mock()
        process = mock.Mock(stdin=stdin)
        api.TASKS[task_id] = {"id": task_id, "owner": "alice", "status": "running", "rpcReady": True, "process": process, "progressEvents": []}
        def acknowledge(value):
            request = json.loads(value)
            api.TASKS[task_id].setdefault("rpcResponses", {})[request["id"]] = {"success": True}
        stdin.write.side_effect = acknowledge
        try:
            with mock.patch.object(api.legacy, "audit"):
                result = api.message_native_task(task_id, "Focus on authentication", "steer", "alice")
            self.assertTrue(result["delivered"])
            payload = json.loads(stdin.write.call_args.args[0])
            self.assertEqual(payload["type"], "steer")
            self.assertEqual(payload["message"], "Focus on authentication")
            stdin.flush.assert_called_once()
            with self.assertRaisesRegex(ValueError, "no longer running"):
                api.message_native_task(task_id, "Wrong owner", "steer", "bob")
        finally:
            api.TASKS.pop(task_id, None)

    def test_update_requires_exact_confirmation(self):
        with self.assertRaisesRegex(ValueError, "confirmation"):
            api.start_update("webui", "yes")

    def test_release_versions_are_compared_numerically(self):
        self.assertEqual(api.version_tuple("v0.10.2"), (0, 10, 2))
        self.assertEqual(api.version_tuple("0.8.0"), (0, 8, 0))
        self.assertIsNone(api.version_tuple("latest"))

    def test_running_update_cannot_be_started_twice(self):
        with mock.patch.object(api, "update_status", return_value={"agent": {"active": True}}):
            with self.assertRaisesRegex(RuntimeError, "already running"):
                api.start_update("agent", "update-agent")

    def test_openshell_update_starts_expected_service(self):
        calls = []
        def fake_run(args, **kwargs):
            calls.append(args)
            return mock.Mock(returncode=0, stdout="")
        with mock.patch.object(api, "openshell_update_preflight"), mock.patch.object(api, "update_status", return_value={"openshell": {"active": False}}), mock.patch.object(api.subprocess, "run", side_effect=fake_run), mock.patch.object(api.legacy, "audit"):
            result = api.start_update("openshell", "update-openshell")
        self.assertEqual(result["unit"], "prime-update-openshell.service")
        self.assertIn(["systemctl", "--user", "start", "--no-block", "prime-update-openshell.service"], calls)

    def test_openshell_update_reports_existing_sandbox(self):
        with mock.patch.object(api, "update_status", return_value={"openshell": {"active": False}}), mock.patch.object(api.subprocess, "run", return_value=mock.Mock(returncode=0, stdout="sandbox-1\n")):
            with self.assertRaisesRegex(RuntimeError, "sandbox still exists"):
                api.start_update("openshell", "update-openshell")

    def test_admin_sandbox_check_distinguishes_saved_from_active_task(self):
        task_id = "a" * 32
        payload = [{"id": "sandbox-id", "name": "pt-aaaaaaaaaaaaaaaa", "workspace": "default",
                    "status": {"phase": "Ready"}, "createdAt": "2026-09-23T20:44:00Z",
                    "labels": {"prime.owner": "alice", "prime.task": task_id, "prime.profile": "network-operations"}}]
        saved = {"tasks": {task_id: {"status": "running", "topic": "Old browser task"}}}
        with mock.patch.object(api.subprocess, "run", return_value=mock.Mock(stdout=json.dumps({"sandboxes": payload, "next_page_token": ""}))) as cli, mock.patch.object(api, "metadata", return_value=saved):
            rows = api.admin_sandbox_inventory()["sandboxes"]
            self.assertIn("--page-size", cli.call_args.args[0])
            self.assertEqual(rows[0]["taskTopic"], "Old browser task")
            self.assertTrue(rows[0]["reviewCandidate"])
            api.TASKS[task_id] = {"status": "running"}
            try:
                self.assertFalse(api.admin_sandbox_inventory()["sandboxes"][0]["reviewCandidate"])
            finally:
                api.TASKS.pop(task_id, None)

    def test_admin_sandbox_cleanup_requires_exact_confirm_and_inactive_task(self):
        name = "pt-aaaaaaaaaaaaaaaa"
        with self.assertRaisesRegex(ValueError, "confirmation"):
            api.cleanup_admin_sandbox(name, "yes")
        with mock.patch.object(api, "admin_sandbox_inventory", return_value={"sandboxes": [{"name": name, "reviewCandidate": False, "taskId": "a" * 32}]}):
            with self.assertRaisesRegex(RuntimeError, "inactive"):
                api.cleanup_admin_sandbox(name, f"delete-sandbox-{name}")

    def test_orphan_cleanup_marks_saved_task_failed_without_losing_log_reference(self):
        task_id = "b" * 32
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "metadata.json"
            path.write_text(json.dumps({"tasks": {task_id: {"owner": "alice", "sessionId": "session-1", "status": "running"}}}))
            with mock.patch.object(api, "META", path):
                api.mark_orphaned_task_failed(task_id)
            row = json.loads(path.read_text())["tasks"][task_id]
            self.assertEqual(row["status"], "failed")
            self.assertEqual(row["sessionId"], "session-1")
            self.assertTrue(row["finishedAt"])

    def test_conversation_catalog_is_filtered_by_owner(self):
        rows = [
            {"id": "session-alice", "topic": "Alice", "modified": "2026-01-01T00:00:00Z", "provider": "p", "model": "m"},
            {"id": "session-bob-12", "topic": "Bob", "modified": "2026-01-01T00:00:00Z", "provider": "p", "model": "m"},
        ]
        meta = {"conversations": {"session-alice": {"owner": "alice"}, "session-bob-12": {"owner": "bob"}}}
        with mock.patch.object(api.legacy, "session_catalog", return_value=rows), mock.patch.object(api, "metadata", return_value=meta), mock.patch.object(api.legacy, "session_path", side_effect=lambda value, root=None: Path(f"/tmp/{value}.jsonl")), mock.patch.object(api, "model_details", return_value={}):
            self.assertEqual([row["id"] for row in api.conversation_catalog(user="alice")], ["session-alice"])

    def test_conversation_catalog_returns_saved_task_policy(self):
        rows = [{"id": "session-alice", "topic": "Alice", "modified": "2026-01-01T00:00:00Z", "provider": "p", "model": "m"}]
        policy = {"profile": "finance", "executionMode": "prompt", "networkMode": "internet"}
        meta = {"conversations": {"session-alice": {"owner": "alice", "taskPolicy": policy}}}
        with mock.patch.object(api.legacy, "session_catalog", return_value=rows), mock.patch.object(api, "metadata", return_value=meta), mock.patch.object(api.legacy, "session_path", side_effect=lambda value, root=None: Path(f"/tmp/{value}.jsonl")), mock.patch.object(api, "model_details", return_value={}):
            self.assertEqual(api.conversation_catalog(user="alice")[0]["taskPolicy"], policy)

    def test_conversation_policy_is_persisted_and_role_checked(self):
        with tempfile.TemporaryDirectory() as directory:
            meta_path = Path(directory) / "metadata.json"
            meta_path.write_text(json.dumps({"conversations": {"session-alice": {"owner": "alice"}}}))
            policy = {"profile": "development", "executionMode": "prompt", "networkMode": "internet", "confirmationMode": "prompt"}
            with mock.patch.object(api, "META", meta_path), mock.patch.object(api.legacy, "session_path", return_value=Path("/tmp/session-alice.jsonl")):
                result = api.update_conversation("session-alice", "policy", policy, "alice", "user")
                self.assertEqual(result["taskPolicy"], policy)
                self.assertEqual(json.loads(meta_path.read_text())["conversations"]["session-alice"]["taskPolicy"], policy)
                with self.assertRaisesRegex(ValueError, "power-user"):
                    api.update_conversation("session-alice", "policy", {**policy, "networkMode": "full"}, "alice", "user")

    def test_persistent_confirmation_requires_matching_owned_saved_scope(self):
        saved = {"profile": "development", "executionMode": "task", "networkMode": "internet", "approvalMode": "manual", "confirmationMode": "always", "localPaths": []}
        meta = {"projects": {"p_" + "a" * 24: {"owner": "alice", "taskPolicy": saved}}, "conversations": {"session-alice": {"owner": "alice", "taskPolicy": saved}}}
        with mock.patch.object(api, "metadata", return_value=meta):
            self.assertTrue(api.persistent_confirmation_allowed(saved, "session-alice", None, "alice"))
            self.assertTrue(api.persistent_confirmation_allowed(saved, None, "p_" + "a" * 24, "alice"))
            self.assertFalse(api.persistent_confirmation_allowed({**saved, "networkMode": "lan"}, "session-alice", None, "alice"))
            self.assertFalse(api.persistent_confirmation_allowed(saved, "session-alice", None, "bob"))

    def test_projects_are_owner_scoped_and_count_their_chats(self):
        alice_id = "p_" + "a" * 24
        bob_id = "p_" + "b" * 24
        meta = {"projects": {alice_id: {"owner": "alice", "name": "Alpha", "pinned": True}, bob_id: {"owner": "bob", "name": "Private"}}, "conversations": {"session-alice": {"owner": "alice", "projectId": alice_id}, "session-bob-12": {"owner": "bob", "projectId": bob_id}}}
        with mock.patch.object(api, "metadata", return_value=meta):
            projects = api.project_catalog("alice")
        self.assertEqual([row["id"] for row in projects], [alice_id])
        self.assertEqual(projects[0]["conversationCount"], 1)

    def test_project_crud_moves_and_safely_detaches_conversations(self):
        with tempfile.TemporaryDirectory() as directory:
            meta_path = Path(directory) / "metadata.json"
            meta_path.write_text(json.dumps({"projects": {}, "conversations": {"session-alice": {"owner": "alice"}}}))
            with mock.patch.object(api, "META", meta_path), mock.patch.object(api.legacy, "audit"), mock.patch.dict(api.os.environ, {"PRIME_TASK_RUNTIME": "openshell", "PRIME_RUNNER_STORAGE": str(Path(directory) / "users")}):
                project = api.create_project({"name": "Spark work", "icon": "code", "color": "violet", "instructions": "Keep tests green.", "taskPolicy": {"profile": "development", "executionMode": "deny", "networkMode": "internet", "approvalMode": "manual"}}, "alice")
                api.update_conversation("session-alice", "project", project["id"], "alice", "user")
                updated = api.update_project(project["id"], {"name": "Spark UI", "pinned": True}, "alice")
                self.assertEqual(updated["name"], "Spark UI")
                self.assertTrue(updated["pinned"])
                self.assertEqual(updated["taskPolicy"], {"profile": "development", "executionMode": "deny", "networkMode": "internet", "approvalMode": "manual", "confirmationMode": "prompt", "localPaths": []})
                with self.assertRaisesRegex(ValueError, "Project not found"):
                    api.update_project(project["id"], {"name": "Stolen"}, "bob")
                result = api.delete_project(project["id"], "alice")
            saved = json.loads(meta_path.read_text())
            self.assertEqual(result["detachedConversations"], 1)
            self.assertNotIn("projectId", saved["conversations"]["session-alice"])
            self.assertNotIn(project["id"], saved["projects"])

    def test_promote_conversation_to_new_project_moves_assets_and_policy(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            uploads = root / "uploads"
            (uploads / "alice").mkdir(parents=True)
            source = uploads / "alice/source.txt"
            source.write_text("reference")
            file_id = base64.urlsafe_b64encode("alice/source.txt".encode()).decode().rstrip("=")
            policy = {"profile": "development", "executionMode": "prompt", "networkMode": "restricted", "approvalMode": "manual", "confirmationMode": "prompt", "localPaths": []}
            meta_path = root / "metadata.json"
            meta_path.write_text(json.dumps({"projects": {}, "conversations": {"session-alice": {"owner": "alice", "taskPolicy": policy, "fileIds": [file_id]}}, "files": {"alice/source.txt": {"owner": "alice"}}}))
            with mock.patch.object(api, "META", meta_path), mock.patch.object(api.legacy, "UPLOADS", uploads), mock.patch.object(api.legacy, "audit"):
                result = api.promote_conversation({"id": "session-alice", "project": {"name": "Promoted Work", "icon": "code", "color": "green"}}, "alice", "user")
            saved = json.loads(meta_path.read_text())
            self.assertTrue(result["created"])
            self.assertEqual(result["relatedFiles"], 1)
            self.assertEqual(result["project"]["taskPolicy"], policy)
            self.assertEqual(result["project"]["fileIds"], [file_id])
            self.assertEqual(saved["conversations"]["session-alice"]["projectId"], result["project"]["id"])
            self.assertEqual(saved["conversations"]["session-alice"]["fileIds"], [file_id])

    def test_promote_conversation_to_existing_project_preserves_defaults(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            uploads = root / "uploads"
            (uploads / "alice").mkdir(parents=True)
            (uploads / "alice/project.txt").write_text("project")
            (uploads / "alice/chat.txt").write_text("chat")
            project_file = base64.urlsafe_b64encode("alice/project.txt".encode()).decode().rstrip("=")
            chat_file = base64.urlsafe_b64encode("alice/chat.txt".encode()).decode().rstrip("=")
            project_id = "p_" + "d" * 24
            project_policy = {"profile": "finance", "executionMode": "deny", "networkMode": "restricted", "approvalMode": "manual", "localPaths": []}
            conversation_policy = {"profile": "development", "executionMode": "prompt", "networkMode": "restricted", "approvalMode": "manual", "localPaths": []}
            meta_path = root / "metadata.json"
            meta_path.write_text(json.dumps({
                "projects": {project_id: {"owner": "alice", "name": "Existing", "fileIds": [project_file], "taskPolicy": project_policy}},
                "conversations": {"session-alice": {"owner": "alice", "taskPolicy": conversation_policy, "fileIds": [chat_file]}},
                "files": {"alice/project.txt": {"owner": "alice"}, "alice/chat.txt": {"owner": "alice"}},
            }))
            with mock.patch.object(api, "META", meta_path), mock.patch.object(api.legacy, "UPLOADS", uploads), mock.patch.object(api.legacy, "audit"):
                result = api.promote_conversation({"id": "session-alice", "projectId": project_id}, "alice", "user")
            saved = json.loads(meta_path.read_text())
            self.assertFalse(result["created"])
            self.assertEqual(result["project"]["taskPolicy"], project_policy)
            self.assertEqual(result["project"]["fileIds"], [project_file, chat_file])
            self.assertEqual(saved["projects"][project_id]["taskPolicy"], project_policy)
            self.assertEqual(saved["conversations"]["session-alice"]["projectId"], project_id)

    def test_project_policy_defaults_respect_role_limits(self):
        with tempfile.TemporaryDirectory() as directory:
            meta_path = Path(directory) / "metadata.json"
            meta_path.write_text(json.dumps({"projects": {}, "conversations": {}}))
            with mock.patch.object(api, "META", meta_path), mock.patch.object(api.legacy, "audit"), mock.patch.dict(api.os.environ, {"PRIME_TASK_RUNTIME": "openshell", "PRIME_RUNNER_STORAGE": str(Path(directory) / "users")}):
                with self.assertRaisesRegex(ValueError, "power-user"):
                    api.create_project({"name": "Too broad", "taskPolicy": {"networkMode": "full"}}, "alice", "user")
                project = api.create_project({"name": "Admin project", "taskPolicy": {"profile": "finance", "executionMode": "login", "networkMode": "lan", "approvalMode": "auto", "localPaths": ["/srv/research"]}}, "admin", "admin")
            self.assertEqual(project["taskPolicy"]["localPaths"], ["/srv/research"])
            self.assertEqual(project["taskPolicy"]["approvalMode"], "auto")

    def test_project_context_uses_container_visible_source_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            uploads = root / "uploads"
            uploads.mkdir()
            source = uploads / "alice-reference.txt"
            source.write_text("reference")
            file_id = base64.urlsafe_b64encode(source.name.encode()).decode().rstrip("=")
            project_id = "p_" + "c" * 24
            (root / "users/alice/prime/agent/project-sources").mkdir(parents=True)
            meta = {"projects": {project_id: {"owner": "alice", "name": "Alpha", "instructions": "Be concise", "fileIds": [file_id]}}, "files": {source.name: {"owner": "alice"}}}
            with mock.patch.object(api, "metadata", return_value=meta), mock.patch.object(api.legacy, "UPLOADS", uploads), mock.patch.dict(api.os.environ, {"PRIME_TASK_RUNTIME": "openshell", "PRIME_RUNNER_STORAGE": str(root / "users")}):
                with mock.patch.object(api, "grant_runtime_access") as grant:
                    context = api.project_context(project_id, "alice")
                    grant.assert_any_call(root / "users/alice/prime/agent/project-sources" / project_id, directory=True)
            self.assertIn("Project instructions", context)
            self.assertIn(f"/home/prime/.prime/agent/project-sources/{project_id}/01-alice-reference.txt", context)
            self.assertNotIn(str(uploads), context)

    def test_hidden_project_context_is_removed_from_visible_user_message(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            session = root / "session-alice.jsonl"
            session.write_text(json.dumps({"type": "message", "message": {"id": "m1", "role": "user", "content": [{"type": "text", "text": "Visible request\n\n<prime_project_context>\nSecret instructions\n</prime_project_context>"}]}}) + "\n")
            with mock.patch.object(api, "metadata", return_value={"conversations": {"session-alice": {"owner": "alice"}}}), mock.patch.object(api, "session_root", return_value=root), mock.patch.object(api, "MESSAGE_CACHE_DIR", root / "cache"):
                rows = api.conversation_messages("session-alice", "alice")
            self.assertEqual(rows[0]["text"], "Visible request")

    def test_new_conversation_stores_original_policy_preference(self):
        with tempfile.TemporaryDirectory() as directory:
            meta_path = Path(directory) / "metadata.json"
            meta_path.write_text('{"conversations":{}}')
            task = {"sessionId": "session-new-1234", "thinking": "high", "provider": "p", "model": "m", "routingMode": "default", "routeReason": "default", "owner": "alice", "fileIds": ["upload-a"], "persistPolicyOnSessionCreate": True, "policyPreference": {"profile": "cad", "executionMode": "prompt", "networkMode": "restricted"}}
            with mock.patch.object(api, "META", meta_path):
                task["codeGenerationRoute"] = True
                api.store_task_route(task)
            saved = json.loads(meta_path.read_text())["conversations"]["session-new-1234"]
            self.assertEqual(saved["taskPolicy"], task["policyPreference"])
            self.assertEqual(saved["fileIds"], ["upload-a"])
            self.assertTrue(saved["codeGenerationRoute"])

    def test_conversation_catalog_uses_cache_during_temporary_permission_change(self):
        rows = [{"id": "session-alice", "topic": "Alice", "modified": "2026-01-01T00:00:00Z", "provider": "p", "model": "m"}]
        meta = {"conversations": {"session-alice": {"owner": "alice"}}}
        api.SESSION_CACHE.pop("alice", None)
        with mock.patch.object(api.legacy, "session_catalog", side_effect=[rows, PermissionError("temporarily protected")]), mock.patch.object(api, "metadata", return_value=meta), mock.patch.object(api.legacy, "session_path", side_effect=lambda value, root=None: Path(f"/tmp/{value}.jsonl")), mock.patch.object(api, "model_details", return_value={}):
            self.assertEqual([row["id"] for row in api.conversation_catalog(user="alice")], ["session-alice"])
            self.assertEqual([row["id"] for row in api.conversation_catalog(user="alice")], ["session-alice"])
        api.SESSION_CACHE.pop("alice", None)

    def test_conversation_catalog_does_not_replace_cache_with_empty_during_task(self):
        rows = [{"id": "session-alice", "topic": "Alice", "modified": "2026-01-01T00:00:00Z", "provider": "p", "model": "m"}]
        meta = {"conversations": {"session-alice": {"owner": "alice"}}}
        task_id = "d" * 32
        api.SESSION_CACHE.pop("alice", None)
        api.TASKS[task_id] = {"owner": "alice", "status": "running"}
        try:
            with mock.patch.object(api.legacy, "session_catalog", side_effect=[rows, []]), mock.patch.object(api, "metadata", return_value=meta), mock.patch.object(api.legacy, "session_path", side_effect=lambda value, root=None: Path(f"/tmp/{value}.jsonl")), mock.patch.object(api, "model_details", return_value={}):
                self.assertEqual([row["id"] for row in api.conversation_catalog(user="alice")], ["session-alice"])
                self.assertEqual([row["id"] for row in api.conversation_catalog(user="alice")], ["session-alice"])
        finally:
            api.TASKS.pop(task_id, None)
            api.SESSION_CACHE.pop("alice", None)

    def test_conversation_catalog_uses_persisted_cache_after_api_restart(self):
        rows = [{"id": "session-alice", "topic": "Alice", "modified": "2026-01-01T00:00:00Z", "provider": "p", "model": "m"}]
        meta = {"conversations": {"session-alice": {"owner": "alice"}}, "sessionCatalogCache": {"alice": rows}}
        api.SESSION_CACHE.pop("alice", None)
        try:
            with mock.patch.dict(api.os.environ, {"PRIME_TASK_RUNTIME": "openshell"}), mock.patch.object(api.os, "access", return_value=False), mock.patch.object(api, "metadata", return_value=meta), mock.patch.object(api.legacy, "session_path", side_effect=PermissionError("protected")), mock.patch.object(api, "model_details", return_value={}):
                self.assertEqual([row["id"] for row in api.conversation_catalog(user="alice")], ["session-alice"])
        finally:
            api.SESSION_CACHE.pop("alice", None)

    def test_usage_keeps_last_good_summary_when_task_protects_session_tree(self):
        summary = {"windows": {"today": {"model": {"tokens": 42}}}}
        rows = [{"id": "session-alice"}]
        api.USAGE_CACHE.pop("alice", None)
        try:
            with mock.patch.object(api, "session_root", return_value=Path("/tmp/sessions")), mock.patch.object(api, "cached_session_catalog", return_value=rows), mock.patch.object(api.legacy, "session_path", side_effect=[Path("/tmp/sessions/session-alice.jsonl"), PermissionError("protected")]), mock.patch.object(api.legacy, "usage_summary", return_value=summary) as usage:
                self.assertEqual(api.usage_for_user("alice"), summary)
                self.assertEqual(api.usage_for_user("alice"), summary)
                usage.assert_called_once()
        finally:
            api.USAGE_CACHE.pop("alice", None)

    def test_known_conversation_update_does_not_stat_protected_session(self):
        meta = {"conversations": {"session-alice": {"owner": "alice"}}}
        with mock.patch.object(api, "metadata", return_value=meta), mock.patch.object(api, "save_metadata") as save, mock.patch.object(api.legacy, "session_path", side_effect=PermissionError("protected")):
            result = api.update_conversation("session-alice", "pin", True, "alice", "user")
        self.assertTrue(result["pinned"])
        save.assert_called_once()

    def test_session_stems_tolerates_temporarily_inaccessible_tree(self):
        inaccessible = mock.Mock()
        inaccessible.glob.side_effect = PermissionError("temporarily protected")
        with mock.patch.object(api, "session_root", return_value=inaccessible):
            self.assertEqual(api.session_stems("alice"), set())

    def test_broker_exit_marks_task_failed_without_exposing_details(self):
        task_id = "c" * 32
        api.TASKS[task_id] = {"id": task_id, "owner": "alice", "status": "running", "progressEvents": []}
        try:
            api.apply_task_event(task_id, {"type": "broker_exit", "exitCode": 17})
            self.assertEqual(api.TASKS[task_id]["rpcError"], "OpenShell task runtime exited")
            self.assertNotIn("exitCode", api.TASKS[task_id])
        finally:
            api.TASKS.pop(task_id, None)

    def test_failed_pretranscript_task_recovers_submitted_prompt_as_conversation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            meta_path = root / "metadata.json"
            meta_path.write_text(json.dumps({"conversations": {}, "tasks": {}}))
            task = {
                "id": "f" * 32,
                "owner": "alice",
                "submittedMessage": "Please do not lose this prompt.",
                "rpcError": "OpenShell task runtime exited",
                "provider": "spark-nemotron",
                "model": "nemotron-3.5-lightning",
                "thinking": "low",
                "startedEpoch": api.time.time(),
                "policyPreference": {"profile": "development", "executionMode": "deny", "networkMode": "restricted"},
                "persistPolicyOnSessionCreate": True,
            }
            with mock.patch.object(api, "META", meta_path), mock.patch.object(api, "session_root", return_value=root / "sessions"), mock.patch.object(api, "MESSAGE_CACHE_DIR", root / "cache"):
                session_id = api.recover_failed_task_conversation(task, "failed")
                messages = api.conversation_messages(session_id, "alice")
            self.assertEqual(messages[0]["role"], "user")
            self.assertEqual(messages[0]["text"], "Please do not lose this prompt.")
            self.assertEqual(messages[1]["role"], "assistant")
            self.assertIn("OpenShell task runtime exited", messages[1]["text"])
            saved = json.loads(meta_path.read_text())
            self.assertEqual(saved["conversations"][session_id]["recoveredFromTask"], task["id"])
            self.assertEqual(saved["conversations"][session_id]["taskPolicy"]["profile"], "development")

    def test_finished_task_status_is_written_to_metadata(self):
        with tempfile.TemporaryDirectory() as directory:
            meta_path = Path(directory) / "metadata.json"
            meta_path.write_text(json.dumps({"conversations": {}, "tasks": {"t1": {"owner": "alice", "status": "running", "prompt": "resume"}}}))
            task = {"id": "t1", "owner": "alice", "sessionId": "session-alice", "projectId": "project-1", "finished": "2026-09-14T16:00:00Z"}
            with mock.patch.object(api, "META", meta_path):
                api.record_task_finished(task, "failed")
            saved = json.loads(meta_path.read_text())["tasks"]["t1"]
            self.assertEqual(saved["status"], "failed")
            self.assertEqual(saved["sessionId"], "session-alice")
            self.assertEqual(saved["projectId"], "project-1")
            self.assertEqual(saved["finishedAt"], "2026-09-14T16:00:00Z")

    def test_admin_status_checks_openshell_broker_as_system_service(self):
        calls = []
        def fake_run(args, **kwargs):
            calls.append(args)
            return mock.Mock(stdout="active\n", returncode=0)
        with mock.patch.object(api.subprocess, "run", side_effect=fake_run), mock.patch.object(api.shutil, "disk_usage", return_value=mock.Mock(total=10, used=4, free=6)), mock.patch.object(api.legacy, "upload_storage_bytes", return_value=0), mock.patch.object(api, "upload_rows", return_value=[]), mock.patch.object(api, "metadata", return_value={}), mock.patch.object(api, "task_snapshot", return_value=[]), mock.patch.object(api, "update_status", return_value={}):
            services = api.admin_status()["services"]
        self.assertEqual(services["prime-runner-broker"], "active")
        self.assertIn(["systemctl", "is-active", "prime-runner-broker"], calls)
        self.assertIn(["systemctl", "is-active", "prime-model-gateway"], calls)
        self.assertIn(["systemctl", "--user", "is-active", "prime-dashboard-api"], calls)
        self.assertIn(["systemctl", "--user", "is-active", "vllm-qwen4"], calls)

    def test_container_sessions_are_resolved_per_authenticated_owner(self):
        with tempfile.TemporaryDirectory() as directory, mock.patch.dict(api.os.environ, {"PRIME_TASK_RUNTIME":"openshell", "PRIME_RUNNER_STORAGE":directory}):
            self.assertEqual(api.session_root("alice"), Path(directory)/"alice/prime/agent/sessions")
            self.assertNotEqual(api.session_root("alice"), api.session_root("bob"))
            with self.assertRaisesRegex(ValueError, "owner"):
                api.session_root("../escape")

    def test_initial_admin_cache_cannot_be_deleted(self):
        with self.assertRaisesRegex(ValueError, "initial administrator"):
            api.purge_user_cache("dbyte")

    def test_user_cache_purge_includes_persisted_logs_and_usage(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sessions = root / "sessions"; uploads = root / "uploads"; logs = root / "logs"; cache = root / "message-cache"
            sessions.mkdir(); uploads.mkdir(); logs.mkdir()
            (cache / "alice").mkdir(parents=True)
            (cache / "alice/session-alice.json").write_text("cached private chat")
            (sessions / "session-alice.jsonl").write_text("{}\n")
            (uploads / "alice" ).mkdir()
            (uploads / "alice/file.txt").write_text("private")
            (logs / "task-alice.log").write_text("private log")
            meta_path = root / "metadata.json"
            meta_path.write_text(json.dumps({"conversations": {"session-alice": {"owner": "alice"}}, "files": {"alice/file.txt": {"owner": "alice"}}, "tasks": {"task-alice": {"owner": "alice"}}}))
            ledger = root / "ledger.jsonl"
            ledger.write_text(json.dumps({"owner": "alice", "taskId": "task-alice"}) + "\n" + json.dumps({"owner": "bob", "taskId": "task-bob"}) + "\n")
            with mock.patch.object(api, "META", meta_path), mock.patch.object(api, "LEDGER", ledger), mock.patch.object(api, "TASK_LOGS", logs), mock.patch.object(api, "MESSAGE_CACHE_DIR", cache), mock.patch.object(api, "USER_TRASH", root / "trash"), mock.patch.object(api.legacy, "SESSIONS", sessions), mock.patch.object(api.legacy, "UPLOADS", uploads), mock.patch.object(api.legacy, "audit"):
                result = api.purge_user_cache("alice")
            self.assertEqual((result["sessions"], result["files"], result["logs"], result["usageRecords"]), (1, 1, 1, 1))
            self.assertFalse((logs / "task-alice.log").exists())
            self.assertFalse((cache / "alice").exists())
            self.assertNotIn("alice", ledger.read_text())
            self.assertIn("bob", ledger.read_text())

    def test_provider_catalog_never_returns_stored_key(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            auth = root / "auth.json"; provider_settings = root / "provider-settings.json"; models = root / "models.json"
            models.write_text('{"providers":{}}')
            with mock.patch.object(api, "PROVIDER_AUTH", auth), mock.patch.object(api.legacy, "PROVIDER_SETTINGS", provider_settings), mock.patch.object(api.legacy, "MODEL_CONFIG", models), mock.patch.object(api.legacy, "openai_env_configured", return_value=False), mock.patch.object(api.legacy, "audit"):
                api.configure_provider({"provider": "google", "values": {"apiKey": "private-test-key-value"}})
                catalog = json.dumps(api.provider_catalog())
            self.assertNotIn("private-test-key-value", catalog)
            self.assertTrue(next(row for row in json.loads(catalog) if row["id"] == "google")["configured"])
            self.assertEqual(json.loads(auth.read_text())["google"]["type"], "api_key")
            self.assertEqual(auth.stat().st_mode & 0o777, 0o600)

    def test_custom_provider_preserves_existing_models(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            auth = root / "auth.json"; provider_settings = root / "provider-settings.json"; models = root / "models.json"
            models.write_text(json.dumps({"providers": {"spark-local": {"models": [{"id": "local"}]}}}))
            payload = {"provider": "custom-openai", "values": {"providerId": "lab-model", "baseUrl": "http://127.0.0.1:9000/v1", "apiKey": "custom-private-key", "modelId": "test-model", "contextWindow": "32768", "maxTokens": "4096"}}
            with mock.patch.object(api, "PROVIDER_AUTH", auth), mock.patch.object(api.legacy, "PROVIDER_SETTINGS", provider_settings), mock.patch.object(api.legacy, "MODEL_CONFIG", models), mock.patch.object(api.legacy, "openai_env_configured", return_value=False), mock.patch.object(api.legacy, "audit"):
                api.configure_provider(payload)
            saved = json.loads(models.read_text())["providers"]
            self.assertIn("spark-local", saved)
            self.assertEqual(saved["lab-model"]["apiKey"], "PRIME_CUSTOM_LAB_MODEL_API_KEY")
            self.assertEqual(json.loads(provider_settings.read_text())["PRIME_CUSTOM_LAB_MODEL_API_KEY"], "custom-private-key")

    def settings(self, provider="spark-nemotron", model="nemotron-3.5-lightning", qwen=True, codex=False):
        enabled = ["spark-nemotron/nemotron-3.5-lightning"]
        if qwen:
            enabled.append("spark-qwen/qwen4-fp8")
        if codex:
            enabled.append("openai-codex/gpt-5.6-sol")
        return {"provider": provider, "model": model, "thinking": "low", "enabledModels": enabled}

    def test_specialist_prompt_routes_to_qwen(self):
        route = api.route_task("Review this STL for printability and clearances", self.settings())
        self.assertEqual((route["provider"], route["model"]), api.QWEN_ROUTE)
        self.assertEqual(route["routingMode"], "automatic")

    def test_code_generation_routes_to_qwen_in_every_profile(self):
        for profile in ("general", "development", "cad", "finance", "review", "network-operations"):
            with self.subTest(profile=profile):
                route = api.route_task("Write a Python script for this", self.settings(), profile=profile)
                self.assertEqual((route["provider"], route["model"]), api.QWEN_ROUTE)
                self.assertTrue(route["codeGenerationRoute"])

    def test_code_policy_only_excludes_nemotron_not_external_models(self):
        with mock.patch.object(api, "routing_rules", return_value=[{"enabled": True, "scope": "always", "triggers": ["write"], "provider": "spark-nemotron", "model": "nemotron-3.5-lightning", "name": "custom"}]):
            for directive in ("/nemotron", "Use Nemotron", ""):
                route = api.route_task(directive + " write a script", self.settings(codex=True))
                self.assertEqual((route["provider"], route["model"]), api.QWEN_ROUTE)
            route = api.route_task('/codex write a script', self.settings(codex=True))
            self.assertEqual((route['provider'], route['model']), api.CODEX_ROUTE)

    def test_selected_external_model_can_implement_code(self):
        route = api.route_task('Write a Python script', self.settings(*api.CODEX_ROUTE, codex=True), profile='development')
        self.assertEqual((route['provider'], route['model']), api.CODEX_ROUTE)

    def test_automation_profiles_do_not_need_coding_keywords(self):
        for profile in ("network-operations", "development"):
            route = api.route_task("continue", self.settings(), profile=profile)
            self.assertEqual(route["model"], api.QWEN_ROUTE[1])

    def test_code_followup_retains_qwen_but_noncode_can_select_nemotron(self):
        previous = {"codeGenerationRoute": True}
        route = api.route_task("do it", self.settings(), profile="general", previous_route=previous)
        self.assertEqual(route["model"], api.QWEN_ROUTE[1])
        route = api.route_task("/nemotron summarize the findings", self.settings(), profile="general", previous_route=previous)
        self.assertEqual(route["model"], api.NEMOTRON_ROUTE[1])
        self.assertFalse(route.get("codeGenerationRoute", False))

    def test_code_never_falls_back_to_nemotron_when_qwen_disabled(self):
        with self.assertRaisesRegex(ValueError, "Qwen must be enabled"):
            api.route_task("write a script", self.settings(qwen=False))

    def test_noncode_conversation_stays_with_nemotron(self):
        route = api.route_task("Summarize the meeting notes", self.settings(), profile="general")
        self.assertEqual(route["model"], api.NEMOTRON_ROUTE[1])

    def test_explicit_model_route_overrides_specialist_match(self):
        route = api.route_task("Use Nemotron to review this portfolio", self.settings())
        self.assertEqual((route["provider"], route["model"]), api.NEMOTRON_ROUTE)
        self.assertEqual(route["routingMode"], "explicit")

    def test_explicit_codex_route_uses_chatgpt_subscription_model(self):
        route = api.route_task("Ask Codex to recommend the architecture", self.settings(codex=True))
        self.assertEqual((route["provider"], route["model"]), api.CODEX_ROUTE)
        self.assertEqual(route["routingMode"], "explicit")

    def test_slash_directive_overrides_conflicting_prompt_phrases(self):
        route = api.route_task("/qwen use Codex to review this chart", self.settings(codex=True))
        self.assertEqual((route["provider"], route["model"]), api.QWEN_ROUTE)
        self.assertEqual(route["routeReason"], "Explicit /qwen directive selected.")

    def test_architecture_rule_routes_to_codex_when_nemotron_is_default(self):
        route = api.route_task("Create the software architecture plan", self.settings(codex=True))
        self.assertEqual((route["provider"], route["model"]), api.CODEX_ROUTE)
        self.assertEqual(route["routingMode"], "automatic")

    def test_routing_rule_crud_is_atomic_and_validated(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "rules.json"
            model = {"provider": "openai-codex", "model": "gpt-5.6-sol", "configured": True}
            rule = {"name": "Architecture", "priority": 750, "scope": "nemotron-default", "provider": model["provider"], "model": model["model"], "triggers": ["architecture plan"], "enabled": True}
            with mock.patch.object(api, "ROUTING_RULES", path), mock.patch.object(api.legacy, "model_catalog", return_value=[model]), mock.patch.object(api.legacy, "audit"):
                added = api.update_routing_rules({"action": "add", "rule": rule})["rules"]
                created = next(row for row in added if row["name"] == "Architecture")
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)
                with self.assertRaisesRegex(ValueError, "confirmation"):
                    api.update_routing_rules({"action": "delete", "id": created["id"]})
                result = api.update_routing_rules({"action": "delete", "id": created["id"], "confirm": f'delete-routing-rule-{created["id"]}'})
                self.assertFalse(any(row["id"] == created["id"] for row in result["rules"]))

    def test_disabled_qwen_falls_back_visibly(self):
        route = api.route_task("Use Qwen for this chart", self.settings(qwen=False))
        self.assertEqual((route["provider"], route["model"]), api.NEMOTRON_ROUTE)
        self.assertEqual(route["routingMode"], "fallback")

    def test_manual_frontier_default_is_preserved(self):
        settings = self.settings("openai", "gpt-5.4")
        route = api.route_task("Review this portfolio", settings)
        self.assertEqual((route["provider"], route["model"]), ("openai", "gpt-5.4"))
        self.assertEqual(route["routingMode"], "default")

    def test_archive_traversal_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "unsafe.zip"
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr("../../escape.txt", "no")
            with self.assertRaisesRegex(ValueError, "unsafe path"):
                api.inspect_archive(path)

    def test_archive_symlink_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "link.zip"
            info = zipfile.ZipInfo("link")
            info.external_attr = (0o120777 << 16)
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr(info, "target")
            with self.assertRaisesRegex(ValueError, "symbolic links"):
                api.inspect_archive(path)

    def test_upload_identifier_cannot_escape_root(self):
        original = api.legacy.UPLOADS
        with tempfile.TemporaryDirectory() as directory:
            api.legacy.UPLOADS = Path(directory) / "uploads"
            api.legacy.UPLOADS.mkdir()
            encoded = "Li4vb3V0c2lkZQ"
            with self.assertRaisesRegex(ValueError, "File not found"):
                api.upload_path(encoded)
        api.legacy.UPLOADS = original

    def test_skill_request_and_admin_approval_install_reviewed_archive(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            uploads = root / "uploads"
            uploads.mkdir()
            archive_path = uploads / "alice-sample.zip"
            with zipfile.ZipFile(archive_path, "w") as archive:
                archive.writestr("sample/SKILL.md", "# Sample\n")
                archive.writestr("sample/reference.txt", "reviewed")
                archive.writestr("sample/credential-requirements.json", json.dumps({'version': 1, 'credentials': [
                    {'id': 'service', 'label': 'Service', 'fields': [{'id': 'token', 'label': 'Token'}]}]}))
            relative = archive_path.relative_to(uploads).as_posix()
            file_id = base64.urlsafe_b64encode(relative.encode()).decode().rstrip("=")
            meta_path = root / "metadata.json"
            meta_path.write_text(json.dumps({"files": {relative: {"owner": "alice"}}, "skills": {}, "projects": {}, "conversations": {}}))
            with mock.patch.object(api, "META", meta_path), mock.patch.object(api.legacy, "UPLOADS", uploads), mock.patch.object(api.legacy, "audit"), mock.patch.dict(api.os.environ, {"PRIME_RUNNER_WORKSPACE_ROOT": str(root / "tasks")}):
                requested = api.request_skill({"name": "Sample Skill", "description": "Does useful work", "sourceFileId": file_id, "permissions": ["instructions"], "dependencies": ["httpx"]}, "alice")
                self.assertEqual(requested["status"], "pending")
                self.assertEqual(requested['credentialRequirements'][0]['id'], 'service')
                self.assertEqual(api.skill_catalog("bob"), [])
                approved = api.review_skill({"id": requested["id"], "action": "approve"}, "admin")
                installed = root / "tasks/alice/.prime/agent/skills/sample-skill"
                self.assertEqual(approved["status"], "installed")
                self.assertEqual(approved['credentialRequirements'], requested['credentialRequirements'])
                self.assertEqual((installed / "SKILL.md").read_text(), "# Sample\n")
                self.assertFalse((root / "tasks/alice/.venv").exists())

    def test_changed_skill_archive_cannot_install_reviewed_credentials(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'skill.zip'
            with zipfile.ZipFile(path, 'w') as archive:
                archive.writestr('SKILL.md', '# Changed after request')
            with mock.patch.object(api, 'upload_path', return_value=path), mock.patch.object(api, 'skill_install_root') as install_root:
                with self.assertRaisesRegex(ValueError, 'changed after review'):
                    api.install_skill_archive({'sourceFileId': 'fixture', 'owner': 'alice', 'sourceHash': '0' * 64})
                install_root.assert_not_called()

    def test_skill_archive_traversal_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "unsafe-skill.zip"
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr("SKILL.md", "# Unsafe")
                archive.writestr("../escape", "no")
            with self.assertRaisesRegex(ValueError, "unsafe path"):
                api.inspect_skill_archive(path)

    def test_system_tool_request_requires_image_instead_of_installing(self):
        skill_id = "s_" + "a" * 24
        with tempfile.TemporaryDirectory() as directory:
            meta_path = Path(directory) / "metadata.json"
            meta_path.write_text(json.dumps({"skills": {skill_id: {"owner": "alice", "name": "Scanner", "slug": "scanner", "status": "pending", "enabled": False, "systemTools": ["masscan"]}}, "projects": {}, "conversations": {}}))
            with mock.patch.object(api, "META", meta_path), mock.patch.object(api.legacy, "audit"):
                result = api.review_skill({"id": skill_id, "action": "approve"}, "admin")
            self.assertEqual(result["status"], "image-required")
            self.assertFalse(result["enabled"])

    def test_project_skills_require_an_enabled_owned_install(self):
        skill_id = "s_" + "b" * 24
        meta = {"skills": {skill_id: {"owner": "alice", "name": "Reviewed", "slug": "reviewed", "status": "installed", "enabled": True}}, "projects": {}, "conversations": {}}
        with mock.patch.object(api, "metadata", return_value=meta), mock.patch.object(api, "normalize_file_ids", return_value=[]):
            fields = api.normalize_project_fields({"name": "Work", "skillIds": [skill_id]}, "alice")
            self.assertEqual(fields["skillIds"], [skill_id])
            with self.assertRaisesRegex(ValueError, "unavailable"):
                api.normalize_project_fields({"name": "Work", "skillIds": [skill_id]}, "bob")

    def test_installed_skill_inventory_is_owner_scoped_and_project_selectable(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            index = home / ".prime/agent/skill-inventory.json"
            index.parent.mkdir(parents=True)
            index.write_text(json.dumps({"owner": "alice", "skills": [
                {"id": "managed:bmc-html5-kvm", "slug": "bmc-html5-kvm", "name": "bmc-html5-kvm", "description": "BMC console"},
                {"id": "nvidia:cuda", "slug": "cuda", "name": "cuda", "description": "CUDA help"},
                {"id": "nvidia:../unsafe", "slug": "../unsafe", "name": "unsafe"}]}))
            with mock.patch.object(api.legacy, "HOME", home), mock.patch.object(api, "metadata", return_value={"skills": {}}):
                self.assertEqual(len(api.installed_skill_inventory("alice")), 2)
                self.assertEqual(api.installed_skill_inventory("bob"), [])
                self.assertEqual(api.normalize_skill_ids(["nvidia:cuda"], "alice"), ["nvidia:cuda"])
                with self.assertRaisesRegex(ValueError, "unavailable"):
                    api.normalize_skill_ids(["nvidia:cuda"], "bob")

    def test_explicit_shared_inventory_is_visible_to_both_users_without_personal_leak(self):
        with tempfile.TemporaryDirectory() as directory:
            home=Path(directory); root=home/'.prime/agent'; root.mkdir(parents=True)
            shared={'version':1,'scope':'global','generation':'a'*64,'skills':[
                {'id':'managed:bmc-headless-browser','slug':'bmc-headless-browser','name':'Browser','description':'Shared'}]}
            api.credential_declarations._write(root/'global-skill-inventory.json',json.dumps(shared).encode())
            (root/'skill-inventory.json').write_text(json.dumps({'owner':'alice','skills':[
                {'id':'managed:private','slug':'private','name':'Personal'}]}))
            meta={'projects':{'p_'+'b'*24:{'owner':'bob','name':'Work','skillIds':[]}},'skills':{}}
            with mock.patch.object(api.legacy,'HOME',home), mock.patch.object(api,'metadata',return_value=meta), mock.patch.object(api,'save_metadata'), mock.patch.object(api,'normalize_file_ids',return_value=[]):
                rows=api.available_project_skills('bob')
                self.assertEqual([r['id'] for r in rows],['managed:bmc-headless-browser'])
                self.assertEqual(rows[0]['runtimePrefix'],'shared-skills/'+'a'*64+'/')
                payload={'projectId':'p_'+'b'*24,'skillId':rows[0]['id']}
                result=api.add_project_skill(payload,'bob')
                self.assertEqual(result['skillIds'],[rows[0]['id']])
                self.assertEqual(api.add_project_skill(payload,'bob')['skillIds'],[rows[0]['id']])
                with self.assertRaises(ValueError): api.add_project_skill(payload,'alice')
                with self.assertRaises(ValueError): api.add_project_skill(dict(payload,skillId='managed:private'),'bob')


if __name__ == "__main__":
    unittest.main()
