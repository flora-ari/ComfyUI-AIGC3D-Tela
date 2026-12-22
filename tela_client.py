"""Local tela serve video jobs. No ComfyUI dependencies."""

import http.client
import json
import logging
import os
import re
import time
from contextlib import closing


def _message(body, fallback, key):
    error = body.get("error") if isinstance(body, dict) else None
    if isinstance(error, dict):
        error = error.get("message")
    text = str(error or fallback)
    if key:
        text = text.replace(key, "[redacted]")
    return text[:500]


def render_video(payload, destination, *, progress, check_interrupt, timeout_s):
    port = int(os.environ.get("AIGC3D_TELA_PORT", "8765"))
    if not 1 <= port <= 65535:
        raise ValueError("AIGC3D_TELA_PORT 必须是 1–65535 的端口号")
    headers = {"Content-Type": "application/json"}
    key = os.environ.get("TELA_API_KEY")
    if key:
        if not key.isascii() or not key.isprintable():
            raise ValueError("TELA_API_KEY 不能含换行、控制字符或非 ASCII 字符")
        headers["Authorization"] = f"Bearer {key}"
    deadline = time.monotonic() + timeout_s

    def remaining():
        check_interrupt()
        left = deadline - time.monotonic()
        if left <= 0:
            raise TimeoutError(f"Tela 视频任务超过 {timeout_s} 秒")
        return left

    def request(method, path, body=None):
        cleanup = method == "DELETE"
        timeout = 5 if cleanup else min(60, remaining())
        with closing(http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)) as conn:
            conn.request(method, path, body=body, headers=headers)
            with conn.getresponse() as response:
                if not 200 <= response.status < 300:
                    try:
                        error_body = json.loads(response.read(65536))
                    except ValueError:
                        error_body = None
                    detail = _message(error_body, response.reason, key)
                    raise RuntimeError(f"Tela HTTP {response.status}: {detail}")
                if cleanup:
                    return
                if path.endswith("/content"):
                    if response.headers.get_content_type() != "video/mp4":
                        raise RuntimeError("Tela 没有返回 MP4 视频")
                    size = response.length
                    received = 0
                    while True:
                        chunk = response.read(256 * 1024)
                        remaining()
                        if not chunk:
                            break
                        destination.write(chunk)
                        received += len(chunk)
                    if not received or (size is not None and received != size):
                        raise RuntimeError("Tela 视频下载不完整")
                    return
                job = json.load(response)
                if not isinstance(job, dict):
                    raise RuntimeError("Tela 返回了无效的任务信息")
                return job

    try:
        job = request("POST", "/v1/videos", json.dumps(payload, ensure_ascii=False, allow_nan=False).encode())
        job_id = job.get("id")
        if not isinstance(job_id, str) or not re.fullmatch(r"[a-zA-Z0-9_-]+", job_id):
            raise RuntimeError("Tela 未返回有效的视频任务 ID")
        path = f"/v1/videos/{job_id}"
        try:
            while job.get("status") in ("queued", "in_progress"):
                progress(int(job.get("progress") or 0))
                time.sleep(min(1, remaining()))
                job = request("GET", path)
                if job.get("id") != job_id:
                    raise RuntimeError("Tela 返回的任务 ID 不匹配")
            if job.get("status") != "completed":
                raise RuntimeError(f"Tela 视频任务 {job_id} 未完成：{_message(job, job.get('status'), key)}")
            request("GET", path + "/content")
            progress(100)
        finally:
            try:
                request("DELETE", path)
            except (OSError, http.client.HTTPException, RuntimeError) as exc:
                logging.warning("Tela 任务 %s 清理失败：%s", job_id, exc)
    except ConnectionRefusedError as exc:
        raise RuntimeError(f"无法连接本机 Tela，请确认 tela serve 已在 127.0.0.1:{port} 启动") from exc
