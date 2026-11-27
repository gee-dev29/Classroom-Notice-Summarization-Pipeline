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

    def test_extractive_summary_keeps_dates_and_instructions(self):
        summary, evidence = app.extractive_summary(NOTICE)

        self.assertIn("May 14, 2026", summary)
        self.assertIn("May 8, 2026", summary)
        self.assertIn("return the signed permission slip", summary)
        self.assertIn("Bring a packed lunch.", summary)
        self.assertTrue(evidence)

    def test_checklist_flags_missing_audience_and_date(self):
        checks = app.accuracy_checklist("Please return the form.")

        self.assertFalse(checks["Audience"])
        self.assertFalse(checks["Date or deadline"])
        self.assertTrue(checks["Action or instruction"])
        self.assertTrue(checks["Clear next step"])

    def test_page_summarizes_pasted_notice(self):
        response = self.client.post("/", data={"notice": NOTICE, "mode": "extractive"})

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"May 14, 2026", response.data)
        self.assertIn(b"Accuracy checklist", response.data)

    def test_page_accepts_text_upload(self):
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

    def test_rejects_unsupported_upload(self):
        response = self.client.post(
            "/",
            data={"notice_file": (io.BytesIO(b"notice"), "notice.pdf")},
            content_type="multipart/form-data",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn(b"Upload a .txt or .md file", response.data)

    def test_api_summary_preserves_details_not_returned_by_api(self):
        response_body = b'{"choices":[{"message":{"content":"Join our museum trip."}}]}'
        with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}), patch(
            "app.urllib.request.urlopen"
        ) as urlopen:
            urlopen.return_value.__enter__.return_value.read.return_value = response_body
            summary, _, _, _ = app.summarize(NOTICE, "api")

        self.assertIn("May 14, 2026", summary)
        self.assertIn("Please return the signed permission slip by May 8, 2026.", summary)

    def test_api_failure_uses_and_logs_extractive_fallback(self):
        with patch.dict(os.environ, {}, clear=True), self.assertLogs("root", level="ERROR"):
            summary, method, warning, _ = app.summarize(NOTICE, "api")

        self.assertIn("May 14, 2026", summary)
        self.assertEqual(method, "Extractive fallback")
        self.assertIsNotNone(warning)

    def test_invalid_api_response_uses_fallback(self):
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
