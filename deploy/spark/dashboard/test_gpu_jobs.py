import base64
import hashlib
import io
import os
import pwd
from pathlib import Path
import socket
import tempfile
import unittest
from unittest.mock import Mock, patch

import api_v2 as api


class GpuJobs(unittest.TestCase):
    def test_access_is_scoped_to_private_socket_owner(self):
        owner = pwd.getpwuid(os.geteuid()).pw_name
        with tempfile.TemporaryDirectory() as folder, socket.socket(socket.AF_UNIX) as sock:
            path = Path(folder) / "control"
            with patch.object(api, "GPU_PANEL", path):
                self.assertFalse(api.gpu_access(owner))
                sock.bind(str(path))
                path.chmod(0o600)
                self.assertTrue(api.gpu_access(owner))
                self.assertFalse(api.gpu_access("unrelated-user"))
                path.chmod(0o666)
                self.assertFalse(api.gpu_access(owner))
                with self.assertRaises(ValueError):
                    api.gpu_control(owner, "jobs")

    def test_restrict_control(self):
        with patch.object(api, "gpu_access", return_value=True):
            for op, ident in (("new","0"*32), ("status","../x"), ("get",None), ("run","0"*32)):
                with self.assertRaises(ValueError):
                    api.gpu_control("user",op,ident)

    def test_scoped_guidance(self):
        auth = dict(networkMode="lan",executionMode="login")
        with patch.object(api, "gpu_access", return_value=True):
            self.assertIn("specialist-compute",api.gpu_guidance("user",auth,"GPU-assisted CFD"))
            self.assertIn("specialist-compute",api.gpu_guidance("user",auth,"CUDA code"))
            self.assertEqual("",api.gpu_guidance("user",auth,"Write a caption"))
            for policy in (dict(networkMode="restricted"),auth|dict(executionMode="deny")):
                self.assertNotIn("submit",api.gpu_guidance("user",policy,"GPU rendering"))
        with patch.object(api, "gpu_access", return_value=False):
            self.assertNotIn("submit",api.gpu_guidance("user",auth,"GPU work"))

    def test_download_validates_before_sending(self):
        for expected in (b"result",b"corruption"):
            handler = Mock(wfile=io.BytesIO())
            job=dict(state="completed",outputs={"test.mp4":{"bytes":6,"sha256":hashlib.sha256(expected).hexdigest()}})
            with patch.object(api,"gpu_control",side_effect=[job,{"data":base64.b64encode(b"result").decode()}]):
                if expected==b"result":
                    api.Handler.gpu_download(handler,"user","a"*32,"test.mp4")
                    self.assertEqual(handler.wfile.getvalue(),expected)
                else:
                    with self.assertRaises(ValueError):
                        api.Handler.gpu_download(handler,"user","a"*32,"test.mp4")
                    handler.send_response.assert_not_called()
