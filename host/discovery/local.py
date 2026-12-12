"""Loopback only, no proxy, redirects, tool execution, or fallback."""

import errno
import http.client
import json
import os
import select
import socket
import threading
import time
from functools import lru_cache
from pathlib import Path

from .physics import require, strict_json

MODEL = "Qwen4-35B-A3B-oQ6e-mtp"


CONTEXT = 65536
THINKING = 32768
OUTPUT = 40960
EXTENDED_OUTPUT = 45056
TIMEOUT = 1200
EFFORT = "xhigh"
SAMPLING = dict(temperature=0.35, top_p=0.95, top_k=20, min_p=0.0,
                repetition_penalty=1.0, presence_penalty=0.0, frequency_penalty=0.0)


def profile():
    return dict(model=MODEL, reasoning_effort=EFFORT, thinking_budget=THINKING, max_tokens=OUTPUT,
                truncated_max_tokens=EXTENDED_OUTPUT, context=CONTEXT, **SAMPLING)


class Offline(Exception):
    """No completion was submitted."""


@lru_cache(maxsize=1)
def _settings(path, version):
    config = strict_json(path.read_bytes())
    require(isinstance(config, dict), "oMLX 设置需为对象")
    return config


def settings():
    path = Path.home() / ".omlx/settings.json"
    try:
        info = path.stat()
    except FileNotFoundError:
        return {}
    return _settings(path, (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns))


def headers():
    config = settings()
    mcp = config.get("mcp", {})
    require(isinstance(mcp, dict) and isinstance(config.get("auth", {}), dict), "oMLX 设置异常")
    require(not (mcp.get("expose_tools") and mcp.get("config_path")), "请先关闭 oMLX MCP 工具暴露")
    key = os.environ.get("OMLX_API_KEY") or config.get("auth", {}).get("api_key")
    require(key is None or isinstance(key, str), "oMLX 密钥格式异常")
    return {"Content-Type": "application/json", **({"Authorization": "Bearer " + key} if key else {})}


class ResourceStop(Exception):
    """The controller interrupted this connection before the reply arrived."""


class Channel:
    def __init__(self):
        self.lock = threading.Lock()
        self.sock = None
        self.reason = None

    def stop(self, reason, *, pending=False):
        with self.lock:
            if self.reason or (self.sock is None and not pending):
                return False
            self.reason = reason
            if self.sock is None:
                return True
            try:
                self.sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                # An in-progress connect may not yet accept shutdown.
                pass
            return True

    def connect(self, conn):
        # Fixed IPv4 loopback only. The worker owns close throughout.
        conn.sock = sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        with self.lock:
            if self.reason:
                raise ResourceStop(self.reason)
            self.sock = sock
        sock.setblocking(False)
        deadline = time.monotonic() + conn.timeout
        error = sock.connect_ex((conn.host, conn.port))
        while error in (errno.EINPROGRESS, errno.EWOULDBLOCK, errno.EALREADY):
            with self.lock:
                if self.reason:
                    raise ResourceStop(self.reason)
            if time.monotonic() >= deadline:
                raise TimeoutError("oMLX 连接超时")
            _, writable, failed = select.select([], [sock], [sock], .1)
            if writable or failed:
                error = sock.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR)
        if error:
            raise OSError(error, os.strerror(error))
        sock.settimeout(conn.timeout)
        with self.lock:
            if self.reason:
                raise ResourceStop(self.reason)


def request(path, body=None, channel=None, *, timeout=None):
    conn = http.client.HTTPConnection("127.0.0.1", 8000, timeout=timeout or (TIMEOUT if body else 8))
    try:
        try:
            auth = headers()
            payload = json.dumps(body).encode() if body else None
            if channel:
                channel.connect(conn)
        except (OSError, ValueError, TypeError, RecursionError) as exc:
            if channel and channel.reason:
                raise ResourceStop(channel.reason) from exc
            raise Offline("发送前失败 " + type(exc).__name__) from exc
        # Once request starts a failure may mean the server accepted the body.
        conn.request("POST" if body else "GET", "/v1/" + path, payload, auth)
        with conn.getresponse() as response:
            return read_response(response)
    except (OSError, http.client.HTTPException) as exc:
        if channel:
            with channel.lock:
                if channel.reason:
                    raise ResourceStop(channel.reason) from exc
        raise
    finally:
        if channel:
            with channel.lock:
                channel.sock = None
        conn.close()


def read_response(response):
    if response.status != 200:
        if response.status in (401, 403, 429):
            raise Offline("HTTP " + str(response.status))
        raise ValueError("HTTP " + str(response.status))
    raw = response.read(1_000_001)
    if not raw or len(raw) > 1_000_000 or response.length:
        raise http.client.IncompleteRead(raw)
    return strict_json(raw)


def check():
    try:
        models = {m["id"]: m for m in request("models")["data"]}
        require(MODEL in models, "模型未加载")
        require(models[MODEL].get("max_model_len", 0) >= CONTEXT, "模型上下文不足")
    except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError, RecursionError) as exc:
        raise Offline("模型预检失败 " + type(exc).__name__) from None


def generation_request(messages):
    thinking, output = THINKING, OUTPUT
    require(isinstance(messages, list) and messages and all(
        isinstance(m, dict) and m.get("role") in ("system", "user") and isinstance(m.get("content"), str)
        for m in messages) and messages[-1]["role"] == "user", "消息格式异常")
    if messages[0]["role"] == "system":
        task = strict_json(messages[-1]["content"])
        require(isinstance(task, dict), "任务格式异常")
        budget = task.get("generation", [thinking, output])
        require(budget in ([THINKING, OUTPUT], [THINKING, EXTENDED_OUTPUT])
                and all(type(v) is int for v in budget), "推理预算异常")
        thinking, output = budget
    return {
        "model": MODEL,
        "messages": messages,
        "max_tokens": output,
        "thinking_budget": thinking,
        "reasoning_effort": EFFORT,
        **SAMPLING,
        "tools": [],
        "tool_choice": "none",
        "chat_template_kwargs": {"enable_thinking": True},
    }


def complete(messages, channel=None):
    try:
        body = generation_request(messages)
    except (ValueError, TypeError, RecursionError) as exc:
        raise Offline("生成参数无效") from exc
    thinking, output = body["thinking_budget"], body["max_tokens"]
    doc = request("chat/completions", body, channel=channel)
    require(isinstance(doc, dict) and doc.get("model") == MODEL, "返回模型不符")
    choices = doc.get("choices")
    require(isinstance(choices, list) and choices and isinstance(choices[0], dict), "缺少模型回答")
    choice = choices[0]
    msg = choice.get("message")
    require(isinstance(msg, dict) and not msg.get("tool_calls") and isinstance(msg.get("content"), str), "仅接受文本")
    return {
        "model": MODEL,
        "reasoning_effort": EFFORT,
        "sampling": SAMPLING,
        "thinking_budget": thinking,
        "max_tokens": output,
        "content": msg["content"],
        "usage": doc.get("usage"),
        "finish": choice.get("finish_reason"),
        "request": doc.get("id"),
    }
