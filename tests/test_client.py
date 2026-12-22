import json
import os
import unittest
from http.client import HTTPResponse
from io import BytesIO
from unittest.mock import Mock, call, patch

from tela_client import render_video


JOB_ID = "vid_00000001_123456ab"
VIDEOS = "/v1/videos"
JOB = f"{VIDEOS}/{JOB_ID}"
CONTENT = f"{JOB}/content"
PAYLOAD = {"prompt": "海边日出", "size": "960x544", "seconds": 5}


def response(body=b"", *, status="200 OK", content_type="application/json", length=None, location=None, omit_length=False):
    if not isinstance(body, bytes):
        body = json.dumps(body).encode()
    headers = f"HTTP/1.1 {status}\r\nContent-Type: {content_type}\r\n"
    if not omit_length:
        headers += f"Content-Length: {len(body) if length is None else length}\r\n"
    if location:
        headers += f"Location: {location}\r\n"
    sock = Mock()
    sock.makefile.return_value = BytesIO(headers.encode() + b"\r\n" + body)
    result = HTTPResponse(sock)
    result.begin()
    return result


def job(status, **fields):
    return response({"id": JOB_ID, "status": status, **fields})


class TelaClientTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("AIGC3D_TELA_PORT", None)
        os.environ.pop("TELA_API_KEY", None)
        http = patch("tela_client.http.client.HTTPConnection")
        self.connect = http.start()
        self.addCleanup(http.stop)
        self.conn = self.connect.return_value
        clock = patch("tela_client.time")
        self.clock = clock.start()
        self.addCleanup(clock.stop)
        self.clock.monotonic.return_value = 0
        self.destination = BytesIO()
        self.progress = Mock()
        self.interrupt = Mock()

    def render(self, *responses, timeout_s=120):
        self.conn.getresponse.side_effect = responses
        render_video(PAYLOAD, self.destination, progress=self.progress,
                     check_interrupt=self.interrupt, timeout_s=timeout_s)

    def assert_requests(self, *expected):
        self.assertEqual([c.args[:2] for c in self.conn.request.call_args_list], list(expected))

    def test_submit_poll_and_download(self):
        data = b"\x00\x00\x00\x18ftypisom" + bytes(300000)
        self.render(job("queued"), job("in_progress", progress=42), job("completed"),
                    response(data, content_type="video/mp4"), response(status="204 No Content"))
        self.assert_requests(("POST", VIDEOS), ("GET", JOB), ("GET", JOB), ("GET", CONTENT), ("DELETE", JOB))
        self.assertEqual([c.args for c in self.connect.call_args_list], [("127.0.0.1", 8765)] * 5)
        submit = self.conn.request.call_args_list[0].kwargs
        self.assertEqual(json.loads(submit["body"]), PAYLOAD)
        self.assertEqual(submit["headers"]["Content-Type"], "application/json")
        self.assertNotIn("Authorization", submit["headers"])
        self.assertEqual(self.destination.getvalue(), data)
        self.assertEqual(self.progress.call_args_list, [call(0), call(42), call(100)])

    def test_custom_port_and_auth_apply_to_all_requests(self):
        os.environ.update(AIGC3D_TELA_PORT="9123", TELA_API_KEY="test-key")
        self.render(job("completed"), response(b"video", content_type="video/mp4"), response())
        self.assert_requests(("POST", VIDEOS), ("GET", CONTENT), ("DELETE", JOB))
        for c in self.connect.call_args_list:
            self.assertEqual(c.args, ("127.0.0.1", 9123))
        for c in self.conn.request.call_args_list:
            self.assertEqual(c.kwargs["headers"]["Authorization"], "Bearer test-key")

    def test_auth_is_not_echoed_in_failure_or_cleanup_log(self):
        os.environ["TELA_API_KEY"] = "synthetic-key"
        error = {"message": "invalid token: synthetic-key"}
        with self.assertLogs(level="WARNING") as logs, self.assertRaises(RuntimeError) as raised:
            self.render(job("failed", error=error), response({"error": error}, status="401 Unauthorized"))
        self.assertNotIn("synthetic-key", str(raised.exception))
        self.assertNotIn("synthetic-key", "".join(logs.output))

    def test_invalid_port_never_connects(self):
        for port in ("0", "65536", "example.invalid:8765"):
            with self.subTest(port=port), self.assertRaises(ValueError):
                os.environ["AIGC3D_TELA_PORT"] = port
                self.render()
        self.connect.assert_not_called()

    def test_connection_refused_names_local_endpoint(self):
        self.conn.request.side_effect = ConnectionRefusedError()
        with self.assertRaisesRegex(RuntimeError, r"127\.0\.0\.1:8765"):
            self.render()
        self.conn.close.assert_called_once()

    def test_failed_job_preserves_message_if_cleanup_fails(self):
        with self.assertLogs(level="WARNING"), self.assertRaisesRegex(RuntimeError, "out of memory"):
            self.render(job("queued"), job("failed", error={"message": "out of memory"}),
                        response(status="500 Internal Server Error"))
        self.assert_requests(("POST", VIDEOS), ("GET", JOB), ("DELETE", JOB))
        self.assertEqual(self.progress.call_args_list, [call(0)])

    def test_interrupt_during_polling_still_deletes_job(self):
        self.progress.side_effect = lambda value: setattr(self.interrupt, "side_effect", InterruptedError("stop"))
        with self.assertRaisesRegex(InterruptedError, "stop"):
            self.render(job("in_progress", progress=25), response())
        self.assert_requests(("POST", VIDEOS), ("DELETE", JOB))

    def test_timeout_during_polling_allows_cleanup(self):
        def advance(seconds):
            self.clock.monotonic.return_value += seconds

        self.clock.sleep.side_effect = advance
        with self.assertRaises(TimeoutError):
            self.render(job("queued"), response(), timeout_s=1)
        self.assert_requests(("POST", VIDEOS), ("DELETE", JOB))
        self.assertGreater(self.connect.call_args.kwargs["timeout"], 0)

    def test_invalid_submission_id_is_never_used_in_url(self):
        for job_id in (None, 123, "", "../other", JOB_ID + "?foo", JOB_ID + "\n"):
            with self.subTest(job_id=job_id):
                self.conn.reset_mock()
                with self.assertRaisesRegex(RuntimeError, "ID"):
                    self.render(job("queued", id=job_id))
                self.assert_requests(("POST", VIDEOS))

    def test_mismatched_poll_id_only_deletes_original_job(self):
        with self.assertRaisesRegex(RuntimeError, "ID"):
            self.render(job("queued"), job("completed", id="vid_00000002_876543ab"), response())
        self.assert_requests(("POST", VIDEOS), ("GET", JOB), ("DELETE", JOB))

    def test_submit_redirect_is_not_followed(self):
        with self.assertRaisesRegex(RuntimeError, "307"):
            self.render(response(status="307 Temporary Redirect", location="https://example.invalid/videos"))
        self.assert_requests(("POST", VIDEOS))
        self.connect.assert_called_once()

    def test_content_redirect_is_not_followed(self):
        with self.assertRaisesRegex(RuntimeError, "302"):
            self.render(job("completed"), response(status="302 Found", location="/other"), response())
        self.assert_requests(("POST", VIDEOS), ("GET", CONTENT), ("DELETE", JOB))
        self.assertEqual(self.destination.getvalue(), b"")

    def test_invalid_content_never_reports_completion(self):
        for kind, body, length in (("text/html", b"not video", 9), ("video/mp4", b"", 0), ("video/mp4", b"abc", 5)):
            with self.subTest(kind=kind, length=length):
                self.conn.reset_mock()
                with self.assertRaises(RuntimeError):
                    self.render(job("completed"), response(body, content_type=kind, length=length), response())
                self.assert_requests(("POST", VIDEOS), ("GET", CONTENT), ("DELETE", JOB))
                self.progress.assert_not_called()

    def test_interrupt_before_submission_never_connects(self):
        self.interrupt.side_effect = InterruptedError("stop")
        with self.assertRaisesRegex(InterruptedError, "stop"):
            self.render()
        self.connect.assert_not_called()

    def test_interrupt_during_download_still_deletes_job(self):
        content = response(b"video", content_type="video/mp4")
        read = content.read

        def interrupt_after_read(amount):
            data = read(amount)
            self.interrupt.side_effect = InterruptedError("stop")
            return data

        with patch.object(content, "read", side_effect=interrupt_after_read):
            with self.assertRaisesRegex(InterruptedError, "stop"):
                self.render(job("completed"), content, response())
        self.assert_requests(("POST", VIDEOS), ("GET", CONTENT), ("DELETE", JOB))
        self.assertEqual(self.destination.getvalue(), b"")
        self.progress.assert_not_called()
        self.assertTrue(content.isclosed())

    def test_timeout_during_download_still_deletes_job(self):
        content = response(b"video", content_type="video/mp4")
        read = content.read

        def expire_after_read(amount):
            data = read(amount)
            self.clock.monotonic.return_value = 121
            return data

        with patch.object(content, "read", side_effect=expire_after_read):
            with self.assertRaises(TimeoutError):
                self.render(job("completed"), content, response())
        self.assert_requests(("POST", VIDEOS), ("GET", CONTENT), ("DELETE", JOB))
        self.assertEqual(self.destination.getvalue(), b"")
        self.progress.assert_not_called()

    def test_poll_socket_timeout_preserves_error_and_cleans_up(self):
        with self.assertRaisesRegex(TimeoutError, "socket timed out"):
            self.render(job("queued"), TimeoutError("socket timed out"), response())
        self.assert_requests(("POST", VIDEOS), ("GET", JOB), ("DELETE", JOB))
        self.assertEqual(self.conn.close.call_count, 3)

    def test_successful_download_survives_cleanup_connection_error(self):
        with self.assertLogs(level="WARNING"):
            self.render(job("completed"), response(b"video", content_type="video/mp4"), ConnectionResetError())
        self.assert_requests(("POST", VIDEOS), ("GET", CONTENT), ("DELETE", JOB))
        self.assertEqual(self.destination.getvalue(), b"video")
        self.progress.assert_called_once_with(100)

    def test_malformed_poll_response_still_deletes_job(self):
        for body in (b"not JSON", b"[]"):
            with self.subTest(body=body):
                self.conn.reset_mock()
                with self.assertRaises((ValueError, RuntimeError)):
                    self.render(job("queued"), response(body), response())
                self.assert_requests(("POST", VIDEOS), ("GET", JOB), ("DELETE", JOB))

    def test_http_submission_error_exposes_service_message(self):
        with self.assertRaisesRegex(RuntimeError, "Tela HTTP 400: invalid prompt"):
            self.render(response({"error": {"message": "invalid prompt"}}, status="400 Bad Request"))
        self.assert_requests(("POST", VIDEOS))

    def test_timeout_waiting_for_content_eof_never_reports_completion(self):
        content = response(bytes(256 * 1024), content_type="video/mp4", omit_length=True)
        read = content.read

        def expire_at_eof(amount):
            data = read(amount)
            self.clock.monotonic.return_value = 59 if data else 61
            return data

        with patch.object(content, "read", side_effect=expire_at_eof):
            with self.assertRaises(TimeoutError):
                self.render(job("completed"), content, response(), timeout_s=60)
        self.assert_requests(("POST", VIDEOS), ("GET", CONTENT), ("DELETE", JOB))
        self.progress.assert_not_called()
