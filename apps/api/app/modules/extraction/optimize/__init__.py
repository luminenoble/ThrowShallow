"""优化层（M3 基线）：图片门控 + 上下文压缩，实现 core.protocols 对应 Protocol。"""

from __future__ import annotations

from .compressor import LlmContextCompressor
from .gate import RuleImageGate

__all__ = ["RuleImageGate", "LlmContextCompressor"]
