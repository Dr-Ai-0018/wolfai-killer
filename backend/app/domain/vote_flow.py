"""
白天投票阶段流程编排辅助。
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from app.domain.cancellation import resumable_sleep, wait_if_paused_or_ended
from app.domain.catalog import Role
from app.domain.lovers import forbidden_lover_vote_targets
from app.domain.vote import (
    apply_vote_rights,
    build_abstained_vote_log,
    build_cast_vote_log,
    build_human_vote_options,
    build_scapegoat_tie_log,
    build_skipped_vote_log,
    build_valid_vote_targets,
    build_vote_eliminate_log,
    build_vote_result_log,
    build_vote_tie_log,
    record_vote_choice,
    resolve_vote_round,
)
from app.domain.action_pipeline import validate_automatic_payload
from app.domain.day import resolve_human_speech
from app.domain.day_ai import SpeechGeneration


async def collect_vote_round(engine: Any, candidates_override: Optional[List[int]] = None) -> Tuple[Dict[int, int], Dict[int, int]]:
    candidates = candidates_override or engine.get_alive_seats()
    votes: Dict[int, int] = {}
    last_voter_by_target: Dict[int, int] = {}

    apply_vote_rights(
        engine.players,
        engine.get_alive_seats(),
        engine.restricted_voters_next_day,
    )
    if engine.restricted_voters_next_day is not None:
        engine.restricted_voters_next_day = None

    for seat in sorted(engine.get_alive_seats()):
        await wait_if_paused_or_ended(engine)
        player = engine.players[seat]
        if not player.can_vote:
            payload = build_skipped_vote_log(seat)
            engine.add_log(payload["type"], payload["content"], seat=payload["seat"], meta=payload["meta"])
            await engine.emit_state()
            await resumable_sleep(engine, 0.3)
            continue

        valid_targets = build_valid_vote_targets(
            candidates,
            seat,
            forbidden_lover_vote_targets(
                player,
                engine.players,
                getattr(engine, "config", {}),
            ),
        )
        if player.is_human:
            response = await engine.wait_for_human(seat, "vote", build_human_vote_options(valid_targets, votes))
            target = response.get("target") if response else None
        else:
            engine.current_vote_candidates = list(valid_targets)
            try:
                generated_target = await engine.generate_ai_vote(player, valid_targets, votes)
                if generated_target is None:
                    target = None
                    payload = build_abstained_vote_log(seat)
                    engine.add_log(payload["type"], payload["content"], seat=payload["seat"], meta=payload["meta"])
                    await engine.emit_state()
                else:
                    validation = validate_automatic_payload(engine, seat, "vote", {"target": generated_target})
                    target = validation.payload.get("target") if validation else None
            finally:
                engine.current_vote_candidates = None

        if target and target in valid_targets:
            await wait_if_paused_or_ended(engine)
            record_vote_choice(votes, last_voter_by_target, seat, target)
            payload = build_cast_vote_log(seat, target)
            engine.add_log(payload["type"], payload["content"], seat=payload["seat"], meta=payload["meta"])
            await engine.emit_state()
            await resumable_sleep(engine, 0.3)

    return votes, last_voter_by_target


async def resolve_vote_outcome(engine: Any, votes: Dict[int, int], last_voter_by_target: Dict[int, int]) -> None:
    await wait_if_paused_or_ended(engine)
    resolution = resolve_vote_round(votes)
    if not resolution:
        return

    if not resolution.is_tie:
        eliminated = resolution.eliminated_seat
        assert eliminated is not None
        was_human = engine.players[eliminated].is_human
        eliminated_chain = await engine.eliminate_player(
            eliminated,
            "vote",
            context={"last_voter": last_voter_by_target.get(eliminated)},
        )
        if eliminated_chain:
            payload = build_vote_eliminate_log(resolution, eliminated_chain)
        else:
            payload = build_vote_result_log(resolution)
        engine.add_log(payload["type"], payload["content"], meta=payload["meta"])
        if eliminated in eliminated_chain:
            await run_voted_last_words(engine, eliminated, was_human)
        return

    tie_resolution = engine.get_rule("vote.tie_resolution", "scapegoat_or_skip") if hasattr(engine, "get_rule") else "scapegoat_or_skip"
    if tie_resolution == "revote":
        max_rounds = int(engine.get_rule("vote.revote_max_rounds", 2)) if hasattr(engine, "get_rule") else 2
        current_resolution = resolution
        for _ in range(max_rounds):
            revote_votes, revote_last_voter = await collect_vote_round(engine, list(current_resolution.top_targets))
            revote_resolution = resolve_vote_round(revote_votes)
            if not revote_resolution:
                break
            if not revote_resolution.is_tie:
                eliminated = revote_resolution.eliminated_seat
                assert eliminated is not None
                was_human = engine.players[eliminated].is_human
                eliminated_chain = await engine.eliminate_player(
                    eliminated,
                    "vote",
                    context={"last_voter": revote_last_voter.get(eliminated), "revote": True},
                )
                payload = build_vote_eliminate_log(revote_resolution, eliminated_chain) if eliminated_chain else build_vote_result_log(revote_resolution)
                engine.add_log(payload["type"], payload["content"], meta=payload["meta"])
                if eliminated in eliminated_chain:
                    await run_voted_last_words(engine, eliminated, was_human)
                return
            current_resolution = revote_resolution
        payload = build_vote_tie_log(current_resolution)
        engine.add_log(payload["type"], payload["content"], meta=payload["meta"])
        return

    scapegoat = engine.get_player_by_role(Role.SCAPEGOAT)
    if scapegoat:
        scapegoat_seat = scapegoat.seat
        was_human = scapegoat.is_human
        eliminated_chain = await engine.eliminate_player(
            scapegoat_seat,
            "scapegoat",
            allow_hunter=False,
            context={"tie_targets": list(resolution.top_targets)},
        )
        await engine.scapegoat_choose_voters(scapegoat_seat, was_human=was_human)
        payload = build_scapegoat_tie_log(resolution, scapegoat_seat, eliminated_chain)
    else:
        payload = build_vote_tie_log(resolution)
    engine.add_log(payload["type"], payload["content"], meta=payload["meta"])
    if scapegoat and scapegoat_seat in eliminated_chain:
        await run_voted_last_words(engine, scapegoat_seat, was_human, cause="scapegoat")


async def run_voted_last_words(engine: Any, seat: int, was_human: bool, *, cause: str = "vote") -> None:
    """The directly voted player speaks once after death skills, before night."""
    await wait_if_paused_or_ended(engine)
    if getattr(engine, "angel_victory_seat", None) == seat:
        return
    if was_human:
        response = await engine.wait_for_human(
            seat, "last_words", {
                "message": "你因平票替死，请留下遗言" if cause == "scapegoat" else "你被公投出局，请留下遗言",
                "timeout": 60,
            }, timeout=60,
        )
        content = resolve_human_speech(response) if response else "（未留遗言）"
        generation_meta = {"speaker_kind": "human"}
    else:
        generated = await engine.generate_ai_last_words(engine.players[seat])
        if isinstance(generated, SpeechGeneration):
            content = generated.content
            generation_meta = generated.to_log_meta()
        else:
            content = str(generated)
            generation_meta = {"speaker_kind": "ai"}
        validation = validate_automatic_payload(engine, seat, "last_words", {"content": content})
        content = validation.payload.get("content") if validation else "（未留遗言）"
    engine.add_log("last_words", content, seat=seat, meta={"cause": cause, **generation_meta})
    await engine.emit_state()
