from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Iterable

from core.models import InterviewState


"""
Lightweight InterviewStateMachine implementation.

Implements the minimal contract required by the spec:
- current_state: InterviewState
- can_transition(to_state) -> bool
- transition(to_state) -> None
- get_system_prompt() -> str
- get_rubric_weights() -> dict
- is_terminal() -> bool

Keep this intentionally small and deterministic. Add more
complexity (conditions/guards) later as needed.
"""


DEFAULT_TRANSITION_ORDER: list[InterviewState] = [
	InterviewState.IDLE,
	InterviewState.INTRO,
	InterviewState.PROBLEM_STATEMENT,
	InterviewState.CLARIFICATION,
	InterviewState.HIGH_LEVEL_DESIGN,
	InterviewState.DEEP_DIVE,
	InterviewState.TRADEOFFS,
	InterviewState.WRAP_UP,
	InterviewState.COMPLETE,
]


RUBRIC_WEIGHTS: Dict[InterviewState, Dict[str, float]] = {
	InterviewState.CLARIFICATION: {"requirements_gathering": 1.0},
	InterviewState.HIGH_LEVEL_DESIGN: {"component_identification": 0.8, "api_design": 0.2},
	InterviewState.DEEP_DIVE: {"technical_depth": 0.7, "tradeoffs": 0.3},
	InterviewState.TRADEOFFS: {"scalability": 0.4, "latency": 0.3, "storage": 0.3},
}


@dataclass
class InterviewStateMachine:
	"""Simple deterministic state machine for interview flow."""

	current_state: InterviewState = InterviewState.IDLE

	def _allowed_transitions(self) -> Dict[InterviewState, Iterable[InterviewState]]:
		# By default allow forward progression along DEFAULT_TRANSITION_ORDER
		mapping: Dict[InterviewState, Iterable[InterviewState]] = {}
		for i, st in enumerate(DEFAULT_TRANSITION_ORDER):
			if i + 1 < len(DEFAULT_TRANSITION_ORDER):
				mapping[st] = (DEFAULT_TRANSITION_ORDER[i + 1],)
			else:
				mapping[st] = ()
		# Allow a small set of lateral/back transitions where reasonable
		mapping[InterviewState.CLARIFICATION] = (
			InterviewState.HIGH_LEVEL_DESIGN,
			InterviewState.CLARIFICATION,
		)
		mapping[InterviewState.HIGH_LEVEL_DESIGN] = (
			InterviewState.DEEP_DIVE,
			InterviewState.TRADEOFFS,
			InterviewState.HIGH_LEVEL_DESIGN,
		)
		mapping[InterviewState.DEEP_DIVE] = (
			InterviewState.TRADEOFFS,
			InterviewState.DEEP_DIVE,
		)
		mapping[InterviewState.TRADEOFFS] = (
			InterviewState.WRAP_UP,
			InterviewState.TRADEOFFS,
		)
		return mapping

	def can_transition(self, to_state: InterviewState) -> bool:
		"""Return True if a transition to `to_state` is allowed from current_state."""
		allowed = self._allowed_transitions().get(self.current_state, ())
		return to_state in allowed

	def transition(self, to_state: InterviewState) -> None:
		"""Transition to `to_state` if allowed, else raise ValueError."""
		if to_state == self.current_state:
			return
		if not self.can_transition(to_state):
			raise ValueError(f"cannot transition from {self.current_state} to {to_state}")
		self.current_state = to_state

	def get_system_prompt(self) -> str:
		"""Return a concise state-aware system prompt fragment for the LLM.

		This is intentionally minimal; the orchestrator will prepend the full
		interviewer prompt template from `prompts/interviewer_base.txt`.
		"""
		focus_map = {
			InterviewState.IDLE: "Start the interview with a brief greeting and state the problem.",
			InterviewState.INTRO: "Introduce the session and invite the candidate to start.",
			InterviewState.PROBLEM_STATEMENT: "Read the problem statement and ensure candidate understands scope.",
			InterviewState.CLARIFICATION: "Ask clarifying questions about requirements.",
			InterviewState.HIGH_LEVEL_DESIGN: "Ask for a high-level architecture and component list.",
			InterviewState.DEEP_DIVE: "Probe a component deeply (data model, consistency, scaling).",
			InterviewState.TRADEOFFS: "Ask about tradeoffs, bottlenecks and alternatives.",
			InterviewState.WRAP_UP: "Summarize strengths and areas to improve; prepare for final score.",
			InterviewState.COMPLETE: "Close the interview and instruct to generate a scorecard.",
		}
		return focus_map.get(self.current_state, "Proceed with the interview.")

	def get_rubric_weights(self) -> Dict[str, float]:
		"""Return rubric weights for the current state (if defined)."""
		return RUBRIC_WEIGHTS.get(self.current_state, {})

	def is_terminal(self) -> bool:
		return self.current_state == InterviewState.COMPLETE

