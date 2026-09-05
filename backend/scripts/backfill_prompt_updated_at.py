"""为历史 Prompt 补齐缺失/空白 updated_at，默认只读 dry-run。

仓库根目录：
    python backend/scripts/backfill_prompt_updated_at.py
    python backend/scripts/backfill_prompt_updated_at.py --apply --expected-sha256 <dry-run 的 source_sha256>

Apply 应在停止模板编辑、后端未运行时执行；该离线工具不协调在线写入，
下次启动后端会加载新 token。只补时间戳，不修改正文或已有非空 token。
写入前创建原始字节备份 <源文件名>.updated-at.bak（拒绝覆盖已有备份），
以同目录临时文件原子替换源文件。原始备份供人工确认后恢复，不自动回滚新编辑。
输出仅有数量和文件指纹，不输出模板正文。
"""

from __future__ import annotations

import argparse
from datetime import UTC, datetime
import hashlib
import json
import os
from pathlib import Path
import tempfile


DEFAULT_PATH = Path(__file__).resolve().parents[1] / "data" / "prompt_templates.json"


def _template_items(document: object) -> list[dict]:
    items = document.get("templates") if isinstance(document, dict) else document
    if not isinstance(items, list):
        raise ValueError("模板文件必须为列表或含 templates 列表的对象")
    seen: set[str] = set()
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("模板列表含非对象记录，拒绝写入")
        template_id = item.get("id")
        if not isinstance(template_id, str) or not template_id.strip() or template_id in seen:
            raise ValueError("模板 ID 缺失或重复，拒绝写入")
        seen.add(template_id)
        token = item.get("updated_at")
        if token is not None and not isinstance(token, str):
            raise ValueError("已有 updated_at 不是字符串，需先人工核对")
    return items


def backfill_prompt_updated_at(
    path: Path,
    *,
    dry_run: bool = True,
    expected_sha256: str | None = None,
) -> dict:
    path = Path(path).absolute()
    if path.is_symlink():
        raise ValueError("请直接指定实际模板文件，不处理符号链接")
    original = path.read_bytes()
    source_sha256 = hashlib.sha256(original).hexdigest()
    if not dry_run and expected_sha256 != source_sha256:
        raise ValueError("源文件指纹不匹配；请重新 dry-run 后使用 source_sha256")
    document = json.loads(original.decode("utf-8-sig"))
    items = _template_items(document)
    timestamp = datetime.now(UTC).isoformat().replace("+00:00", "Z")
    changed = 0
    for item in items:
        if not (item.get("updated_at") or "").strip():
            item["updated_at"] = timestamp
            changed += 1
    result = {
        "mode": "dry-run" if dry_run else "apply",
        "total": len(items),
        "changed": changed,
        "preserved": len(items) - changed,
        "source_sha256": source_sha256,
        "applied": False,
    }
    if dry_run or not changed:
        return result

    # 原始文件和外层元数据完整保留在备份中；不使用 repo 写函数，
    # 避免顺带归一化正文、参数或丢弃模板文件顶层的扩展字段。
    payload = (json.dumps(document, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    backup = path.with_name(path.name + ".updated-at.bak")
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=path.name + ".", suffix=".tmp", delete=False) as out:
            temporary = Path(out.name)
            out.write(payload)
            out.flush()
            os.fsync(out.fileno())
        if path.read_bytes() != original:
            raise ValueError("模板文件在预演后发生变化，拒绝覆盖")
        with backup.open("xb") as out:
            out.write(original)
            out.flush()
            os.fsync(out.fileno())
        if path.read_bytes() != original:
            raise ValueError("模板文件在备份期间发生变化，拒绝覆盖")
        os.replace(temporary, path)
        temporary = None
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    result["applied"] = True
    result["result_sha256"] = hashlib.sha256(payload).hexdigest()
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--path", type=Path, default=DEFAULT_PATH, help="Prompt 模板文件")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="只读预演（默认）")
    mode.add_argument("--apply", action="store_true", help="离线备份并写入；需 source_sha256")
    parser.add_argument("--expected-sha256", help="上次 dry-run 返回的 source_sha256")
    args = parser.parse_args(argv)
    if args.apply and not args.expected_sha256:
        parser.error("--apply 必须提供 --expected-sha256；先运行 dry-run")
    try:
        result = backfill_prompt_updated_at(
            args.path, dry_run=not args.apply, expected_sha256=args.expected_sha256
        )
    except (OSError, ValueError) as error:
        # JSON 解析或操作系统异常可能带正文/私有路径，不回显原始异常。
        print(json.dumps({"error_type": type(error).__name__, "applied": False}, ensure_ascii=False))
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
