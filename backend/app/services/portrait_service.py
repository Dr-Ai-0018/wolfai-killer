"""Role portrait persistence, manifest, and generation jobs."""

from __future__ import annotations

import hashlib
import os
import shutil
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Dict, Iterable, Optional

import sqlalchemy as sa
from sqlalchemy.engine import Engine
from sqlmodel import Session, select

from app.domain.catalog import ROLE_CODE_MAP
from app.services import portrait_generator, task_runner
from app.services.portrait_prompts import build_role_prompt, get_portrait_style
from app.storage.models import RolePortrait, RolePortraitJob


BACKEND_DIR = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND_DIR.parent
DEFAULT_DATA_DIR = BACKEND_DIR / "data"
DEFAULT_FRONTEND_ROLES_DIR = REPO_ROOT / "frontend" / "public" / "roles"
USE_TAGS = {"card", "hero", "seat"}
JOB_STATUSES = {"pending", "running", "done", "failed", "cancelled"}


def utc_now() -> datetime:
    return datetime.now(UTC)


def isoformat(value: Optional[datetime]) -> Optional[str]:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    value = value.astimezone(UTC)
    return value.isoformat().replace("+00:00", "Z")


def validate_role_code(role_code: str) -> str:
    code = str(role_code or "").strip()
    if code not in ROLE_CODE_MAP:
        raise KeyError(code)
    return code


def validate_use_tag(use_tag: str) -> str:
    tag = str(use_tag or "").strip()
    if tag not in USE_TAGS:
        raise ValueError(f"use_tag 只能是: {', '.join(sorted(USE_TAGS))}")
    return tag


def portrait_dir(data_dir: Path, role_code: str) -> Path:
    return data_dir / "portraits" / role_code


def portrait_path(data_dir: Path, portrait: RolePortrait) -> Path:
    return portrait_dir(data_dir, portrait.role_code) / portrait.filename


def serialize_portrait(portrait: RolePortrait) -> Dict[str, Any]:
    return {
        "id": portrait.id,
        "role_code": portrait.role_code,
        "filename": portrait.filename,
        "use_tag": portrait.use_tag,
        "style_variant": portrait.style_variant,
        "prompt_hash": portrait.prompt_hash,
        "prompt_snapshot": portrait.prompt_snapshot,
        "model": portrait.model,
        "size": portrait.size,
        "quality": portrait.quality,
        "generated_at": isoformat(portrait.generated_at),
        "is_selected": portrait.is_selected,
        "created_by": portrait.created_by,
        "meta": portrait.meta or {},
    }


def serialize_job(job: RolePortraitJob, result: Optional[RolePortrait] = None) -> Dict[str, Any]:
    return {
        "id": job.id,
        "role_code": job.role_code,
        "style_variant": job.style_variant,
        "prompt_snapshot": job.prompt_snapshot,
        "model": job.model,
        "size": job.size,
        "quality": job.quality,
        "status": job.status,
        "started_at": isoformat(job.started_at),
        "finished_at": isoformat(job.finished_at),
        "result_portrait_id": job.result_portrait_id,
        "result_portrait": serialize_portrait(result) if result is not None else None,
        "error": job.error,
        "created_by": job.created_by,
        "created_at": isoformat(job.created_at),
    }


def list_role_portraits(engine: Engine, role_code: str) -> Dict[str, Any]:
    code = validate_role_code(role_code)
    with Session(engine) as session:
        rows = session.exec(
            select(RolePortrait)
            .where(RolePortrait.role_code == code)
            .order_by(RolePortrait.generated_at.desc(), RolePortrait.id.desc())
        ).all()
    selected = {tag: None for tag in sorted(USE_TAGS)}
    candidates = []
    for portrait in rows:
        payload = serialize_portrait(portrait)
        if portrait.is_selected and portrait.use_tag in selected:
            selected[portrait.use_tag] = payload
        else:
            candidates.append(payload)
    return {"role_code": code, "selected": selected, "candidates": candidates}


