"""Seat controller state for in-game AI takeover."""

from enum import Enum


class Controller(str, Enum):
    AI = "ai"
    HUMAN_ORIGINAL = "human"
    HUMAN_TAKEOVER = "takeover"
    OBSERVER_DEAD = "observer_dead"
