import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
from io import BytesIO

import upload_promptfoo


class UploadTests(unittest.TestCase):
    def test_converts_export_to_server_payload(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "summary.json").write_text("{}")
            export = {"evalId": "source", "config": {"description": "test"},
                      "vars": ["question"], "results": {"timestamp": "2026-11-30T00:00:00Z",
                      "prompts": [], "results": [{"success": True}]}}
            (root / "live.json").write_text(json.dumps(export))
            response = BytesIO(b'{"id":"remote"}')
            opener = Mock()
            opener.open.return_value.__enter__ = Mock(return_value=response)
            opener.open.return_value.__exit__ = Mock(return_value=None)
            env = {"PROMPTFOO_REPORT_URL": "https://example.com",
                   "PROMPTFOO_REPORT_USER": "evals", "PROMPTFOO_REPORT_PASSWORD": "test"}
            with patch.dict("os.environ", env, clear=True), patch.object(upload_promptfoo, "build_opener", return_value=opener):
                links = upload_promptfoo.upload(root)
            request = opener.open.call_args.args[0]
            self.assertEqual(json.loads(request.data)["results"], [{"success": True}])
            self.assertEqual(links[0]["url"], "https://example.com/eval/remote")

    def test_requires_https_origin(self):
        with patch.dict("os.environ", {"PROMPTFOO_REPORT_URL": "http://example.com"}, clear=True):
            with self.assertRaises(ValueError):
                upload_promptfoo.upload(Path("."))


if __name__ == "__main__":
    unittest.main()
