import asyncio
import os
import pwd
import re
from typing import Dict, List, Optional

import psutil

# 允许执行的命令白名单（仅限 gotty 和 kiro-cli）
ALLOWED_EXECUTABLES = {"gotty", "kiro-cli", "kiro"}

# 参数只允许安全字符：字母、数字、路径分隔符、点、横杠、等号、星号、冒号
_SAFE_ARG_PATTERN = re.compile(r"^[a-zA-Z0-9_./:=*\-]+$")


def _validate_executable(executable: str) -> str:
    """校验可执行文件是否在白名单中，返回校验后的路径"""
    basename = os.path.basename(executable)
    if basename not in ALLOWED_EXECUTABLES:
        raise ValueError(f"Executable not allowed: {basename}")
    return executable


def _validate_args(args: List[str]) -> List[str]:
    """校验命令参数，只允许安全字符"""
    validated = []
    for arg in args:
        s = str(arg)
        if not _SAFE_ARG_PATTERN.match(s):
            raise ValueError(f"Unsafe argument rejected: {s}")
        validated.append(s)
    return validated


class ProcessManager:
    def __init__(self):
        self.processes: Dict[int, asyncio.subprocess.Process] = {}

    async def start_process(
        self, cmd: list
    ) -> asyncio.subprocess.Process:
        if not cmd:
            raise ValueError("Empty command")

        # 分离可执行文件和参数，分别校验
        executable = _validate_executable(str(cmd[0]))
        args = _validate_args(cmd[1:]) if len(cmd) > 1 else []

        # 确保子进程继承正确的 HOME/USER 环境变量
        # systemd 服务环境可能缺少这些，导致 kiro-cli 找不到认证 token
        env = os.environ.copy()
        if "HOME" not in env or not env["HOME"]:
            try:
                env["HOME"] = pwd.getpwuid(os.getuid()).pw_dir
            except Exception:
                env["HOME"] = f"/home/{env.get('USER', 'ubuntu')}"
        if "USER" not in env or not env["USER"]:
            try:
                env["USER"] = pwd.getpwuid(os.getuid()).pw_name
            except Exception:
                env["USER"] = "ubuntu"
        # 确保 PATH 包含常用目录
        if "/usr/local/bin" not in env.get("PATH", ""):
            env["PATH"] = "/usr/local/bin:/usr/bin:/bin:" + env.get("PATH", "")

        # executable 已通过白名单校验，args 已通过安全字符校验
        process = await asyncio.create_subprocess_exec(
            executable, *args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            env=env,
        )
        self.processes[process.pid] = process
        return process

    async def kill_process(self, pid: int):
        try:
            proc = psutil.Process(pid)
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except psutil.TimeoutExpired:
                proc.kill()
        except psutil.NoSuchProcess:
            pass
        finally:
            self.processes.pop(pid, None)

    def is_alive(self, pid: int) -> bool:
        try:
            proc = psutil.Process(pid)
            return proc.is_running() and proc.status() != psutil.STATUS_ZOMBIE
        except psutil.NoSuchProcess:
            return False

    def get_process(self, pid: int) -> Optional[asyncio.subprocess.Process]:
        return self.processes.get(pid)
