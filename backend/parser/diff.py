from __future__ import annotations

from dataclasses import dataclass, field
import time
from typing import Any, Literal

from parser.excalidraw_parser import parse_excalidraw_elements

ContextMode = Literal["incremental", "full", "hybrid"]

_MEANINGFUL_FIELDS = (
    "type",
    "x",
    "y",
    "width",
    "height",
    "angle",
    "text",
    "frameId",
    "containerId",
    "startBinding",
    "endBinding",
    "points",
    "version",
)


@dataclass
class DiffEntry:
    element_id: str
    element_type: str
    label: str
    changes: dict[str, Any] = field(default_factory=dict)


@dataclass
class DiffResult:
    added: list[DiffEntry]
    removed: list[DiffEntry]
    modified: list[DiffEntry]

    def is_empty(self) -> bool:
        return not (self.added or self.removed or self.modified)


@dataclass
class CanvasContext:
    mode: ContextMode
    canvas_description: str
    canvas_diff: str
    diff: DiffResult | None
    emitted_at: float


class CanvasDiffCalculator:
    def compute(
        self,
        previous_elements: dict[str, dict[str, Any]],
        current_elements: dict[str, dict[str, Any]],
    ) -> DiffResult:
        prev = _active_elements(previous_elements)
        curr = _active_elements(current_elements)

        prev_ids = set(prev.keys())
        curr_ids = set(curr.keys())

        added_ids = curr_ids - prev_ids
        removed_ids = prev_ids - curr_ids
        shared_ids = prev_ids & curr_ids

        added = [_to_entry(curr[eid]) for eid in sorted(added_ids)]
        removed = [_to_entry(prev[eid]) for eid in sorted(removed_ids)]
        modified: list[DiffEntry] = []

        for eid in sorted(shared_ids):
            changes = _extract_changes(prev[eid], curr[eid])
            if not changes:
                continue
            modified.append(
                DiffEntry(
                    element_id=eid,
                    element_type=str(curr[eid].get("type", "unknown")),
                    label=_label_for(curr[eid]),
                    changes=changes,
                )
            )

        return DiffResult(added=added, removed=removed, modified=modified)


class CanvasUpdateFormatter:
    """
    Produces LLM-facing canvas context with switchable strategy.
    - incremental: send only natural-language diff
    - full: send full natural-language canvas snapshot
    - hybrid: send diff + periodic full snapshot refresh
    """

    def __init__(
        self,
        mode: ContextMode = "hybrid",
        debounce_seconds: float = 2.0,
        full_refresh_every: int = 6,
    ) -> None:
        self.mode = mode
        self.debounce_seconds = debounce_seconds
        self.full_refresh_every = full_refresh_every
        self._last_emit_ts = 0.0
        self._emitted_diff_count = 0
        self._diff_calculator = CanvasDiffCalculator()

    def set_mode(self, mode: ContextMode) -> None:
        self.mode = mode

    def build_context(
        self,
        previous_elements: dict[str, dict[str, Any]],
        current_elements: dict[str, dict[str, Any]],
        now: float | None = None,
    ) -> CanvasContext | None:
        current_ts = now if now is not None else time.monotonic()
        if current_ts - self._last_emit_ts < self.debounce_seconds:
            return None

        diff = self._diff_calculator.compute(previous_elements, current_elements)
        if diff.is_empty():
            return None

        self._last_emit_ts = current_ts
        self._emitted_diff_count += 1

        current_list = list(_active_elements(current_elements).values())
        full_description = parse_excalidraw_elements(current_list)
        diff_description = _diff_to_natural_language(diff)

        if self.mode == "incremental":
            return CanvasContext(
                mode=self.mode,
                canvas_description="",
                canvas_diff=diff_description,
                diff=diff,
                emitted_at=current_ts,
            )

        if self.mode == "full":
            return CanvasContext(
                mode=self.mode,
                canvas_description=full_description,
                canvas_diff="",
                diff=diff,
                emitted_at=current_ts,
            )

        should_refresh = self._emitted_diff_count % self.full_refresh_every == 0
        return CanvasContext(
            mode=self.mode,
            canvas_description=full_description if should_refresh else "",
            canvas_diff=diff_description,
            diff=diff,
            emitted_at=current_ts,
        )


def _active_elements(elements: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {
        element_id: element
        for element_id, element in elements.items()
        if not element.get("isDeleted")
    }


def _extract_changes(
    previous: dict[str, Any],
    current: dict[str, Any],
) -> dict[str, Any]:
    changes: dict[str, Any] = {}
    for field in _MEANINGFUL_FIELDS:
        prev_value = previous.get(field)
        curr_value = current.get(field)
        if prev_value != curr_value:
            changes[field] = {"before": prev_value, "after": curr_value}
    return changes


def _to_entry(element: dict[str, Any]) -> DiffEntry:
    return DiffEntry(
        element_id=str(element.get("id", "unknown")),
        element_type=str(element.get("type", "unknown")),
        label=_label_for(element),
    )


def _label_for(element: dict[str, Any]) -> str:
    text = (element.get("text") or "").strip()
    if text:
        return text
    element_type = str(element.get("type", "component"))
    element_id = str(element.get("id", "unknown"))
    short_id = element_id[:6] if element_id != "unknown" else "unknown"
    return f"Unnamed {element_type} ({short_id})"


def _diff_to_natural_language(diff: DiffResult) -> str:
    parts: list[str] = []

    if diff.added:
        labels = ", ".join(entry.label for entry in diff.added)
        parts.append(f"Added: {labels}.")

    if diff.removed:
        labels = ", ".join(entry.label for entry in diff.removed)
        parts.append(f"Removed: {labels}.")

    if diff.modified:
        modified_parts = []
        for entry in diff.modified:
            changed_fields = ", ".join(sorted(entry.changes.keys()))
            modified_parts.append(f'{entry.label} ({changed_fields})')
        parts.append("Modified: " + "; ".join(modified_parts) + ".")

    return " ".join(parts).strip()
