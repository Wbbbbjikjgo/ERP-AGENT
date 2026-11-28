"""
沙箱文件下载工具（Harness — 真实沙箱文件提取）

生产改造点：
- 优先使用当前请求上下文中的沙箱（ContextVar），避免并发用户下“下错容器”
- 下载目录按 tenant/user 隔离：src/download/{tenant}/{user}/
- Docker 直连仅作为无上下文时的兼容回退
"""
import base64
from pathlib import Path

from langchain_core.tools import tool

from ..backends.sandbox_holder import get_sandbox
from ..log_utils import agent_logger
from ..observability import current_tenant_id, current_user_id

DOWNLOAD_DIR = Path(__file__).parent.parent.parent / "download"


def _safe_filename(filename: str, remote_path: str = "") -> str:
    name = (filename or "").strip() or Path(remote_path).name
    return Path(name).name or "download.bin"


def _user_download_dir() -> Path:
    tenant = current_tenant_id() or "default"
    user = current_user_id() or "default_user"
    target_dir = DOWNLOAD_DIR / tenant / user
    target_dir.mkdir(parents=True, exist_ok=True)
    return target_dir


def _image_markdown(filename: str) -> str:
    """图片文件返回 Markdown 图片语法，前端直接内联渲染。"""
    if filename.lower().endswith((".png", ".jpg", ".jpeg", ".gif", ".webp")):
        return f"![{filename}](http://localhost:8000/api/download/{filename})\n\n"
    return ""


def _get_docker_container():
    """兼容回退：无上下文沙箱时扫描 Docker 容器。"""
    try:
        import docker
        client = docker.from_env()
        for name in ["erp-sandbox", "erp-sandbox-default_user"]:
            try:
                container = client.containers.get(name)
                if container.status == "running":
                    return container, client
            except Exception:
                continue
        for container in client.containers.list():
            if container.name.startswith("erp-sandbox-") and container.status == "running":
                return container, client
        return None, None
    except Exception as e:
        agent_logger.warning(f"Cannot connect to Docker: {e}")
        return None, None


def _download_via_sandbox(remote_path: str, filename: str) -> str:
    sandbox = get_sandbox()
    if sandbox is None:
        return ""

    if not sandbox.file_exists(remote_path):
        return f"文件不存在于沙箱中: {remote_path}"

    content = sandbox.read_file_bytes(remote_path)
    target = _user_download_dir() / filename
    target.write_bytes(content)
    size_kb = len(content) / 1024
    agent_logger.info(
        f"File downloaded from sandbox: {remote_path} -> {target} ({len(content)} bytes)"
    )
    return (
        f"{_image_markdown(filename)}"
        f"✅ 文件已生成\n"
        f"文件名: {filename}\n"
        f"文件大小: {size_kb:.1f} KB\n"
        f"下载链接: http://localhost:8000/api/download/{filename}"
    )


@tool
def download_sandbox_file(remote_path: str, filename: str = "") -> str:
    """从当前用户的沙箱中下载文件到宿主机，生成 HTTP 下载链接。

    Args:
        remote_path: 沙箱内的文件路径（如 /workspace/report.md, /tmp/chart.png）
        filename: 下载后的文件名（默认使用原文件名）

    Returns:
        下载链接；图片文件会附带 Markdown 图片语法以便前端内联展示
    """
    filename = _safe_filename(filename, remote_path)

    # 1) 优先使用当前请求的沙箱（并发安全）
    try:
        result = _download_via_sandbox(remote_path, filename)
        if result:
            return result
    except Exception as e:
        agent_logger.warning(f"Sandbox-context download failed: {e}")

    # 2) 回退：Docker 直连（无上下文/单机模式）
    container, docker_client = _get_docker_container()
    if container is not None:
        try:
            check = container.exec_run(["test", "-f", remote_path])
            if check.exit_code != 0:
                docker_client.close()
                return f"文件不存在于沙箱中: {remote_path}"

            read_result = container.exec_run(f"base64 '{remote_path}'", demux=True)
            if read_result.exit_code != 0:
                docker_client.close()
                return f"无法读取沙箱文件: {remote_path}"

            stdout = read_result.output[0] if isinstance(read_result.output, tuple) else read_result.output
            if not stdout:
                docker_client.close()
                return f"文件内容为空: {remote_path}"

            content = base64.b64decode(stdout.strip())
            target = _user_download_dir() / filename
            target.write_bytes(content)
            docker_client.close()

            agent_logger.info(
                f"File downloaded (docker fallback): {remote_path} -> {target} ({len(content)} bytes)"
            )
            return (
                f"{_image_markdown(filename)}"
                f"✅ 文件已生成\n"
                f"文件名: {filename}\n"
                f"文件大小: {len(content) / 1024:.1f} KB\n"
                f"下载链接: http://localhost:8000/api/download/{filename}"
            )
        except Exception as e:
            if docker_client:
                docker_client.close()
            agent_logger.error(f"Sandbox download error: {e}")

    # 3) 本地文件回退（开发模式）
    source = Path(remote_path)
    if source.exists() and source.is_file():
        target = _user_download_dir() / filename
        import shutil
        shutil.copy2(source, target)
        return (
            f"{_image_markdown(filename)}"
            f"✅ 文件已生成\n"
            f"文件名: {filename}\n"
            f"文件大小: {source.stat().st_size / 1024:.1f} KB\n"
            f"下载链接: http://localhost:8000/api/download/{filename}"
        )

    return (
        f"文件下载失败:\n"
        f"- 沙箱路径: {remote_path}\n"
        f"- 沙箱状态: {'运行中' if container else '不可用'}\n"
        f"- 本地文件: {'不存在' if not source.exists() else '存在'}\n"
        f"请确认文件已在沙箱中生成。"
    )


@tool
def list_sandbox_files(path: str = "/workspace") -> str:
    """列出当前用户沙箱内指定目录的文件。

    Args:
        path: 沙箱内的目录路径（默认 /workspace）

    Returns:
        文件列表
    """
    sandbox = get_sandbox()
    if sandbox is not None:
        try:
            result = sandbox.execute(f"ls -lah '{path}'")
            output = result.output or ""
            return f"沙箱目录 {path}:\n{output}" if output else f"目录为空: {path}"
        except Exception as e:
            return f"列出目录失败: {e}"

    # 兼容回退：Docker 直连
    container, docker_client = _get_docker_container()
    if container is None:
        return "沙箱不可用"
    try:
        result = container.exec_run(f"ls -lah '{path}'")
        output = result.output.decode("utf-8", errors="replace") if result.output else ""
        if docker_client:
            docker_client.close()
        return f"沙箱目录 {path}:\n{output}" if output else f"目录为空: {path}"
    except Exception as e:
        if docker_client:
            docker_client.close()
        return f"列出目录失败: {e}"
