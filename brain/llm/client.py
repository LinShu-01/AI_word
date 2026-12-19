"""llm.client —— 真的把请求发出去。

只走 OpenAI 兼容的 `/chat/completions`：市面上绝大多数上游（DeepSeek、DashScope 兼容模式、
moonshot、openrouter、ollama、vLLM…）都吃这一套，玩家只需要填地址和模型名。
以后要接 Anthropic 那种不同形状的，**加一个 client 类 + registry 里一个 `protocol` 字段**，
别在这个类里塞 if provider == ...。

失败一律变成 `Reply(error=...)`，不往上抛：抛穿出去玩家看到的是"没反应"，
而 AGENTS.md 第 6 条要求失败可见。用 stdlib `urllib` 而不是 requests：MOD 要发给别人装，
少一个第三方依赖就少一次"装不上"。
"""
from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from typing import Any, Callable, Dict, List, Optional

from .base import Reply

MAX_OUTPUT_TOKENS = 800
DETAIL_CHARS = 240          # 上游的错误体可能是一大坨 HTML，截断但要点名截了什么
# 流式的节流：一个 token 一帧会把界面打进布局地狱（UGUI 每帧重建一次网格），
# 也会把 WS 变成每秒几十条小帧。攒到这么多字或隔这么久就发一段，手感仍然是"在打字"。
# 反“复读”惩罚：同一段话里重复用过的词/句要扣分。真机上“问第二遍、答一模一样”的现象，
# 光靠提示词禁不掉（模型看见自己上一句就照着往下写），得在参数层面压。
# 0.5 是试出来的中间值：再高会开始回避该说的词，再低压不住照搬。
PRESENCE_PENALTY = 0.5

FLUSH_CHARS = 12
FLUSH_SECONDS = 0.09

# 上游报"不认识这个参数"时的措辞。命中就把厂商私有开关摘掉重试一次：
# 宁可关不掉思考，也不能让一整档模型变成 400 不可用。
_UNKNOWN_PARAM = re.compile(
    r"unknown|unrecognized|unexpected|unsupported|not supported|extra (field|param)|invalid.*(param|argument)",
    re.I)


def _endpoint(base_url: str) -> str:
    u = (base_url or "").strip().rstrip("/")
    return u if u.endswith("/chat/completions") else u + "/chat/completions"


