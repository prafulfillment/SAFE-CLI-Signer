"""Tests for signwell CLI — send signature requests via SignWell API."""

import json
import os
import sys
import unittest
from unittest.mock import MagicMock, patch, mock_open
from io import BytesIO
import base64

import signwell_send as signwell


class TestBuildPayload(unittest.TestCase):
    """Test payload construction for the SignWell API."""

    def test_minimal_payload(self):
        payload = signwell.build_payload(
            recipient_email="alice@example.com",
            recipient_name="Alice",
            file_path="/tmp/contract.pdf",
            file_bytes=b"%PDF-fake",
            document_name="SAFE Note",
        )
        self.assertEqual(payload["name"], "SAFE Note")
        self.assertFalse(payload["draft"])
        self.assertTrue(payload["reminders"])
        self.assertEqual(len(payload["recipients"]), 1)
        self.assertEqual(payload["recipients"][0]["email"], "alice@example.com")
        self.assertEqual(payload["recipients"][0]["name"], "Alice")
        self.assertEqual(len(payload["files"]), 1)
        self.assertEqual(payload["files"][0]["name"], "contract.pdf")
        expected_b64 = base64.b64encode(b"%PDF-fake").decode()
        self.assertEqual(payload["files"][0]["file_base64"], expected_b64)

    def test_custom_subject_and_message(self):
        payload = signwell.build_payload(
            recipient_email="bob@co.com",
            recipient_name="Bob",
            file_path="doc.pdf",
            file_bytes=b"%PDF",
            document_name="Agreement",
            subject="Please sign",
            message="Review and sign attached.",
        )
        self.assertEqual(payload["subject"], "Please sign")
        self.assertEqual(payload["message"], "Review and sign attached.")

    def test_multiple_recipients(self):
        payload = signwell.build_payload(
            recipient_email="a@x.com,b@x.com",
            recipient_name="Alice,Bob",
            file_path="doc.pdf",
            file_bytes=b"%PDF",
            document_name="Doc",
        )
        self.assertEqual(len(payload["recipients"]), 2)
        self.assertEqual(payload["recipients"][0]["email"], "a@x.com")
        self.assertEqual(payload["recipients"][1]["email"], "b@x.com")
        self.assertEqual(payload["recipients"][0]["name"], "Alice")
        self.assertEqual(payload["recipients"][1]["name"], "Bob")
        ids = [r["id"] for r in payload["recipients"]]
        self.assertEqual(len(set(ids)), 2)


class TestSendRequest(unittest.TestCase):
    """Test the API call to SignWell."""

    @patch("signwell_send.urllib.request.urlopen")
    def test_successful_send(self, mock_urlopen):
        mock_resp = MagicMock()
        mock_resp.status = 201
        mock_resp.read.return_value = json.dumps({
            "id": "doc_123",
            "name": "SAFE Note",
            "status": "pending",
        }).encode()
        mock_resp.__enter__ = lambda s: s
        mock_resp.__exit__ = MagicMock(return_value=False)
        mock_urlopen.return_value = mock_resp

        result = signwell.send_signature_request(
            api_key="test_key_123",
            payload={"name": "SAFE Note", "recipients": [], "files": []},
        )
        self.assertEqual(result["id"], "doc_123")
        self.assertEqual(result["status"], "pending")

        call_args = mock_urlopen.call_args
        req = call_args[0][0]
        self.assertEqual(req.get_header("X-api-key"), "test_key_123")
        self.assertEqual(req.get_header("Content-type"), "application/json")

    @patch("signwell_send.urllib.request.urlopen")
    def test_api_error_raises(self, mock_urlopen):
        import urllib.error
        mock_urlopen.side_effect = urllib.error.HTTPError(
            url="https://www.signwell.com/api/v1/documents/",
            code=401,
            msg="Unauthorized",
            hdrs={},
            fp=BytesIO(b'{"error":"Invalid API key"}'),
        )
        with self.assertRaises(SystemExit):
            signwell.send_signature_request(
                api_key="bad_key",
                payload={"name": "Doc", "recipients": [], "files": []},
            )


