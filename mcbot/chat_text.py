"""聊天文本整理：把多行/多条回复合并成尽量少的一条消息。

Minecraft 的聊天与 ``/tell`` 单条命令都有 256 字符上限。旧逻辑经常把
帮助、密钥列表等拆成多条私聊，游戏里看起来像刷屏；这里统一做三件事：

1. 把换行、连续空白整理成单个分隔符；
2. 多条逻辑短句优先合并为一条（默认用 ``；`` 分隔）；
3. 确实超长时，才按标点切成尽量少的几条，并加 ``(1/2)`` 序号。

调用方（GUI/Web）只需要把 ``private_commands()`` 的结果逐条交给
``send_command``，普通短回复永远只产生一条命令。
"""
from __future__ import annotations

import re
from typing import Iterable, List, Sequence

MAX_COMMAND = 256
SOFT_COMMAND = 240          # 留出余量，避免不同服务端的计数差异
DEFAULT_SEPARATOR = "；"
CONTINUED = "…"

_SENTENCE = re.compile(r"(?<=[。！？!?；;])")
_SPACE = re.compile(r"\s+")
_LEADING = re.compile(r"^[\s，,、；;。.!！?？|｜]+")
_TRAILING = re.compile(r"[\s，,、；;|｜]+$")


def normalize(text: str) -> str:
    """去换行、压缩空白，并把行首行尾多余标点清掉。"""
    value = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
    parts = [_SPACE.sub(" ", line).strip() for line in value.split("\n")]
    parts = [p for p in parts if p]
    joined = DEFAULT_SEPARATOR.join(parts)
    return _TRAILING.sub("", _LEADING.sub("", joined)).strip()


def merge(lines: Iterable[str], separator: str = DEFAULT_SEPARATOR) -> str:
    """把多条短句合并成一条；空行会被跳过。"""
    items: List[str] = []
    for line in lines:
        value = normalize(line)
        if value:
            items.append(value)
    return separator.join(items)


def _hard_split(text: str, limit: int) -> List[str]:
    return [text[i:i + limit] for i in range(0, len(text), limit)]


def _split_sentences(text: str) -> List[str]:
    pieces: List[str] = []
    for chunk in text.split("\n"):
        chunk = chunk.strip()
        if not chunk:
            continue
        pieces.extend(p for p in _SENTENCE.split(chunk) if p.strip())
    return pieces


def pack(text: str, limit: int = MAX_COMMAND) -> List[str]:
    """把文本切成不超过 ``limit`` 的若干段。

    优先在句号/分号/问号后断开；单句本身超长才硬切。空文本返回空列表。
    """
    limit = max(1, int(limit))
    value = normalize(text)
    if not value:
        return []
    if len(value) <= limit:
        return [value]

    chunks: List[str] = []
    current = ""
    for piece in _split_sentences(value):
        if len(piece) > limit:
            if current:
                chunks.append(current)
                current = ""
            chunks.extend(_hard_split(piece, limit))
            continue
        if not current:
            current = piece
        elif len(current) + len(piece) <= limit:
            current += piece
        else:
            chunks.append(current)
            current = piece
    if current:
        chunks.append(current)
    return [c.strip() for c in chunks if c.strip()]


def _decorate(chunks: Sequence[str]) -> List[str]:
    """多段时加序号；只有一段时不加任何前缀。"""
    if len(chunks) <= 1:
        return list(chunks)
    total = len(chunks)
    decorated = []
    for index, chunk in enumerate(chunks, 1):
        tag = f"({index}/{total}) "
        decorated.append(tag + chunk)
    return decorated


def private_commands(sender: str, text: str,
                     command: str = "tell",
                     limit: int = SOFT_COMMAND) -> List[str]:
    """生成发往某个玩家的私聊命令。

    长度按 ``/<command> <sender> <body>`` 计算，保证整条命令不超限。
    """
    sender = str(sender or "").strip()
    body = normalize(text)
    if not sender or not body:
        return []
    head = f"{command} {sender} "
    room = max(20, int(limit) - len(head) - 1)
    # 先按总长度装包；需要多段时再为 "(1/2) " 序号留出空间并复核。
    while True:
        chunks = _decorate(pack(body, room))
        if all(len(head) + len(chunk) <= int(limit) for chunk in chunks):
            break
        if room <= 20:
            break
        room -= 4
    return [f"{head}{chunk}" for chunk in chunks]


def chat_chunks(text: str, limit: int = MAX_COMMAND) -> List[str]:
    """公屏聊天用：合并后按长度切分（通常只有一段）。"""
    return _decorate(pack(text, max(1, int(limit) - 1)))
