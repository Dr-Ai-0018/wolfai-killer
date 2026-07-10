"""Register legacy role portraits in SQLite and rebuild manifest.json."""

from __future__ import annotations

import argparse
import hashlib
import shutil
import sys
from pathlib import Path
from typing import Iterable, Optional

from sqlmodel import Session, select


BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.domain.catalog import ROLE_CODE_MAP  # noqa: E402
from app.services import portrait_service  # noqa: E402
from app.storage.db import create_engine, init_db  # noqa: E402
from app.storage.models import RolePortrait  # noqa: E402


def sha8(path: Path) -> str:
    return hashlib.sha1(path.read_bytes()).hexdigest()[:8]


def prompt_snapshot_for(role_code: str, use_tag: str, source_label: str) -> str:
    return f"LEGACY MIGRATION: {role_code} {use_tag} portrait from {source_label}"


def existing_portrait(session: Session, role_code: str, filename: str) -> Optional[RolePortrait]:
    return session.exec(
        select(RolePortrait)
        .where(RolePortrait.role_code == role_code)
        .where(RolePortrait.filename == filename)
    ).first()


def register_legacy_portrait(
    engine,
    *,
    role_code: str,
    source: Path,
    use_tag: str,
    style_variant: str,
    source_label: str,
    data_dir: Path,
    frontend_roles_dir: Path,
    dry_run: bool,
    meta_extra: Optional[dict] = None,
) -> tuple[bool, str]:
    digest = sha8(source)
    filename = f"{use_tag}-{style_variant}-legacy-{digest}{source.suffix or '.webp'}"
    target_dir = data_dir / "portraits" / role_code
    target = target_dir / filename
    if dry_run:
        return True, f"{role_code} {use_tag}: {source_label} -> {filename}"

    target_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)
    with Session(engine) as session:
        existing = existing_portrait(session, role_code, filename)
    if existing is not None:
        portrait_service.select_portrait(
            engine,
            role_code=role_code,
            portrait_id=existing.id,
            use_tag=use_tag,
            data_dir=data_dir,
            frontend_roles_dir=frontend_roles_dir,
        )
        return False, f"{role_code} {use_tag}: already registered {filename}"

    meta = {
        "migration": "v1_v2_portraits",
        "source": source_label,
        "source_path": str(source),
        "file_size": source.stat().st_size,
    }
    if meta_extra:
        meta.update(meta_extra)
    portrait_service.add_portrait(
        engine,
        role_code=role_code,
        filename=filename,
        use_tag=use_tag,
        style_variant=style_variant,
        prompt_snapshot=prompt_snapshot_for(role_code, use_tag, source_label),
        model="legacy-import",
        size="512x512",
        quality="legacy",
        is_selected=True,
        created_by="migration",
        meta=meta,
    )
    return True, f"{role_code} {use_tag}: registered {filename}"


def migrate(
    *,
    db_path: Path,
    roles_dir: Path,
    roles_v2_dir: Path,
    data_dir: Path,
    frontend_roles_dir: Path,
    role_codes: Iterable[str],
    dry_run: bool = False,
) -> dict:
    engine = create_engine(str(db_path))
    try:
        if not dry_run:
            init_db(engine)
        registered = 0
        skipped = 0
        messages = []
        for role_code in role_codes:
            v1 = roles_dir / f"{role_code}.webp"
            v2 = roles_v2_dir / f"{role_code}.webp"
            if v1.exists():
                changed, msg = register_legacy_portrait(
                    engine,
                    role_code=role_code,
                    source=v1,
                    use_tag="hero",
                    style_variant="bas-relief-v1",
                    source_label="frontend/public/roles",
                    data_dir=data_dir,
                    frontend_roles_dir=frontend_roles_dir,
                    dry_run=dry_run,
                )
                registered += int(changed)
                skipped += int(not changed)
                messages.append(msg)
            elif v2.exists():
                changed, msg = register_legacy_portrait(
                    engine,
                    role_code=role_code,
                    source=v2,
                    use_tag="hero",
                    style_variant="cel-anime-v2",
                    source_label="frontend/public/roles-v2",
                    data_dir=data_dir,
                    frontend_roles_dir=frontend_roles_dir,
                    dry_run=dry_run,
                    meta_extra={"fallback_from": "card_source", "reason": "missing_v1_hero"},
                )
                registered += int(changed)
                skipped += int(not changed)
                messages.append(msg)
            else:
                messages.append(f"{role_code} hero: missing source")

            if v2.exists():
                changed, msg = register_legacy_portrait(
                    engine,
                    role_code=role_code,
                    source=v2,
                    use_tag="card",
                    style_variant="cel-anime-v2",
                    source_label="frontend/public/roles-v2",
                    data_dir=data_dir,
                    frontend_roles_dir=frontend_roles_dir,
                    dry_run=dry_run,
                )
                registered += int(changed)
                skipped += int(not changed)
                messages.append(msg)
            else:
                messages.append(f"{role_code} card: missing source")

        manifest = None
        if not dry_run:
            manifest = portrait_service.rebuild_manifest(
                engine,
                data_dir=data_dir,
                frontend_roles_dir=frontend_roles_dir,
            )
        return {
            "registered": registered,
            "skipped": skipped,
            "messages": messages,
            "manifest": manifest,
        }
    finally:
        engine.dispose()


def main() -> int:
    parser = argparse.ArgumentParser(description="Migrate legacy role portraits into SQLite.")
    parser.add_argument("--db", type=Path, default=BACKEND_DIR / "data" / "werewolf.db")
    parser.add_argument("--roles-dir", type=Path, default=REPO_ROOT / "frontend" / "public" / "roles")
    parser.add_argument("--roles-v2-dir", type=Path, default=REPO_ROOT / "frontend" / "public" / "roles-v2")
    parser.add_argument("--data-dir", type=Path, default=BACKEND_DIR / "data")
    parser.add_argument("--frontend-roles-dir", type=Path, default=REPO_ROOT / "frontend" / "public" / "roles")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    result = migrate(
        db_path=args.db,
        roles_dir=args.roles_dir,
        roles_v2_dir=args.roles_v2_dir,
        data_dir=args.data_dir,
        frontend_roles_dir=args.frontend_roles_dir,
        role_codes=sorted(ROLE_CODE_MAP),
        dry_run=args.dry_run,
    )
    for message in result["messages"]:
        print(message)
    print(f"{'[dry-run] ' if args.dry_run else ''}registered={result['registered']} skipped={result['skipped']}")
    if result.get("manifest"):
        roles = result["manifest"].get("roles", {})
        complete = sum(1 for entry in roles.values() if entry.get("card") and entry.get("hero"))
        print(f"manifest roles={len(roles)} complete_card_hero={complete}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