class TestReadFile(unittest.TestCase):
    """Test reading a PDF file from path or stdin."""

    def test_read_from_path(self):
        fake_pdf = b"%PDF-1.4 fake content"
        with patch("builtins.open", mock_open(read_data=fake_pdf)):
            data = signwell.read_file("contract.pdf")
        self.assertEqual(data, fake_pdf)

    def test_read_from_stdin(self):
        fake_pdf = b"%PDF-1.4 stdin content"
        mock_stdin = MagicMock()
        mock_stdin.buffer.read.return_value = fake_pdf
        with patch("sys.stdin", mock_stdin):
            data = signwell.read_file("-")
        self.assertEqual(data, fake_pdf)


class TestCLIParsing(unittest.TestCase):
    """Test argument parsing."""

    def test_required_args(self):
        args = signwell.parse_args([
            "--email", "alice@example.com",
            "--name", "Alice",
            "--file", "doc.pdf",
        ])
        self.assertEqual(args.email, "alice@example.com")
        self.assertEqual(args.name, "Alice")
        self.assertEqual(args.file, "doc.pdf")

    def test_stdin_file(self):
        args = signwell.parse_args([
            "--email", "alice@example.com",
            "--name", "Alice",
            "--file", "-",
        ])
        self.assertEqual(args.file, "-")

    def test_optional_args(self):
        args = signwell.parse_args([
            "--email", "alice@example.com",
            "--name", "Alice",
            "--file", "doc.pdf",
            "--subject", "Sign this",
            "--message", "Please review",
            "--document-name", "My Agreement",
        ])
        self.assertEqual(args.subject, "Sign this")
        self.assertEqual(args.message, "Please review")
        self.assertEqual(args.document_name, "My Agreement")


class TestJSONOutput(unittest.TestCase):
    """Test that output is valid JSON for piping."""

    @patch("signwell_send.send_signature_request")
    @patch("signwell_send.read_file")
    @patch.dict(os.environ, {"SIGNWELL_API_KEY": "test_key"})
    def test_json_output(self, mock_read, mock_send):
        mock_read.return_value = b"%PDF-fake"
        mock_send.return_value = {
            "id": "doc_abc",
            "status": "pending",
            "name": "SAFE Note",
        }

        result = signwell.run([
            "--email", "alice@example.com",
            "--name", "Alice",
            "--file", "doc.pdf",
        ])

        parsed = json.loads(result)
        self.assertEqual(parsed["id"], "doc_abc")
        self.assertEqual(parsed["status"], "pending")

    def test_missing_api_key_exits(self):
        with patch.dict(os.environ, {}, clear=True):
            os.environ.pop("SIGNWELL_API_KEY", None)
            with self.assertRaises(SystemExit):
                signwell.run([
                    "--email", "a@b.com",
                    "--name", "A",
                    "--file", "f.pdf",
                ])


class TestPipeIntegration(unittest.TestCase):
    """Test the tool works as a unix pipe."""

    @patch("signwell_send.send_signature_request")
    @patch("signwell_send.read_file")
    @patch.dict(os.environ, {"SIGNWELL_API_KEY": "test_key"})
    def test_pipe_pdf_and_get_json(self, mock_read, mock_send):
        """Simulate: safenote ... | signwell --email ... --file -"""
        mock_read.return_value = b"%PDF-piped"
        mock_send.return_value = {"id": "doc_pipe", "status": "pending"}

        result = signwell.run([
            "--email", "signer@example.com",
            "--name", "Signer",
            "--file", "-",
        ])

        mock_read.assert_called_once_with("-")
        output = json.loads(result)
        self.assertEqual(output["id"], "doc_pipe")


