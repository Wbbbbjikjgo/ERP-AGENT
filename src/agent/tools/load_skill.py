"""
按需加载 Skill 的工具。

Skills 采用“索引 + 按需加载”：
- system prompt 只给技能清单（name/description）
- 模型命中某个技能后调用 `load_skill(name)` 取完整 SKILL.md
"""
from pathlib import Path

from langchain_core.tools import tool

SKILLS_DIR = Path(__file__).parent.parent.parent / "skills"


def _iter_skill_files():
    if not SKILLS_DIR.exists():
        return
    for skill_md in sorted(SKILLS_DIR.rglob("SKILL.md")):
        yield skill_md.parent.name, skill_md
    for md in sorted(SKILLS_DIR.rglob("*.md")):
        if md.name == "SKILL.md":
            continue
        yield md.stem, md


@tool
def load_skill(skill_name: str) -> str:
    """加载指定技能的完整说明与步骤。

    Args:
        skill_name: 技能名称（目录名或文件名，例如 supplier-analysis、pdf-image-text-extractor）

    Returns:
        技能完整内容（SKILL.md），未找到时返回可用技能列表。
    """
    target = (skill_name or "").strip()
    if not target:
        return "错误: skill_name 不能为空"

    available = []
    for name, path in _iter_skill_files():
        available.append(name)
        if name == target or target in name:
            try:
                content = path.read_text(encoding="utf-8")
            except Exception as e:
                return f"读取技能失败: {e}"
            return f"### Skill: {path.relative_to(SKILLS_DIR)}\n\n{content}"

    return f"未找到技能 '{target}'。可用技能: {', '.join(sorted(set(available)))}"