def _copy_selected_portrait(
    data_dir: Path,
    frontend_roles_dir: Path,
    portrait: RolePortrait,
) -> Optional[str]:
    if not portrait.use_tag:
        return None
    source = portrait_path(data_dir, portrait)
    if not source.exists():
        return None
    suffix = source.suffix or ".webp"
    filename = f"{portrait.role_code}-{portrait.use_tag}-{portrait.prompt_hash[:8]}{suffix}"
    frontend_roles_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, frontend_roles_dir / filename)
    return filename


def build_manifest_payload(
    engine: Engine,
    *,
    data_dir: Path = DEFAULT_DATA_DIR,
    frontend_roles_dir: Path = DEFAULT_FRONTEND_ROLES_DIR,
) -> Dict[str, Any]:
    with Session(engine) as session:
        selected = session.exec(
            select(RolePortrait)
            .where(RolePortrait.is_selected.is_(True))
            .where(RolePortrait.use_tag.isnot(None))
            .order_by(RolePortrait.role_code.asc(), RolePortrait.use_tag.asc())
        ).all()
    roles: Dict[str, Dict[str, str]] = {}
    for portrait in selected:
        if portrait.use_tag not in USE_TAGS:
            continue
        filename = _copy_selected_portrait(data_dir, frontend_roles_dir, portrait)
        if not filename:
            continue
        roles.setdefault(portrait.role_code, {})[portrait.use_tag] = filename
    return {"generated_at": isoformat(utc_now()), "roles": roles}