class OpenAICompatClient:
    def __init__(self, log: Callable[..., None] = print, timeout: float = 60.0):
        self._log = log
        self._timeout = timeout

    def chat(self, entry: Dict[str, Any], messages: List[Dict[str, str]],
             api_key: str = "", on_delta: Optional[Callable[[str], None]] = None) -> Reply:
        """`on_delta` 给了就走 `stream: true` 并逐段回调，不给就一次读完（老路径不变）。

        流式只在**这条链需要**时开：占位回复、单测、以及上游不支持时，都还是整段返回。

        思考开关（`thinking`）在这里落地。**关掉它必须显式发 `enable_thinking: false`**：
        只"不发 reasoning_effort"的话，模型会按默认继续想——真机实测一轮 20 秒里
        16.7 秒花在 4451 字思考上，而那段思考被 `_stream` 跳过、玩家一个字都看不到。
        """
        body: Dict[str, Any] = {"model": entry.get("model", ""), "messages": messages,
                                "stream": bool(on_delta), "max_tokens": MAX_OUTPUT_TOKENS}
        # 按档位覆盖：有的上游不认这个字段（会 400），那边把 presence_penalty 设成 0 关掉即可。
        pp = entry.get("presence_penalty", PRESENCE_PENALTY)
        try:
            pp = float(pp)
        except (TypeError, ValueError):
            pp = PRESENCE_PENALTY
        if pp > 0:
            body["presence_penalty"] = pp
        # 思考开关与**思考预算**。
        #   entry["thinking"] = 开/关；
        #   entry["thinking_budget"] = 最多让它想多少 token（千问的 thinking_budget）。
        # 为什么要有预算：不开思考，回复会变得又短又平（真机“没有人味”）；开了不设预算，
        # 实测要 19~29 秒（system 只剩 9 个字也照样想 4400 字——思考量跟提示词长短无关）。
        # 给个 96~160 的预算就能回到 2 秒级，而质量接近 agent_loop 那种“想过再说”的浓度。
        budget = 0
        if entry.get("thinking"):
            try:
                budget = int(entry.get("thinking_budget") or 0)
            except (TypeError, ValueError):
                budget = 0
            if budget > 0:
                body["thinking_budget"] = budget      # 有预算就不发 effort：两者同时发容易打架
            else:
                body["reasoning_effort"] = entry.get("thinking_effort") or "medium"
        else:
            body["enable_thinking"] = False
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = "Bearer " + api_key

        try:
            resp = self._open(entry, body, headers)
        except urllib.error.HTTPError as e:
            detail = self._drain(e)
            drop = [k for k in ("enable_thinking", "presence_penalty", "thinking_budget") if k in body]
            if drop and e.code == 400 and _UNKNOWN_PARAM.search(detail):
                # 这一档不认这些开关：摘掉重试一次。少个调优参数是小事，整档不可用是大事。
                for k in drop:
                    body.pop(k, None)
                self._log(f"[llm] 这一档不认 {'/'.join(drop)}（{detail[:60]}）→ 去掉重试，"
                          "本档的思考/反复读开关不生效")
                try:
                    resp = self._open(entry, body, headers)
                except urllib.error.HTTPError as e2:
                    return self._http_error(e2)
                except (urllib.error.URLError, TimeoutError, OSError) as e2:
                    return self._net_error(e2)
            else:
                # 已经读过错误体了，别再 drain 一次（第二次只剩空串，详情就丢了）
                self._log(f"[llm] 上游 {e.code}：{detail[:80]}")
                return Reply(error=f"上游 HTTP {e.code}：{detail or e.reason}")
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            return self._net_error(e)

        # 首字耗时（TTFT）：玩家真正感觉到"卡不卡"的是这个数，不是全文耗时。
        # 以前只记了 [reply] 全文时刻，于是"慢"只能靠感觉吵——现在有数。
        if on_delta is not None:
            _t0 = time.monotonic()
            _first = [None]
            _inner = on_delta
            def on_delta(piece, _f=_first, _i=_inner):     # noqa: F811
                if _f[0] is None:
                    _f[0] = time.monotonic() - _t0
                    self._log(f"[llm] 首字 {_f[0]:.2f}s")
                _i(piece)
        try:
            with resp:
                if on_delta is None:
                    raw = resp.read()
                else:
                    return self._stream(resp, on_delta)
        except (TimeoutError, OSError) as e:
            self._log(f"[llm] 读响应时断了：{type(e).__name__}: {e}")
            return Reply(error=f"上游没响应（{type(e).__name__}）")

        try:
            data = json.loads(raw.decode("utf-8", "replace"))
        except json.JSONDecodeError:
            return Reply(error="上游回了不是 JSON 的东西（地址填成了网页端点？）")
        return self._extract(data)

    def _open(self, entry: Dict[str, Any], body: Dict[str, Any], headers: Dict[str, str]):
        req = urllib.request.Request(_endpoint(entry.get("base_url", "")),
                                     data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                                     headers=headers, method="POST")
        return urllib.request.urlopen(req, timeout=self._timeout)

    def _http_error(self, e: urllib.error.HTTPError) -> Reply:
        detail = self._drain(e)
        self._log(f"[llm] 上游 {e.code}：{detail[:80]}")
        return Reply(error=f"上游 HTTP {e.code}：{detail or e.reason}")

    def _net_error(self, e: BaseException) -> Reply:
        reason = getattr(e, "reason", e)
        self._log(f"[llm] 连不上上游：{reason}")
        return Reply(error=f"连不上上游（{reason}）")

    def _extract(self, data: Any) -> Reply:
        if not isinstance(data, dict):
            return Reply(error="上游回的形状不认识")
        err = data.get("error")
        if isinstance(err, dict):
            return Reply(error=str(err.get("message") or err)[:DETAIL_CHARS])
        try:
            choice = (data.get("choices") or [])[0]
            msg = choice.get("message") or {}
            text = str(msg.get("content") or "").strip()
        except (IndexError, AttributeError, TypeError):
            return Reply(error="上游没回内容（choices 是空的）")
        if not text:
            return Reply(error="上游回了一句空的")
        return Reply(text=text)

    def _stream(self, resp, on_delta: Callable[[str], None]) -> Reply:
        """读 SSE（`data: {json}` 一行一段，`data: [DONE]` 收尾），攒着往外发。

        坏行**跳过并计数**而不是停：有些上游会在流里插注释行、心跳甚至一句非 JSON 的收尾，
        为这个把已经到嘴的话丢掉是更坏的结果。中途断开也保留已到的字 —— 玩家已经看见了。
        """
        pieces: List[str] = []
        pending: List[str] = []
        last = time.monotonic()
        bad = 0
        upstream_err = ""

        def flush() -> None:
            nonlocal last
            if not pending:
                return
            on_delta("".join(pending))
            del pending[:]
            last = time.monotonic()

        try:
            for raw in resp:
                line = raw.decode("utf-8", "replace").strip()
                if not line or not line.startswith("data:"):
                    continue
                payload = line[5:].strip()
                if payload == "[DONE]":
                    break
                try:
                    data = json.loads(payload)
                except json.JSONDecodeError:
                    bad += 1
                    continue
                if isinstance(data, dict) and isinstance(data.get("error"), dict):
                    upstream_err = str(data["error"].get("message") or "")[:DETAIL_CHARS]
                    continue
                for ch in (data.get("choices") or []) if isinstance(data, dict) else []:
                    piece = str((ch.get("delta") or {}).get("content") or "")
                    if not piece:
                        continue          # 思考模型的 reasoning_content 走这里被跳过
                    pieces.append(piece)
                    pending.append(piece)
                    # 攒够字数就发；上游一个词一个词蹦得慢时，也不能让界面干等够 12 字
                    if sum(len(p) for p in pending) >= FLUSH_CHARS or \
                            time.monotonic() - last >= FLUSH_SECONDS:
                        flush()
        except (TimeoutError, OSError) as e:
            flush()
            why = f"{type(e).__name__}"
            self._log(f"[llm] 流说到一半断了：{why}")
            text = "".join(pieces).strip()
            if text:
                return Reply(text=text, note=f"话没说完（上游断了：{why}）")
            return Reply(error=f"上游说到一半断了（{why}）")
        flush()
        if bad:
            self._log(f"[llm] 流里有 {bad} 行不是 JSON，已跳过")
        text = "".join(pieces).strip()
        if not text:
            return Reply(error=upstream_err or "上游流式回了空（这个地址不支持 stream？可关掉流式）")
        if upstream_err:
            self._log(f"[llm] 流中途报错但已有内容：{upstream_err[:60]}")
        return Reply(text=text)

    @staticmethod
    def _drain(e: urllib.error.HTTPError) -> str:
        try:
            return e.read().decode("utf-8", "replace").strip()[:DETAIL_CHARS]
        except Exception:
            return ""


class StubClient:
    """不发网络的客户端：单测和"先看看链路通不通"用。"""

    def __init__(self, text: str = "（占位）模型没真调用", error: str = "",
                 notes: Optional[List[str]] = None, chunks: Optional[List[str]] = None):
        self.text = text
        self.error = error
        self.notes = notes or []
        # 给了 chunks 就按"流"一段段回调，测试能在不发网络的情况下验节流与上屏顺序
        self.chunks = chunks or ([text] if text else [])
        self.calls: List[List[Dict[str, str]]] = []

    def chat(self, entry: Dict[str, Any], messages: List[Dict[str, str]],
             api_key: str = "", on_delta: Optional[Callable[[str], None]] = None) -> Reply:
        self.calls.append(messages)
        if self.error:
            return Reply(error=self.error)
        if on_delta is not None:
            for piece in self.chunks:
                on_delta(piece)
        return Reply(text=self.text)