class TestParseEnvelope(unittest.TestCase):
    """Test JSON envelope detection from safenote -o - output."""

    def test_valid_envelope(self):
        pdf_data = b"%PDF-1.4 real content"
        envelope = json.dumps({
            "pdf_base64": base64.b64encode(pdf_data).decode(),
            "investor_name": "Jane Doe",
            "investor_email": "jane@example.com",
            "investor_title": "CEO",
            "document_name": "safe_jane_doe_20260329.pdf",
        }).encode()

        pdf_bytes, meta = signwell.parse_envelope(envelope)
        self.assertEqual(pdf_bytes, pdf_data)
        self.assertEqual(meta["investor_email"], "jane@example.com")
        self.assertEqual(meta["investor_name"], "Jane Doe")
        self.assertEqual(meta["investor_title"], "CEO")
        self.assertEqual(meta["document_name"], "safe_jane_doe_20260329.pdf")

    def test_raw_pdf_passthrough(self):
        raw = b"%PDF-1.4 raw bytes"
        pdf_bytes, meta = signwell.parse_envelope(raw)
        self.assertEqual(pdf_bytes, raw)
        self.assertEqual(meta, {})

    def test_invalid_json_passthrough(self):
        raw = b"not json at all"
        pdf_bytes, meta = signwell.parse_envelope(raw)
        self.assertEqual(pdf_bytes, raw)
        self.assertEqual(meta, {})

    def test_json_without_pdf_base64_passthrough(self):
        raw = json.dumps({"some": "data"}).encode()
        pdf_bytes, meta = signwell.parse_envelope(raw)
        self.assertEqual(pdf_bytes, raw)
        self.assertEqual(meta, {})


class TestSafenotePipeIntegration(unittest.TestCase):
    """Test the full safenote -o - | signwell pipe with JSON envelope."""

    @patch("signwell_send.send_signature_request")
    @patch("signwell_send.read_file")
    @patch.dict(os.environ, {"SIGNWELL_API_KEY": "test_key"})
    def test_envelope_fills_email_and_name(self, mock_read, mock_send):
        """signwell reads investor details from the envelope — no --email/--name needed."""
        pdf_data = b"%PDF-1.4 content"
        envelope = json.dumps({
            "pdf_base64": base64.b64encode(pdf_data).decode(),
            "investor_name": "Jane Doe",
            "investor_email": "jane@example.com",
            "document_name": "safe_jane_doe_20260329.pdf",
        }).encode()
        mock_read.return_value = envelope
        mock_send.return_value = {"id": "doc_env", "status": "pending"}

        result = signwell.run([])

        parsed = json.loads(result)
        self.assertEqual(parsed["id"], "doc_env")
        payload = mock_send.call_args[1]["payload"] if "payload" in (mock_send.call_args[1] or {}) else mock_send.call_args[0][1]
        self.assertEqual(payload["recipients"][0]["email"], "jane@example.com")
        self.assertEqual(payload["recipients"][0]["name"], "Jane Doe")
        self.assertEqual(payload["name"], "safe_jane_doe_20260329.pdf")

    @patch("signwell_send.send_signature_request")
    @patch("signwell_send.read_file")
    @patch.dict(os.environ, {"SIGNWELL_API_KEY": "test_key"})
    def test_cli_args_override_envelope(self, mock_read, mock_send):
        """CLI --email/--name take precedence over envelope metadata."""
        pdf_data = b"%PDF-1.4 content"
        envelope = json.dumps({
            "pdf_base64": base64.b64encode(pdf_data).decode(),
            "investor_name": "Jane Doe",
            "investor_email": "jane@example.com",
            "document_name": "safe_jane.pdf",
        }).encode()
        mock_read.return_value = envelope
        mock_send.return_value = {"id": "doc_override", "status": "pending"}

        result = signwell.run([
            "--email", "override@example.com",
            "--name", "Override User",
        ])

        payload = mock_send.call_args[1]["payload"] if "payload" in (mock_send.call_args[1] or {}) else mock_send.call_args[0][1]
        self.assertEqual(payload["recipients"][0]["email"], "override@example.com")
        self.assertEqual(payload["recipients"][0]["name"], "Override User")

    @patch("signwell_send.read_file")
    @patch.dict(os.environ, {"SIGNWELL_API_KEY": "test_key"})
    def test_missing_email_in_envelope_and_cli_exits(self, mock_read):
        """No email anywhere → exit."""
        envelope = json.dumps({
            "pdf_base64": base64.b64encode(b"%PDF").decode(),
            "investor_name": "Jane",
        }).encode()
        mock_read.return_value = envelope
        with self.assertRaises(SystemExit):
            signwell.run([])


if __name__ == "__main__":
    unittest.main()
