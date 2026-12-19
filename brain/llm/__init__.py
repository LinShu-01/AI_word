"""brain.llm —— 大模型接入。

四个文件，各管一段，谁都不越界：

- `registry.py` 用户可编辑的档位清单（默认档 + 自定义），密钥单放一个文件。
- `context.py`  把"人设 + 历史 + 这一句"组成上游要的 messages，并按上下文窗口裁剪。
- `client.py`   真的发请求（OpenAI 兼容），失败**必须**变成一条可读回执，不抛穿到调用方。
- `service.py`  把上面三样串成 `reply(persona, history, text) -> Reply`，塞给 agent 当引擎。

`base.py` 只放两边都要用的 Reply 形状（agent 与 service 之间的契约）。
"""
from .base import Reply
from .client import OpenAICompatClient, StubClient
from .context import build_messages, estimate_tokens
from .registry import (CONTEXT_MAX, CONTEXT_MIN, DEFAULT_CONTEXT, EFFORTS,
                       ModelRegistry, SEED_MODELS)
from .service import LLMService

__all__ = ["Reply", "ModelRegistry", "SEED_MODELS", "EFFORTS", "DEFAULT_CONTEXT",
           "CONTEXT_MIN", "CONTEXT_MAX", "OpenAICompatClient", "StubClient",
           "build_messages", "estimate_tokens", "LLMService"]
