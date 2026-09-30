"""lagun Windows 启动器。

绕过 lagun 在 Windows 上的兼容性问题：ldap_policy.py 无条件 `import fcntl`，
而 fcntl 是 Unix 专属文件锁模块（仅 LDAP 管理功能使用，本项目不需要）。

用法（等价于 lagun serve，可传任意 lagun 参数）:
    python tools/lagun/run_lagun.py            # 默认 127.0.0.1:8080 并自动打开浏览器
    python tools/lagun/run_lagun.py --no-open  # 不自动打开浏览器
    python tools/lagun/run_lagun.py --port 9090
"""

import sys
import types

if sys.platform == "win32" and "fcntl" not in sys.modules:
    fcntl = types.ModuleType("fcntl")
    fcntl.LOCK_EX = 2   # flock 常量（与 Linux 一致）
    fcntl.LOCK_UN = 8
    fcntl.flock = lambda fd, op: None  # 空实现：本地开发工具无需跨进程文件锁
    sys.modules["fcntl"] = fcntl

from lagun.cli import serve  # noqa: E402

if __name__ == "__main__":
    serve.main(args=sys.argv[1:], standalone_mode=False)
