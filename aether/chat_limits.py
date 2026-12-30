"""Context and answer limits for downloaded chat models, with their memory cost.

Only the GGUF header is read here. Unknown or malformed metadata keeps the defaults.
"""

from __future__ import annotations

import functools
import struct
from pathlib import Path
from typing import NamedTuple

_GIB = 1 << 30
CONTEXT, ANSWER = 2048, 512
CONTEXTS = (2048, 4096, 8192, 16384, 32768)
ANSWERS = (512, 1024, 2048, 4096)
# The longest prompt any chat request accepts.
PROMPT = 32768

_HEADER_LIMIT = 1 << 20
_NUMBERS = {
    0: "B",
    1: "b",
    2: "H",
    3: "h",
    4: "I",
    5: "i",
    6: "f",
    7: "?",
    10: "Q",
    11: "q",
    12: "d",
}
_STRING, _ARRAY = 8, 9


class Header(NamedTuple):
    """The longest context the model was trained for and its cache bytes per token."""

    trained: int = 0
    token_bytes: int = 0


class _Reader:
    def __init__(self, source):
        self.source = source
        self.left = _HEADER_LIMIT

    def take(self, count):
        self.left -= count
        if self.left < 0:
            raise ValueError("Model header is too large.")
        data = self.source.read(count)
        if len(data) != count:
            raise ValueError("Incomplete model header.")
        return data

    def number(self, kind):
        code = "<" + _NUMBERS[kind]
        return struct.unpack(code, self.take(struct.calcsize(code)))[0]

    def text(self):
        return self.take(self.number(10)).decode("utf-8", "replace")

    def value(self):
        kind = self.number(4)
        if kind == _STRING:
            return self.text()
        if kind != _ARRAY:
            return self.number(kind)
        kind, count = self.number(4), self.number(10)
        if count > _HEADER_LIMIT:
            raise ValueError("Model header is too large.")
        return [self.text() if kind == _STRING else self.number(kind) for _ in range(count)]


def _positive(value):
    if type(value) is not int or not 0 < value < 1 << 24:
        raise ValueError("Unsupported model header.")
    return value


def _parse(source) -> Header:
    reader = _Reader(source)
    if reader.take(4) != b"GGUF" or reader.number(4) not in (2, 3):
        raise ValueError("Unsupported model header.")
    reader.number(10)
    fields = {}
    for _ in range(min(reader.number(10), 4096)):
        name = reader.text()
        # Architecture fields come first. The vocabulary can be several megabytes.
        if name.startswith("tokenizer."):
            break
        fields[name] = reader.value()
    prefix = str(fields["general.architecture"]) + "."

    def get(name, default=None):
        return fields.get(prefix + name, default)

    layers = _positive(get("block_count"))
    heads = get("attention.head_count")
    shared = get("attention.head_count_kv", heads)
    # A few architectures list the attention heads of each layer.
    shared = shared if isinstance(shared, list) else [shared] * min(layers, 4096)
    if len(shared) != layers or any(type(n) is not int or not 0 <= n < 1 << 16 for n in shared):
        raise ValueError("Unsupported model header.")
    widths = get("attention.key_length"), get("attention.value_length")
    if None in widths:
        used = [n for n in (heads if isinstance(heads, list) else [heads]) if n]
        width = _positive(get("embedding_length")) // _positive(min(used))
        widths = [width if n is None else n for n in widths]
    # llama.cpp keeps a 16-bit key and value for each token in every layer.
    return Header(
        _positive(get("context_length")),
        _positive(sum(shared) * sum(_positive(n) for n in widths) * 2),
    )


@functools.lru_cache(maxsize=512)
def _cached(path, size, modified) -> Header:
    try:
        with open(path, "rb") as source:
            return _parse(source)
    except (OSError, ValueError, KeyError, TypeError, struct.error):
        return Header()


def header(path: Path | None) -> Header:
    if path is None:
        return Header()
    try:
        info = path.stat()
    except OSError:
        return Header()
    return _cached(str(path), info.st_size, info.st_mtime_ns)


def memory(size: int, context: int = CONTEXT, token_bytes: int = 0) -> int:
    """Conservative CPU weight and runtime allowance at this context length."""
    # The base allowance covers the default context. Add the extra cache and a 25% margin.
    return size + max(_GIB, size // 4) + (context - CONTEXT) * token_bytes * 5 // 4


def answers(context: int) -> list[int]:
    """Keep at least three quarters of the context for the prompt and history."""
    return [n for n in ANSWERS if n <= context // 4]


def characters(context: int, answer: int) -> int:
    """Approximate text that fits beside the answer, at about four characters per token."""
    return (context - answer) * 6000 // (CONTEXT - ANSWER)


def valid(context, answer, info: Header) -> bool:
    return (
        type(context) is int
        and type(answer) is int
        and context in CONTEXTS
        and (context == CONTEXT or context <= info.trained)
        and answer in answers(context)
    )


def describe(size: int, info: Header = Header(), saved=None) -> dict:
    """Resolve a saved choice and list the alternatives for one model."""
    context, answer = CONTEXT, ANSWER
    if isinstance(saved, dict) and valid(saved.get("context"), saved.get("answer"), info):
        context, answer = saved["context"], saved["answer"]
    room = characters(context, answer)
    return {
        "context": context,
        "answer": answer,
        "characters": room,
        "prompt": min(PROMPT, room),
        "bytes": memory(size, context, info.token_bytes),
        "choices": [
            {"context": n, "answers": answers(n), "bytes": memory(size, n, info.token_bytes)}
            for n in CONTEXTS
            if valid(n, ANSWER, info)
        ],
    }


DEFAULT = describe(0)
