"""传送点归属表：记录每个账号在服务器上保存了哪些家。

主账号的服务器家数量有上限（默认 20 个），超出后由子账号分担保存。
本表把「家名称 → 所属账号」持久化到运行目录的 teleport_table.json，
供私聊 goto/sethome/delhome 路由与 listhome 学习使用。

文件格式：
{
  "version": 1,
  "homes": {"主账号": ["home", "base"], "子账号": ["mine"]},
  "full": ["已确认满额的账号"]
}

名称与账号的比较一律忽略大小写和首尾空白；写文件采用临时文件 + 原子替换。
读写失败不抛异常，只在内存中维护，避免拖垮机器人主流程。
"""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Dict, Iterable, List, Optional

TABLE_FILENAME = "teleport_table.json"


def _key(name: str) -> str:
    return str(name or "").strip().casefold()


def _clean_names(names: Iterable[str]) -> List[str]:
    result: List[str] = []
    seen = set()
    for raw in names:
        name = str(raw or "").strip()
        key = _key(name)
        if not name or key in seen:
            continue
        seen.add(key)
        result.append(name)
    return result


class HomeTable:
    """线程安全的传送点归属表，可选持久化到 JSON 文件。"""

    def __init__(self, path: Optional[Path] = None) -> None:
        self.path = Path(path) if path is not None else None
        self._lock = threading.RLock()
        self._homes: Dict[str, List[str]] = {}
        self._full: List[str] = []
        self.load()

    # ---- 持久化 ----

    def load(self) -> None:
        if self.path is None:
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if not isinstance(data, dict):
            return
        homes = data.get("homes")
        loaded_homes: Dict[str, List[str]] = {}
        if isinstance(homes, dict):
            for account, names in homes.items():
                acc = str(account or "").strip()
                if not acc:
                    continue
                if isinstance(names, (list, tuple)):
                    loaded_homes[acc] = _clean_names(names)
                else:
                    loaded_homes[acc] = []
        full = data.get("full")
        loaded_full = (_clean_names(full) if isinstance(full, (list, tuple))
                       else [])
        with self._lock:
            self._homes = loaded_homes
            self._full = loaded_full

    def save(self) -> None:
        if self.path is None:
            return
        with self._lock:
            data = {
                "version": 1,
                "homes": {acc: list(names) for acc, names in self._homes.items()},
                "full": list(self._full),
            }
            text = json.dumps(data, ensure_ascii=False, indent=2)
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                tmp = self.path.with_name(self.path.name + ".tmp")
                tmp.write_text(text, encoding="utf-8")
                os.replace(tmp, self.path)
            except OSError:
                pass

    # ---- 查询 ----

    def _find_account(self, account: str) -> Optional[str]:
        key = _key(account)
        for acc in self._homes:
            if _key(acc) == key:
                return acc
        return None

    def accounts(self) -> List[str]:
        with self._lock:
            return list(self._homes)

    def homes_of(self, account: str) -> List[str]:
        with self._lock:
            acc = self._find_account(account)
            return list(self._homes.get(acc, [])) if acc else []

    def owners_of(self, name: str) -> List[str]:
        """返回所有保存了该名称家的账号（保持插入顺序）。"""
        key = _key(name)
        with self._lock:
            return [acc for acc, names in self._homes.items()
                    if any(_key(n) == key for n in names)]

    def is_full(self, account: str) -> bool:
        key = _key(account)
        with self._lock:
            return any(_key(a) == key for a in self._full)

    # ---- 修改 ----

    def set_homes(self, account: str, names: Iterable[str]) -> None:
        account = str(account or "").strip()
        if not account:
            return
        cleaned = _clean_names(names)
        with self._lock:
            acc = self._find_account(account) or account
            if self._homes.get(acc) == cleaned:
                return
            self._homes[acc] = cleaned
            self.save()

    def add(self, account: str, name: str) -> None:
        account = str(account or "").strip()
        name = str(name or "").strip()
        if not account or not name:
            return
        with self._lock:
            acc = self._find_account(account) or account
            names = self._homes.setdefault(acc, [])
            if not any(_key(n) == _key(name) for n in names):
                names.append(name)
            self._full = [a for a in self._full if _key(a) != _key(account)]
            self.save()

    def remove(self, account: str, name: Optional[str] = None) -> None:
        """从指定账号移除一个家；name 为 None 时移除该账号的全部记录。"""
        with self._lock:
            acc = self._find_account(account)
            if acc is not None:
                if name is None:
                    self._homes.pop(acc, None)
                else:
                    key = _key(name)
                    self._homes[acc] = [
                        n for n in self._homes[acc] if _key(n) != key]
            # 删除家后空出名额，满额标记随之清除
            self._full = [a for a in self._full if _key(a) != _key(account)]
            self.save()

    def set_full(self, account: str, full: bool = True) -> None:
        account = str(account or "").strip()
        if not account:
            return
        with self._lock:
            if full:
                if not any(_key(a) == _key(account) for a in self._full):
                    self._full.append(account)
                    self.save()
            else:
                kept = [a for a in self._full if _key(a) != _key(account)]
                if len(kept) != len(self._full):
                    self._full = kept
                    self.save()
