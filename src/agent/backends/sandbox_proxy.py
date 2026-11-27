"""
沙箱代理层（稳定句柄 + 热替换）

`SandboxBackendProxy` 继承 `BaseSandbox`，因此对 `CompositeBackend` /
`FilesystemMiddleware` 来说它是一个完整合法的沙箱后端；内部则把所有调用委托给
当前活跃的 `CustomOpenSandbox`，并支持 `replace_backend()` 运行时热替换。

关键点：
- 继承 BaseSandbox 后，`ls/read/write/edit/grep/glob` 等协议方法由框架基于
  `execute()` / `upload_files()` 自动派生，不会与文件系统工具冲突。
- `replace_backend()` 让沙箱故障重建后，工具持有的稳定句柄自动指向新实例。
"""
from typing import Optional

from deepagents.backends.sandbox import BaseSandbox
from deepagents.backends.protocol import (
    ExecuteResponse,
    FileDownloadResponse,
    FileUploadResponse,
)

from .custom_opensandbox import CustomOpenSandbox
from ..log_utils import sandbox_logger


class SandboxBackendProxy(BaseSandbox):
    """沙箱代理器：稳定接口 + 热替换底层 CustomOpenSandbox。"""

    def __init__(self, backend: Optional[CustomOpenSandbox] = None):
        self._backend = backend

    def replace_backend(self, new_backend: CustomOpenSandbox):
        """热替换底层沙箱实例（故障恢复 / 切换运行时环境）。"""
        old = self._backend
        self._backend = new_backend
        if old:
            old.destroy()
        sandbox_logger.info("Sandbox backend hot-swapped")

    @property
    def backend(self) -> CustomOpenSandbox:
        if self._backend is None:
            raise RuntimeError("No sandbox backend available")
        return self._backend

    # ============================================================
    # BaseSandbox 抽象接口（协议方法由此派生）
    # ============================================================

    def execute(
        self,
        command: str,
        *,
        timeout: int | None = None,
    ) -> ExecuteResponse:
        """执行 shell 命令（委托给真实沙箱）。"""
        return self.backend.execute(command, timeout=timeout)

    def upload_files(self, files: list[tuple[str, bytes]]) -> list[FileUploadResponse]:
        """批量上传文件（委托）。"""
        return self.backend.upload_files(files)

    def download_files(self, paths: list[str]) -> list[FileDownloadResponse]:
        """批量下载文件（委托）。"""
        return self.backend.download_files(paths)

    @property
    def id(self) -> str:
        """沙箱唯一标识。"""
        if self._backend is None:
            return "disconnected"
        return getattr(self._backend, "id", "proxy")

    # ============================================================
    # 常用便捷方法（工具/中间件直接调用）
    # ============================================================

    def read_file(self, path: str) -> str:
        return self.backend.read_file(path)

    def read_file_bytes(self, path: str) -> bytes:
        """读取文件原始字节（图表/文档下载时使用）"""
        return self.backend.read_file_bytes(path)

    def write_file(self, path: str, content: str | bytes) -> str:
        return self.backend.write_file(path, content)

    def list_dir(self, path: str = ".") -> list[str]:
        return self.backend.list_dir(path)

    def ping(self) -> bool:
        if self._backend is None:
            return False
        return self._backend.ping()

    def destroy(self):
        if self._backend:
            self._backend.destroy()

    def edit_file(self, path: str, old_text: str, new_text: str) -> str:
        return self.backend.edit_file(path, old_text, new_text)

    def mkdir(self, path: str) -> str:
        return self.backend.mkdir(path)

    def rm(self, path: str) -> str:
        return self.backend.rm(path)

    def cp(self, src: str, dst: str) -> str:
        return self.backend.cp(src, dst)

    def mv(self, src: str, dst: str) -> str:
        return self.backend.mv(src, dst)

    def cat(self, path: str) -> str:
        return self.backend.cat(path)

    def pwd(self) -> str:
        return self.backend.pwd()

    def env(self) -> str:
        return self.backend.env()

    def pip_install(self, package: str) -> str:
        return self.backend.pip_install(package)

    def python_exec(self, script: str) -> ExecuteResponse:
        return self.backend.python_exec(script)

    def go_exec(self, code: str) -> ExecuteResponse:
        return self.backend.go_exec(code)

    def node_exec(self, code: str) -> ExecuteResponse:
        return self.backend.node_exec(code)

    def file_exists(self, path: str) -> bool:
        return self.backend.file_exists(path)

    def download_file_to_host(self, remote_path: str, local_path: str) -> str:
        return self.backend.download_file_to_host(remote_path, local_path)

    def upload_directory(self, local_dir: str, remote_dir: str) -> str:
        return self.backend.upload_directory(local_dir, remote_dir)
