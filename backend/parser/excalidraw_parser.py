from __future__ import annotations

from dataclasses import dataclass
from typing import Any


COMPONENT_TYPES = {"rectangle", "ellipse", "diamond"}
CONNECTION_TYPES = {"arrow", "line"}


@dataclass
class _Bounds:
    min_x: float
    min_y: float
    max_x: float
    max_y: float

    @property
    def width(self) -> float:
        return self.max_x - self.min_x

    @property
    def height(self) -> float:
        return self.max_y - self.min_y


def parse_excalidraw_elements(elements: list[dict[str, Any]]) -> str:
    """
    Convert Excalidraw elements into a plain-English description.
    """
    if not elements:
        return "Canvas is empty."

    active_elements = [e for e in elements if not e.get("isDeleted")]
    if not active_elements:
        return "Canvas is empty."

    element_by_id = {e.get("id"): e for e in active_elements if e.get("id")}

    text_by_container: dict[str, str] = {}
    free_texts: list[str] = []
    for el in active_elements:
        if el.get("type") != "text":
            continue
        text = (el.get("text") or "").strip()
        if not text:
            continue
        container_id = el.get("containerId")
        if container_id:
            text_by_container[container_id] = text
        else:
            free_texts.append(text)

    global_bounds = _compute_global_bounds(active_elements)
    position_for = _position_resolver(global_bounds)

    components = []
    for el in active_elements:
        if el.get("type") not in COMPONENT_TYPES:
            continue
        label = _label_for_element(el, text_by_container)
        pos = position_for(el)
        components.append(
            {
                "type": _pretty_type(el.get("type")),
                "label": label,
                "pos": pos,
                "id": el.get("id"),
            }
        )

    connections = []
    for el in active_elements:
        if el.get("type") not in CONNECTION_TYPES:
            continue
        start_id = (el.get("startBinding") or {}).get("elementId")
        end_id = (el.get("endBinding") or {}).get("elementId")
        start_label = _label_for_id(start_id, element_by_id, text_by_container)
        end_label = _label_for_id(end_id, element_by_id, text_by_container)
        conn_label = text_by_container.get(el.get("id"))
        connections.append(
            {
                "type": el.get("type"),
                "start": start_label,
                "end": end_label,
                "label": conn_label,
            }
        )

    frames = []
    frame_elements = [e for e in active_elements if e.get("type") == "frame"]
    for frame in frame_elements:
        frame_id = frame.get("id")
        if not frame_id:
            continue
        frame_label = (
            text_by_container.get(frame_id)
            or (frame.get("name") or "").strip()
            or f"Frame {frame_id[:6]}"
        )
        member_labels = []
        for el in active_elements:
            if el.get("frameId") != frame_id:
                continue
            if el.get("type") not in COMPONENT_TYPES:
                continue
            member_labels.append(_label_for_element(el, text_by_container))
        frames.append({"label": frame_label, "members": member_labels})

    annotations = _collect_annotations(free_texts, text_by_container)

    return _render_description(components, connections, frames, annotations)


def _compute_global_bounds(elements: list[dict[str, Any]]) -> _Bounds:
    min_x = float("inf")
    min_y = float("inf")
    max_x = float("-inf")
    max_y = float("-inf")

    for el in elements:
        bounds = _element_bounds(el)
        if bounds is None:
            continue
        min_x = min(min_x, bounds.min_x)
        min_y = min(min_y, bounds.min_y)
        max_x = max(max_x, bounds.max_x)
        max_y = max(max_y, bounds.max_y)

    if min_x == float("inf"):
        return _Bounds(0.0, 0.0, 1.0, 1.0)

    if min_x == max_x:
        max_x = min_x + 1.0
    if min_y == max_y:
        max_y = min_y + 1.0

    return _Bounds(min_x, min_y, max_x, max_y)


def _element_bounds(el: dict[str, Any]) -> _Bounds | None:
    x = el.get("x")
    y = el.get("y")
    if x is None or y is None:
        return None

    points = el.get("points")
    if isinstance(points, list) and points:
        xs = [x + p[0] for p in points if isinstance(p, (list, tuple)) and len(p) >= 2]
        ys = [y + p[1] for p in points if isinstance(p, (list, tuple)) and len(p) >= 2]
        if xs and ys:
            return _Bounds(min(xs), min(ys), max(xs), max(ys))

    width = el.get("width")
    height = el.get("height")
    if width is None or height is None:
        return None

    return _Bounds(float(x), float(y), float(x) + float(width), float(y) + float(height))


def _position_resolver(bounds: _Bounds):
    col_width = bounds.width / 3.0
    row_height = bounds.height / 3.0

    def resolve(el: dict[str, Any]) -> str:
        el_bounds = _element_bounds(el)
        if el_bounds is None:
            return "center area"
        cx = (el_bounds.min_x + el_bounds.max_x) / 2.0
        cy = (el_bounds.min_y + el_bounds.max_y) / 2.0

        col = int((cx - bounds.min_x) / col_width) if col_width else 1
        row = int((cy - bounds.min_y) / row_height) if row_height else 1
        col = max(0, min(2, col))
        row = max(0, min(2, row))

        row_labels = ["top", "center", "bottom"]
        col_labels = ["left", "center", "right"]
        return f"{row_labels[row]}-{col_labels[col]} area"

    return resolve


def _pretty_type(el_type: str | None) -> str:
    if not el_type:
        return "Component"
    return el_type.capitalize()


def _label_for_element(el: dict[str, Any], text_by_container: dict[str, str]) -> str:
    el_id = el.get("id")
    label = text_by_container.get(el_id) if el_id else None
    if not label:
        label = (el.get("label") or "").strip() or (el.get("name") or "").strip()
    if label:
        return label
    return f"Unnamed {_pretty_type(el.get('type'))}"


def _label_for_id(
    el_id: str | None,
    element_by_id: dict[str, dict[str, Any]],
    text_by_container: dict[str, str],
) -> str:
    if not el_id:
        return "Unknown"
    el = element_by_id.get(el_id)
    if not el:
        return "Unknown"
    return _label_for_element(el, text_by_container)


def _collect_annotations(
    free_texts: list[str],
    text_by_container: dict[str, str],
) -> list[str]:
    used_texts = set(text_by_container.values())
    return [text for text in free_texts if text not in used_texts]


def _render_description(
    components: list[dict[str, Any]],
    connections: list[dict[str, Any]],
    frames: list[dict[str, Any]],
    annotations: list[str],
) -> str:
    lines: list[str] = []

    lines.append(f"Canvas contains {len(components)} components:")
    if components:
        for comp in components:
            lines.append(
                f'- {comp["type"]} "{comp["label"]}" ({comp["pos"]})'
            )
    else:
        lines.append("- None")

    if connections:
        lines.append("")
        lines.append("Connections:")
        for conn in connections:
            if conn["type"] == "line":
                connector = "—"
                conn_type = "line"
            else:
                connector = "→"
                conn_type = "arrow"
            detail = f'"{conn["start"]}" {connector} "{conn["end"]}" ({conn_type}'
            if conn.get("label"):
                detail += f', labeled "{conn["label"]}"'
            detail += ")"
            lines.append(f"- {detail}")

    if frames:
        lines.append("")
        lines.append("Groups/Frames:")
        for frame in frames:
            members = ", ".join(frame["members"]) if frame["members"] else "none"
            lines.append(f'- Frame "{frame["label"]}" contains: {members}')

    if annotations:
        lines.append("")
        lines.append("Annotations:")
        for text in annotations:
            lines.append(f'- "{text}"')

    return "\n".join(lines)
