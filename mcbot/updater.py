"""在线更新与热重载。

更新源固定在 https://github.com/SSChen09/McBot-py ：

1. 检测：优先 GitHub API 取默认分支最新提交；API 不可用时回退到
   commits/*.atom（同样支持代理），因此被墙时也能检查更新；
2. 下载：先走官方 codeload/github 归档，失败后依次尝试代理加速站点；
3. 安装：备份当前源码 → 解压到临时目录 → 覆盖源码（保留 config.json、
   logs、downloads、.git 等用户数据）→ 记录已安装提交；
4. 热重载：消息文案、路由、命令、自动回复、传送等模块用 importlib
   原地重载，无需重启；GUI/Web 前端文件变更则提示重启。

所有网络操作都在后台线程执行，GUI/Web 只轮询 ``state()``，不会卡界面。
"""
from __future__ import annotations

import importlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

REPO = "SSChen09/McBot-py"
REPO_URL = f"https://github.com/{REPO}"
API_COMMIT = f"https://api.github.com/repos/{REPO}/commits/{{branch}}"
ATOM_COMMIT = f"https://github.com/{REPO}/commits/{{branch}}.atom"
CODELOAD = f"https://codeload.github.com/{REPO}/zip/{{sha}}"
ARCHIVE = f"https://github.com/{REPO}/archive/{{sha}}.zip"

# 国内常用 GitHub 加速站点（前缀式）。按可用性顺序尝试。
PROXIES = (
    "https://ghfast.top/{url}",
    "https://gh-proxy.com/{url}",
    "https://ghproxy.net/{url}",
    "https://mirror.ghproxy.com/{url}",
)

HOT_MODULES = (
    "mcbot.chat_text",
    "mcbot.messages",
    "mcbot.routes",
    "mcbot.keycmd",
    "mcbot.auto_reply",
    "mcbot.chat_command",
    "mcbot.teleport",
    "mcbot.webauth",
)

SKIP_DIRS = {
    ".git", ".hg", ".svn", ".venv", "venv", "env", "node_modules",
    "__pycache__", "logs", "downloads", "_update_staging", "backups", ".idea",
    ".vscode", "dist", "build", "*.egg-info",
}
SKIP_FILES = {
    "config.json", "web_auth.json", "web_keys.json", ".update_state.json",
    "mcbot_session.json", "settings.json",
}
BACKUP_KEEP = 5
CHECK_CACHE_SECONDS = 120
MAX_NOTES = 4000


class UpdateError(RuntimeError):
    """更新流程中的可读错误。"""


def _short(sha: str, length: int = 7) -> str:
    return (sha or "")[:length]


def _now() -> float:
    return time.time()


def _time_text(ts: float) -> str:
    if not ts:
        return "从未"
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ts))


def _iso_to_ts(value: str) -> float:
    text = (value or "").strip()
    if not text:
        return 0.0
    try:
        return time.mktime(time.strptime(text[:19], "%Y-%m-%dT%H:%M:%S"))
    except (ValueError, OverflowError):
        return 0.0


