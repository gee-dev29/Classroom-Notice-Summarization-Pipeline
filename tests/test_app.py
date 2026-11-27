import io
import os
import unittest
from unittest.mock import patch

import app


NOTICE = (
    "Hello parents and guardians. Our class visits the museum on May 14, 2026. "
    "Please return the signed permission slip by May 8, 2026. "
    "Bring a packed lunch. The trip supports our science unit."
)


class NoticeTests(unittest.TestCase):
    def setUp(self):
        app.app.config["TESTING"] = True
        self.client = app.app.test_client()

    def test_dates_and_instructions(self):
        summary, evidence = app.extractive_summary(NOTICE)

        self.assertIn("May 14, 2026", summary)
        self.assertIn("May 8, 2026", summary)
        self.assertIn("return the signed permission slip", summary)
        self.assertIn("Bring a packed lunch.", summary)
        self.assertTrue(evidence)

    def test_checklist_missing_fields(self):
        checks = app.accuracy_checklist("Please return the form.")

        self.assertFalse(checks["Audience"])
        self.assertFalse(checks["Date or deadline"])
        self.assertTrue(checks["Action or instruction"])
        self.assertTrue(checks["Clear next step"])

    def test_paste_notice(self):
        response = self.client.post("/", data={"notice": NOTICE, "mode": "extractive"})

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"May 14, 2026", response.data)
        self.assertIn(b"Accuracy checklist", response.data)

    def test_text_upload(self):
        response = self.client.post(
            "/",
            data={
                "notice_file": (io.BytesIO(NOTICE.encode("utf-8")), "notice.txt"),
                "mode": "extractive",
            },
            content_type="multipart/form-data",
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"May 8, 2026", response.data)

    def test_bad_upload(self):
        response = self.client.post(
            "/",
            data={"notice_file": (io.BytesIO(b"notice"), "notice.pdf")},
            content_type="multipart/form-data",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn(b"Upload a .txt or .md file", response.data)

    def test_api_keeps_evidence(self):
        response_body = b'{"choices":[{"message":{"content":"Join our museum trip."}}]}'
        with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}), patch(
            "app.urllib.request.urlopen"
        ) as urlopen:
            urlopen.return_value.__enter__.return_value.read.return_value = response_body
            summary, _, _, _ = app.summarize(NOTICE, "api")

        self.assertIn("May 14, 2026", summary)
        self.assertIn("Please return the signed permission slip by May 8, 2026.", summary)

    def test_api_fallback(self):
        with patch.dict(os.environ, {}, clear=True), self.assertLogs("root", level="ERROR"):
            summary, method, warning, _ = app.summarize(NOTICE, "api")

        self.assertIn("May 14, 2026", summary)
        self.assertEqual(method, "Extractive fallback")
        self.assertIsNotNone(warning)

    def test_bad_api_response(self):
        with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}), patch(
            "app.urllib.request.urlopen"
        ) as urlopen, self.assertLogs("root", level="ERROR"):
            urlopen.return_value.__enter__.return_value.read.return_value = b'{"choices":[]}'
            summary, method, warning, _ = app.summarize(NOTICE, "api")

        self.assertIn("May 14, 2026", summary)
        self.assertEqual(method, "Extractive fallback")
        self.assertIsNotNone(warning)


if __name__ == "__main__":
    unittest.main()