def rebuild_manifest(
    engine: Engine,
    *,
    data_dir: Path = DEFAULT_DATA_DIR,
    frontend_roles_dir: Path = DEFAULT_FRONTEND_ROLES_DIR,
) -> Dict[str, Any]:
    manifest = build_manifest_payload(engine, data_dir=data_dir, frontend_roles_dir=frontend_roles_dir)
    frontend_roles_dir.mkdir(parents=True, exist_ok=True)
    import json

    (frontend_roles_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return manifest


def read_manifest(
    engine: Engine,
    *,
    data_dir: Path = DEFAULT_DATA_DIR,
    frontend_roles_dir: Path = DEFAULT_FRONTEND_ROLES_DIR,
) -> Dict[str, Any]:
    manifest_path = frontend_roles_dir / "manifest.json"
    if manifest_path.exists():
        import json

        return json.loads(manifest_path.read_text(encoding="utf-8"))
    return rebuild_manifest(engine, data_dir=data_dir, frontend_roles_dir=frontend_roles_dir)


def add_portrait(
    engine: Engine,
    *,
    role_code: str,
    filename: str,
    use_tag: Optional[str],
    style_variant: str,
    prompt_snapshot: str,
    model: str,
    size: str,
    quality: str,
    is_selected: bool = False,
    created_by: Optional[str] = None,
    meta: Optional[Dict[str, Any]] = None,
) -> RolePortrait:
    code = validate_role_code(role_code)
    if use_tag is not None:
        use_tag = validate_use_tag(use_tag)
    prompt_hash = hashlib.sha1(prompt_snapshot.encode("utf-8")).hexdigest()
    with Session(engine) as session:
        if is_selected and use_tag:
            for current in session.exec(
                select(RolePortrait)
                .where(RolePortrait.role_code == code)
                .where(RolePortrait.use_tag == use_tag)
                .where(RolePortrait.is_selected.is_(True))
            ).all():
                current.is_selected = False
            session.flush()
        portrait = RolePortrait(
            role_code=code,
            filename=filename,
            use_tag=use_tag,
            style_variant=style_variant,
            prompt_hash=prompt_hash,
            prompt_snapshot=prompt_snapshot,
            model=model,
            size=size,
            quality=quality,
            generated_at=utc_now(),
            is_selected=is_selected,
            created_by=created_by,
            meta=meta or {},
        )
        session.add(portrait)
        session.commit()
        session.refresh(portrait)
        return portrait


def select_portrait(
    engine: Engine,
    *,
    role_code: str,
    portrait_id: int,
    use_tag: str,
    data_dir: Path = DEFAULT_DATA_DIR,
    frontend_roles_dir: Path = DEFAULT_FRONTEND_ROLES_DIR,
) -> Dict[str, Any]:
    code = validate_role_code(role_code)
    tag = validate_use_tag(use_tag)
    with Session(engine) as session:
        target = session.get(RolePortrait, portrait_id)
        if target is None or target.role_code != code:
            raise KeyError(portrait_id)
        for current in session.exec(
            select(RolePortrait)
            .where(RolePortrait.role_code == code)
            .where(RolePortrait.use_tag == tag)
            .where(RolePortrait.is_selected.is_(True))
        ).all():
            current.is_selected = False
        session.flush()
        target.use_tag = tag
        target.is_selected = True
        session.add(target)
        session.commit()
        session.refresh(target)
        payload = serialize_portrait(target)
    manifest = rebuild_manifest(engine, data_dir=data_dir, frontend_roles_dir=frontend_roles_dir)
    return {"portrait": payload, "manifest_updated_at": manifest["generated_at"]}


def delete_portrait(
    engine: Engine,
    *,
    role_code: str,
    portrait_id: int,
    confirm_selected: bool = False,
    data_dir: Path = DEFAULT_DATA_DIR,
    frontend_roles_dir: Path = DEFAULT_FRONTEND_ROLES_DIR,
) -> Dict[str, Any]:
    code = validate_role_code(role_code)
    with Session(engine) as session:
        target = session.get(RolePortrait, portrait_id)
        if target is None or target.role_code != code:
            raise KeyError(portrait_id)
        if target.is_selected and not confirm_selected:
            raise PermissionError("删除定妆图需要 confirm_selected=true")
        payload = serialize_portrait(target)
        source = portrait_path(data_dir, target)
        session.delete(target)
        session.commit()
    if source.exists():
        source.unlink()
    manifest = rebuild_manifest(engine, data_dir=data_dir, frontend_roles_dir=frontend_roles_dir)
    return {"deleted": payload, "manifest_updated_at": manifest["generated_at"]}


def _image_config() -> Dict[str, str]:
    return {
        "api_url": os.getenv("WEREWOLF_IMAGE_API_URL", ""),
        "api_key": os.getenv("WEREWOLF_IMAGE_API_KEY", ""),
        "model": os.getenv("WEREWOLF_IMAGE_MODEL", "gpt-5.4"),
        "tool_model": os.getenv("WEREWOLF_IMAGE_TOOL_MODEL", "gpt-image-2"),
    }


def _candidate_filename(target_use_tag: Optional[str], style_variant: str, prompt_hash: str) -> str:
    tag = target_use_tag if target_use_tag in USE_TAGS else "pool"
    stamp = datetime.now(UTC).strftime("%Y%m%d")
    return f"{tag}-{style_variant}-{stamp}-{prompt_hash[:8]}.webp"


async def submit_generation_job(
    engine: Engine,
    *,
    role_code: str,
    style_variant: str,
    size: Optional[str] = None,
    quality: Optional[str] = None,
    subject_override: Optional[str] = None,
    target_use_tag: Optional[str] = None,
    created_by: Optional[str] = None,
    data_dir: Path = DEFAULT_DATA_DIR,
) -> Dict[str, Any]:
    code = validate_role_code(role_code)
    if target_use_tag is not None:
        validate_use_tag(target_use_tag)
    style = get_portrait_style(style_variant)
    final_size = size or str(style.get("default_size") or "1024x1024")
    final_quality = quality or str(style.get("default_quality") or "medium")
    prompt_snapshot = build_role_prompt(code, style_variant, subject_override=subject_override)
    job_id = str(uuid.uuid4())
    config = _image_config()
    with Session(engine) as session:
        job = RolePortraitJob(
            id=job_id,
            role_code=code,
            style_variant=style_variant,
            prompt_snapshot=prompt_snapshot,
            model=config["model"],
            size=final_size,
            quality=final_quality,
            status="pending",
            created_by=created_by,
            created_at=utc_now(),
        )
        session.add(job)
        session.commit()
    task_runner.submit(
        f"portrait:{job_id}",
        _run_generation_job(engine, job_id=job_id, target_use_tag=target_use_tag, data_dir=data_dir),
    )
    return {"job_id": job_id, "status": "pending"}


async def _run_generation_job(
    engine: Engine,
    *,
    job_id: str,
    target_use_tag: Optional[str],
    data_dir: Path = DEFAULT_DATA_DIR,
) -> None:
    config = _image_config()
    with Session(engine) as session:
        job = session.get(RolePortraitJob, job_id)
        if job is None or job.status == "cancelled":
            return
        job.status = "running"
        job.started_at = utc_now()
        session.add(job)
        session.commit()
        prompt_hash = hashlib.sha1(job.prompt_snapshot.encode("utf-8")).hexdigest()
        filename = _candidate_filename(target_use_tag, job.style_variant, prompt_hash)
        out_path = portrait_dir(data_dir, job.role_code) / filename
        role_code = job.role_code
        prompt_snapshot = job.prompt_snapshot
        model = job.model or config["model"]
        size = job.size or "1024x1024"
        quality = job.quality or "medium"
        style_variant = job.style_variant
        created_by = job.created_by
    try:
        meta = await portrait_generator.generate_one_image(
            prompt=prompt_snapshot,
            model=model,
            size=size,
            quality=quality,
            image_tool_model=config["tool_model"],
            api_url=config["api_url"],
            api_key=config["api_key"],
            out_path=out_path,
        )
        portrait = add_portrait(
            engine,
            role_code=role_code,
            filename=filename,
            use_tag=target_use_tag,
            style_variant=style_variant,
            prompt_snapshot=prompt_snapshot,
            model=model,
            size=size,
            quality=quality,
            is_selected=False,
            created_by=created_by,
            meta=meta,
        )
        with Session(engine) as session:
            job = session.get(RolePortraitJob, job_id)
            if job is None:
                return
            job.status = "done"
            job.finished_at = utc_now()
            job.result_portrait_id = portrait.id
            session.add(job)
            session.commit()
    except Exception as exc:
        with Session(engine) as session:
            job = session.get(RolePortraitJob, job_id)
            if job is None:
                return
            job.status = "failed"
            job.finished_at = utc_now()
            job.error = f"{type(exc).__name__}: {exc}"
            session.add(job)
            session.commit()


def get_job(engine: Engine, job_id: str) -> Dict[str, Any]:
    with Session(engine) as session:
        job = session.get(RolePortraitJob, job_id)
        if job is None:
            raise KeyError(job_id)
        result = session.get(RolePortrait, job.result_portrait_id) if job.result_portrait_id else None
        return serialize_job(job, result)


def list_jobs(
    engine: Engine,
    *,
    status: Optional[str] = None,
    role_code: Optional[str] = None,
    limit: int = 20,
    offset: int = 0,
) -> Dict[str, Any]:
    limit = max(1, min(int(limit or 20), 100))
    offset = max(0, int(offset or 0))
    query = select(RolePortraitJob)
    if status:
        if status not in JOB_STATUSES:
            raise ValueError(f"status 只能是: {', '.join(sorted(JOB_STATUSES))}")
        query = query.where(RolePortraitJob.status == status)
    if role_code:
        query = query.where(RolePortraitJob.role_code == validate_role_code(role_code))
    query = query.order_by(RolePortraitJob.created_at.desc()).offset(offset).limit(limit)
    with Session(engine) as session:
        jobs = session.exec(query).all()
        payload = []
        for job in jobs:
            result = session.get(RolePortrait, job.result_portrait_id) if job.result_portrait_id else None
            payload.append(serialize_job(job, result))
    return {"jobs": payload, "limit": limit, "offset": offset}


def cancel_job(engine: Engine, job_id: str) -> Dict[str, Any]:
    with Session(engine) as session:
        job = session.get(RolePortraitJob, job_id)
        if job is None:
            raise KeyError(job_id)
        if job.status != "pending":
            raise ValueError("只允许取消 pending 状态的任务")
        job.status = "cancelled"
        job.finished_at = utc_now()
        session.add(job)
        session.commit()
        session.refresh(job)
        return serialize_job(job)