class UpdateService:
    """单例式更新服务：线程安全的检测、下载、安装、热重载。"""

    def __init__(
        self,
        project_dir: str | Path,
        current_version: str = "",
        auto_check: bool = True,
        proxy: str = "",
        on_log: Optional[Callable[[str], None]] = None,
        restart_callback: Optional[Callable[[], None]] = None,
    ) -> None:
        self.project_dir = Path(project_dir).resolve()
        self.current_version = current_version or "unknown"
        self.auto_check = bool(auto_check)
        self.proxy = (proxy or "").strip()
        self.on_log = on_log
        self.restart_callback = restart_callback
        self._lock = threading.RLock()
        self._busy = ""
        self._state_file = self.project_dir / ".update_state.json"
        self._staging = self.project_dir / "_update_staging"
        self._download_dir = self.project_dir / "downloads"
        self._backup_dir = self.project_dir / "backups"
        self._state: Dict[str, Any] = {
            "repo": REPO,
            "repo_url": REPO_URL,
            "current": self.current_version,
            "current_sha": "",
            "latest": "",
            "latest_sha": "",
            "latest_date": "",
            "latest_message": "",
            "notes": "",
            "release_url": "",
            "available": False,
            "checking": False,
            "downloading": False,
            "installing": False,
            "progress": 0,
            "last_check": 0.0,
            "last_check_text": "从未",
            "error": "",
            "message": "",
            "source": "",
            "via": "",
            "proxy": self.proxy,
            "restart_required": False,
            "hot_reloaded": 0,
            "hot_reload_at": "",
            "auto_check": self.auto_check,
        }
        self._load_state()
        last_check = float(self._state.get("last_check") or 0)
        if self.auto_check and (not last_check
                                or _now() - last_check > 6 * 3600):
            self.check_async()

    # ------------------------------------------------------------ 状态

    def state(self) -> Dict[str, Any]:
        with self._lock:
            data = dict(self._state)
            data["busy"] = self._busy
            data["time"] = _time_text(_now())
            data["last_check_text"] = _time_text(float(data.get("last_check") or 0))
            data["hot_modules"] = list(HOT_MODULES)
            return data

    def configure(self, *, auto_check: Optional[bool] = None,
                  proxy: Optional[str] = None) -> None:
        with self._lock:
            if auto_check is not None:
                self.auto_check = bool(auto_check)
                self._state["auto_check"] = self.auto_check
            if proxy is not None:
                self.proxy = str(proxy).strip()
                self._state["proxy"] = self.proxy

    def _load_state(self) -> None:
        try:
            data = json.loads(self._state_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        if isinstance(data, dict):
            self._state["current_sha"] = str(data.get("installed_sha") or "")
            self._state["latest_sha"] = str(data.get("installed_sha") or "")
            self._state["last_check"] = float(data.get("last_check") or 0)
            if data.get("installed_at"):
                self._state["message"] = (
                    f"上次更新完成于 {data['installed_at']}")
            if data.get("proxy"):
                self.proxy = str(data["proxy"])
                self._state["proxy"] = self.proxy

    def _save_state(self) -> None:
        data = {
            "installed_sha": self._state.get("latest_sha", ""),
            "installed_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "last_check": self._state.get("last_check", 0),
            "proxy": self.proxy,
            "version": self.current_version,
        }
        try:
            self._state_file.write_text(
                json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError:
            pass

    def _log(self, text: str) -> None:
        if self.on_log:
            try:
                self.on_log(text)
            except Exception:
                pass

    def _set(self, **kwargs: Any) -> None:
        with self._lock:
            self._state.update(kwargs)

    # ------------------------------------------------------------ 网络

    def _proxy_urls(self, url: str) -> List[str]:
        urls = [url]
        custom = self.proxy.strip()
        if custom:
            if "{url}" in custom:
                urls.append(custom.replace("{url}", url))
            else:
                urls.append(custom.rstrip("/") + "/" + url)
        for template in PROXIES:
            candidate = template.replace("{url}", url)
            if candidate not in urls:
                urls.append(candidate)
        return urls

    def _read_url(self, url: str, timeout: float = 10.0,
                  proxies: bool = True) -> Tuple[bytes, str]:
        """读取 URL；直连失败后尝试代理，返回 (内容, 使用地址)。"""
        errors: List[str] = []
        candidates = self._proxy_urls(url) if proxies else [url]
        for index, candidate in enumerate(candidates):
            request = urllib.request.Request(
                candidate,
                headers={
                    "User-Agent": f"McBot-Updater/{self.current_version}",
                    "Accept": "application/vnd.github+json, text/html, */*",
                },
            )
            try:
                with urllib.request.urlopen(request, timeout=timeout) as resp:
                    data = resp.read()
                if data:
                    if index:
                        self._log(f"[更新] 官方地址不可用，已通过加速站点访问")
                    return data, candidate
                errors.append("空响应")
            except (urllib.error.URLError, urllib.error.HTTPError,
                    socket.timeout, TimeoutError, OSError) as exc:
                errors.append(f"{type(exc).__name__}: {exc}")
        raise UpdateError("网络请求失败（官方与加速站点均不可用）："
                          + "；".join(errors[:3]))

    def _remote_commit(self) -> Dict[str, Any]:
        errors: List[str] = []
        for branch in ("master", "main"):
            try:
                data, via = self._read_url(API_COMMIT.format(branch=branch))
                payload = json.loads(data.decode("utf-8"))
                sha = str(payload.get("sha") or "").strip()
                commit = payload.get("commit") or {}
                if sha:
                    return {
                        "sha": sha,
                        "date": str(commit.get("committer", {}).get("date")
                                    or commit.get("author", {}).get("date") or ""),
                        "message": str(commit.get("message") or ""),
                        "url": str(payload.get("html_url") or REPO_URL),
                        "branch": branch,
                        "via": "GitHub API" if via.startswith("https://api.github.com")
                               else "GitHub API（加速）",
                    }
            except Exception as exc:  # noqa: BLE001 - 继续尝试 atom
                errors.append(f"API {branch}: {exc}")

            try:
                data, via = self._read_url(ATOM_COMMIT.format(branch=branch))
                text = data.decode("utf-8", "replace")
                match = re.search(
                    r"Grit::Commit/([0-9a-f]{40})", text)
                if match:
                    updated = re.search(
                        r"<updated>([^<]+)</updated>", text)
                    title = re.search(
                        r"<title>\s*([^<]+?)\s*</title>", text)
                    return {
                        "sha": match.group(1),
                        "date": updated.group(1) if updated else "",
                        "message": title.group(1) if title else "",
                        "url": f"{REPO_URL}/commit/{match.group(1)}",
                        "branch": branch,
                        "via": "GitHub Atom" if via.startswith("https://github")
                               else "GitHub Atom（加速）",
                    }
            except Exception as exc:  # noqa: BLE001
                errors.append(f"Atom {branch}: {exc}")
        raise UpdateError("无法获取远程版本：" + "；".join(errors[:4]))

    @staticmethod
    def _newest_source_mtime(project: Path) -> float:
        newest = 0.0
        for pattern in ("mcbot/*.py", "mcbot/web/*", "run.*", "*.py"):
            for path in project.glob(pattern):
                try:
                    newest = max(newest, path.stat().st_mtime)
                except OSError:
                    continue
        return newest

    # ------------------------------------------------------------ 检测

    def check_async(self, force: bool = False) -> bool:
        with self._lock:
            if self._busy:
                return False
            if (not force and self._state.get("last_check")
                    and _now() - float(self._state["last_check"])
                    < CHECK_CACHE_SECONDS):
                return False
            self._busy = "check"
            self._state["checking"] = True
            self._state["error"] = ""
            self._state["message"] = "正在检查更新…"
        threading.Thread(target=self._check_worker, daemon=True,
                         name="mcbot-update-check").start()
        return True

    def _check_worker(self) -> None:
        try:
            remote = self._remote_commit()
            with self._lock:
                local_sha = str(self._state.get("current_sha") or "")
                installed_sha = str(self._state.get("latest_sha") or "")
                known_sha = local_sha or installed_sha
                if known_sha:
                    available = remote["sha"] != known_sha
                else:
                    remote_ts = _iso_to_ts(remote.get("date", ""))
                    local_ts = self._newest_source_mtime(self.project_dir)
                    available = bool(remote_ts and remote_ts > local_ts + 90)
                notes = (remote.get("message") or "").strip()
                if len(notes) > MAX_NOTES:
                    notes = notes[:MAX_NOTES] + "…"
                self._state.update({
                    "latest": _short(remote["sha"]),
                    "latest_sha": remote["sha"],
                    "latest_date": remote.get("date", ""),
                    "latest_message": notes.splitlines()[0] if notes else "",
                    "notes": notes,
                    "release_url": remote.get("url", REPO_URL),
                    "available": available,
                    "source": remote.get("branch", ""),
                    "via": remote.get("via", ""),
                    "last_check": _now(),
                    "message": ("发现新版本 " + _short(remote["sha"])
                                if available else "已是最新版本"),
                })
            self._log("[更新] " + (
                f"发现新提交 {_short(remote['sha'])}"
                if self._state["available"] else "当前已是最新版本"))
        except Exception as exc:  # noqa: BLE001
            with self._lock:
                self._state["error"] = str(exc)
                self._state["message"] = "检查更新失败"
                self._state["last_check"] = _now()
            self._log(f"[更新] ❌ 检查失败：{exc}")
        finally:
            with self._lock:
                self._state["checking"] = False
                self._busy = ""

    # ------------------------------------------------------------ 下载

    def _download_path(self, sha: str) -> Path:
        return self._download_dir / f"McBot-py-{_short(sha, 12)}.zip"

    def _download(self, sha: str) -> Path:
        self._download_dir.mkdir(parents=True, exist_ok=True)
        target = self._download_path(sha)
        if target.is_file() and target.stat().st_size > 1024:
            return target

        errors: List[str] = []
        partial = target.with_suffix(".part")
        for base in (CODELOAD, ARCHIVE):
            url = base.format(sha=sha)
            for candidate in self._proxy_urls(url):
                try:
                    self._set(message="正在下载更新包…", progress=0)
                    request = urllib.request.Request(
                        candidate,
                        headers={"User-Agent": f"McBot-Updater/{self.current_version}"},
                    )
                    with urllib.request.urlopen(request, timeout=20) as resp, \
                            open(partial, "wb") as handle:
                        total = int(resp.headers.get("Content-Length") or 0)
                        done = 0
                        while True:
                            block = resp.read(64 * 1024)
                            if not block:
                                break
                            handle.write(block)
                            done += len(block)
                            if total:
                                self._set(progress=min(99, int(done * 100 / total)))
                    if partial.stat().st_size <= 1024:
                        raise UpdateError("下载内容为空")
                    partial.replace(target)
                    self._set(progress=100)
                    if candidate != url:
                        self._log("[更新] 下载已通过加速站点完成")
                    return target
                except Exception as exc:  # noqa: BLE001
                    errors.append(f"{type(exc).__name__}: {exc}")
                    try:
                        partial.unlink(missing_ok=True)  # type: ignore[name-defined]
                    except Exception:
                        pass
        raise UpdateError("下载更新包失败（官方与加速站点均不可用）："
                          + "；".join(errors[:4]))

    # ------------------------------------------------------------ 安装

    def _safe_extract(self, archive: Path) -> Path:
        staging = self._staging
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)
        staging.mkdir(parents=True, exist_ok=True)
        root = staging.resolve()
        with zipfile.ZipFile(archive) as bundle:
            bad = bundle.testzip()
            if bad:
                raise UpdateError(f"更新包损坏：{bad}")
            for member in bundle.infolist():
                target = (staging / member.filename).resolve()
                if root not in target.parents and target != root:
                    raise UpdateError("更新包包含非法路径，已拒绝安装")
            bundle.extractall(staging)
        candidates = [p for p in staging.iterdir() if p.is_dir()]
        for candidate in candidates:
            if (candidate / "mcbot" / "__init__.py").is_file():
                return candidate
        if (staging / "mcbot" / "__init__.py").is_file():
            return staging
        raise UpdateError("更新包结构不正确：未找到 mcbot 包")

    @staticmethod
    def _skip(relative: Path) -> bool:
        parts = set(relative.parts)
        if parts & SKIP_DIRS:
            return True
        if relative.name in SKIP_FILES:
            return True
        if "__pycache__" in relative.parts:
            return True
        return False

    def _backup(self) -> Optional[Path]:
        self._backup_dir.mkdir(parents=True, exist_ok=True)
        name = "backup-" + time.strftime("%Y%m%d-%H%M%S") + ".zip"
        target = self._backup_dir / name
        try:
            with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as bundle:
                for path in self.project_dir.rglob("*"):
                    if not path.is_file():
                        continue
                    relative = path.relative_to(self.project_dir)
                    if self._skip(relative):
                        continue
                    bundle.write(path, relative.as_posix())
            backups = sorted(self._backup_dir.glob("backup-*.zip"),
                             key=lambda p: p.stat().st_mtime, reverse=True)
            for old in backups[BACKUP_KEEP:]:
                old.unlink(missing_ok=True)
            return target
        except OSError:
            try:
                target.unlink(missing_ok=True)
            except OSError:
                pass
            return None

    def _install_from(self, source_root: Path,
                      sha: str) -> Tuple[List[str], bool]:
        changed: List[str] = []
        for path in source_root.rglob("*"):
            if not path.is_file():
                continue
            relative = path.relative_to(source_root)
            if self._skip(relative):
                continue
            target = self.project_dir / relative
            try:
                if target.is_file() and target.read_bytes() == path.read_bytes():
                    continue
            except OSError:
                pass
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
            try:
                os.utime(target, None)
            except OSError:
                pass
            changed.append(relative.as_posix())

        for cache in self.project_dir.rglob("__pycache__"):
            if cache.is_dir():
                shutil.rmtree(cache, ignore_errors=True)

        with self._lock:
            self._state["latest_sha"] = sha
            self._state["available"] = False
        self._save_state()
        return changed, any(
            not self._is_hot_file(item) for item in changed)

    @staticmethod
    def _is_hot_file(relative: str) -> bool:
        if not relative.startswith("mcbot/") or not relative.endswith(".py"):
            return relative in {"VERSION", "mcbot/__init__.py"}
        module = "mcbot." + relative[len("mcbot/"):-3].replace("/", ".")
        return module in HOT_MODULES or relative == "mcbot/__init__.py"

    def download_async(self) -> bool:
        with self._lock:
            if self._busy:
                return False
            sha = str(self._state.get("latest_sha") or "")
            if not sha:
                self._state["error"] = "还没有可下载的更新，请先检查更新"
                return False
            if not self._state.get("available"):
                self._state["error"] = "当前已是最新版本，无需下载"
                return False
            self._busy = "download"
            self._state.update({
                "downloading": True, "error": "", "message": "准备下载…",
                "progress": 0,
            })
        threading.Thread(target=self._download_worker, args=(sha,),
                         daemon=True, name="mcbot-update-download").start()
        return True

    def _download_worker(self, sha: str) -> None:
        try:
            archive = self._download(sha)
            self._set(message=f"更新包已下载：{archive.name}",
                      progress=100, error="")
            self._log(f"[更新] ✅ 更新包已下载：{archive}")
        except Exception as exc:  # noqa: BLE001
            self._set(error=str(exc), message="下载失败", progress=0)
            self._log(f"[更新] ❌ 下载失败：{exc}")
        finally:
            with self._lock:
                self._state["downloading"] = False
                self._busy = ""

    def install_async(self) -> bool:
        with self._lock:
            if self._busy:
                return False
            sha = str(self._state.get("latest_sha") or "")
            if not sha:
                self._state["error"] = "还没有可安装的更新，请先检查更新"
                return False
            if not self._state.get("available"):
                self._state["error"] = "当前已是最新版本，无需安装"
                return False
            self._busy = "install"
            self._state.update({
                "installing": True, "error": "", "message": "准备安装…",
                "progress": 0,
            })
        threading.Thread(target=self._install_worker, args=(sha,),
                         daemon=True, name="mcbot-update-install").start()
        return True

    def _install_worker(self, sha: str) -> None:
        try:
            self._set(message="下载更新包…")
            archive = self._download(sha)
            self._set(message="校验并解压更新包…", progress=30)
            source_root = self._safe_extract(archive)
            self._set(message="备份当前版本…", progress=40)
            backup = self._backup()
            if backup:
                self._log(f"[更新] 已备份当前源码：{backup.name}")
            self._set(message="写入新版本文件…", progress=55)
            changed, restart_needed = self._install_from(source_root, sha)
            self._set(
                available=False, message="更新已安装",
                progress=100, latest=_short(sha), last_check=_now(),
                error="", restart_required=restart_needed)
            self._log(f"[更新] ✅ 已安装 {_short(sha)}，"
                      f"更新 {len(changed)} 个文件")
            if restart_needed:
                self._log("[更新] ⚠ 界面/客户端文件有变更，"
                          "需要重启程序后生效")
            else:
                reloaded = self.hot_reload()
                if reloaded:
                    self._log(f"[更新] ♻ 已热重载 {reloaded} 个模块")
        except Exception as exc:  # noqa: BLE001
            self._set(error=str(exc), message="安装失败", progress=0)
            self._log(f"[更新] ❌ 安装失败：{exc}")
        finally:
            with self._lock:
                self._state["installing"] = False
                self._busy = ""
                try:
                    if self._staging.exists():
                        shutil.rmtree(self._staging, ignore_errors=True)
                except OSError:
                    pass

    # ------------------------------------------------------------ 热重载

    def hot_reload(self) -> int:
        """原地重载可安全替换的模块，返回成功数量。"""
        count = 0
        for name in HOT_MODULES:
            try:
                module = importlib.import_module(name)
                importlib.reload(module)
                count += 1
            except Exception as exc:  # noqa: BLE001
                self._log(f"[更新] ⚠ 模块 {name} 热重载失败：{exc}")
        with self._lock:
            self._state["hot_reloaded"] = count
            self._state["hot_reload_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
        return count

    def reload_async(self) -> bool:
        with self._lock:
            if self._busy:
                return False
            self._busy = "reload"
            self._state["message"] = "正在热重载…"
        threading.Thread(target=self._reload_worker, daemon=True,
                         name="mcbot-update-reload").start()
        return True

    def _reload_worker(self) -> None:
        try:
            count = self.hot_reload()
            self._set(message=f"已热重载 {count} 个模块", error="")
            self._log(f"[更新] ♻ 热重载完成：{count} 个模块")
        except Exception as exc:  # noqa: BLE001
            self._set(error=str(exc), message="热重载失败")
        finally:
            with self._lock:
                self._busy = ""

    # ------------------------------------------------------------ 重启

    def restart(self) -> None:
        if self.restart_callback:
            self.restart_callback()
            return
        self.restart_process()

    def restart_process(self) -> None:
        """启动一个新进程并退出当前进程（Web 独立模式使用）。"""
        argv = [sys.executable]
        if getattr(sys, "frozen", False):
            argv += sys.argv[1:]
        else:
            argv += sys.argv
        try:
            flags = 0
            if os.name == "nt":
                flags = (getattr(subprocess, "DETACHED_PROCESS", 0)
                         | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
            subprocess.Popen(argv, cwd=str(self.project_dir),
                             close_fds=True, creationflags=flags)
        except Exception as exc:  # noqa: BLE001
            raise UpdateError(f"无法启动新进程：{exc}") from exc
        os._exit(0)
