"""Run a Codex turn against the pattern and kit shown in TR-6S Studio."""

from __future__ import annotations

import json
import subprocess
from contextlib import nullcontext
from dataclasses import asdict, dataclass, field

from .codex_backend import CodexError, run_codex
from .pattern import CAPTURED_VELOCITY_OFFSETS, TRACKS, VARIATIONS
from .sequencer import (KIT_PARAMETERS, KitEditResult, KitValueConflict,
                        KitVerificationError, SequencerTransport)
from .tools import PATTERN_EDIT_TOOL, REGISTRY, ToolError, _slot, available_studio_tools, call
from .tools.pattern import PatternStepConflict, PatternStepEdit
from .transport import MAX_SLOT, TransportError

MAX_MESSAGE_LENGTH = 4000
MAX_HISTORY_ENTRIES = 12

PREVIEW_TOOL = "pattern.read_preview"
READ_KIT_TOOL = "kit.read_parameters"
EDIT_KIT_TOOL = "kit.edit_parameter"

INSTRUCTIONS = """You are the assistant in TR-6S Studio. The input contains the
current browser view, recent conversation, and the user's new request. Tool
slots are zero-based. "This kit" means the kit in the current view. When the
user means the selected track, use context.track. Use previous messages to
understand the current request. Apply changes only when the current request
asks for them. Use kit_edit_parameter for kit writes. If pattern_edit_step
is offered, use it to edit the captured cells in context.steps, keyed by
variation, instrument and one-based step. "This variation" means context.variation.
For every edit, use the shown value as expect, or the confirmed after value
from an earlier edit in this turn. Use Studio's displayed units.
Treat tool errors as authoritative. If playback blocks a tool, ask the user
to stop it. If the view is stale or the write could not be verified, ask the
user to refresh it. Never claim an edit succeeded without a successful tool
result. Keep your reply short and specific.
"""


def _valid_slot(value: object) -> bool:
    return type(value) is int and 0 <= value <= MAX_SLOT


def _message(value: object, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must be a non-empty string.")
    if len(value) > MAX_MESSAGE_LENGTH:
        raise ValueError(f"{label} must be at most {MAX_MESSAGE_LENGTH} characters.")
    return value.strip()


def _parse_steps(value: object) -> dict[str, dict[str, dict[str, int]]]:
    if not isinstance(value, dict):
        raise ValueError("steps must map variations to captured step values.")
    for variation, tracks in value.items():
        if variation not in tuple(VARIATIONS) or not isinstance(tracks, dict):
            raise ValueError("steps must map variations A–H to TR-6S tracks.")
        for instrument, steps in tracks.items():
            if instrument not in TRACKS or not isinstance(steps, dict):
                raise ValueError("steps must map TR-6S tracks to captured step values.")
            for step, velocity in steps.items():
                if (not isinstance(step, str) or step not in STEP_NUMBERS
                        or (variation, instrument, int(step)) not in CAPTURED_VELOCITY_OFFSETS
                        or type(velocity) is not int or not 0 <= velocity <= 127):
                    raise ValueError("steps must contain captured one-based positions and velocities 0–127.")
    return value


STEP_NUMBERS = {str(step) for _, _, step in CAPTURED_VELOCITY_OFFSETS}


@dataclass(frozen=True)
class ChatView:
    pattern_slot: int
    variation: str
    kit_slot: int | None
    track: str
    tracks: dict[str, dict[str, int]] | None
    steps: dict[str, dict[str, dict[str, int]]] = field(default_factory=dict)

    @classmethod
    def parse(cls, context: object) -> ChatView:
        if not isinstance(context, dict):
            raise ValueError("Chat requires the current Studio view.")
        pattern_slot = context.get("pattern_slot")
        if not _valid_slot(pattern_slot):
            raise ValueError(f"pattern_slot must be an integer from 0 to {MAX_SLOT}.")
        variation = context.get("variation")
        if variation not in tuple(VARIATIONS):
            raise ValueError("variation must be a letter from A to H.")
        track = context.get("track")
        if track not in TRACKS:
            raise ValueError(f"track must be one of {', '.join(TRACKS)}.")

        kit_slot = context.get("kit_slot")
        tracks = context.get("tracks")
        steps = _parse_steps(context.get("steps", {}))
        if kit_slot is None and tracks is None:
            return cls(pattern_slot, variation, None, track, None, steps)
        if not _valid_slot(kit_slot) or not isinstance(tracks, dict) or not tracks:
            raise ValueError("kit_slot and tracks must identify the same displayed kit.")
        for instrument, values in tracks.items():
            if instrument not in TRACKS or not isinstance(values, dict) or not values:
                raise ValueError("tracks must map TR-6S instruments to displayed kit parameters.")
            for name, value in values.items():
                parameter = KIT_PARAMETERS.get(name)
                if parameter is None or type(value) is not int or not 0 <= value + parameter.bias <= 255:
                    raise ValueError(f"Invalid displayed value for {instrument} {name}.")
        return cls(pattern_slot, variation, kit_slot, track, tracks, steps)


@dataclass(frozen=True)
class ChatRequest:
    message: str
    context: ChatView
    history: list[dict[str, str]]

    @classmethod
    def parse(cls, body: object) -> ChatRequest:
        if not isinstance(body, dict):
            raise ValueError("Chat expects a JSON object.")
        message = _message(body.get("message"), "Message")
        context = ChatView.parse(body.get("context"))
        transcript = body.get("history", [])
        if not isinstance(transcript, list) or len(transcript) > MAX_HISTORY_ENTRIES:
            raise ValueError(f"history must have at most {MAX_HISTORY_ENTRIES} messages.")
        history = []
        for entry in transcript:
            if not isinstance(entry, dict) or entry.get("role") not in ("user", "assistant"):
                raise ValueError("history entries must have the user or assistant role.")
            history.append({"role": entry["role"], "text": _message(entry.get("text"), "History text")})
        return cls(message, context, history)


@dataclass
class _ToolTurn:
    view: ChatView
    transport: SequencerTransport | None
    expected: dict[tuple[str, str], int] = field(init=False)
    step_values: dict[tuple[str, str, int], int] = field(init=False)
    tools: dict[str, str] = field(init=False)
    edits: list[KitEditResult] = field(default_factory=list)
    pattern_edits: list[PatternStepEdit] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    needs_refresh: bool = False

    def __post_init__(self):
        self.expected = {(track, parameter): value
                         for track, values in (self.view.tracks or {}).items()
                         for parameter, value in values.items()}
        self.step_values = {
            (variation, instrument, int(step)): velocity
            for variation, tracks in self.view.steps.items()
            for instrument, steps in tracks.items()
            for step, velocity in steps.items()
        }
        self.tools = {name.replace(".", "_"): name for name in available_studio_tools(self.transport)
                      if name != PATTERN_EDIT_TOOL or self.step_values}

    def _check_assignment(self, pattern: dict):
        slot = self.view.kit_slot
        if slot is not None and pattern["kit"] != slot + 1:
            self.needs_refresh = True
            raise ToolError(f"Pattern {pattern['panel']} now points to kit {pattern['kit']:03d}. "
                            f"Studio shows kit {slot + 1:03d}. Refresh the pattern before editing.")

    def _read(self, name: str, slot: int) -> dict:
        result = call(name, {"slot": slot}, transport=self.transport)
        if name == PREVIEW_TOOL:
            self._check_assignment(result)
            for (variation, instrument, step), expected in self.step_values.items():
                current = result["velocities"][variation][instrument][step - 1]
                if current != expected:
                    self.needs_refresh = True
                    raise ToolError(f"{variation} {instrument} step {step} is {current} on the "
                                    f"TR-6S. Studio shows {expected}. Refresh the pattern before editing.")
        else:
            for (track, parameter), expected in self.expected.items():
                current = result["tracks"][track][parameter]
                if current != expected:
                    self.needs_refresh = True
                    raise ToolError(f"{track} {KIT_PARAMETERS[parameter].label} is {current} on the "
                                    f"TR-6S. Studio shows {expected}. Refresh the pattern before editing.")
        return result

    def _edit(self, args: dict) -> KitEditResult:
        if self.needs_refresh:
            raise ToolError("Refresh the pattern before editing again.")
        key = (args.get("instrument"), args.get("parameter"))
        if any(type(part) is not str for part in key) or key not in self.expected:
            raise ToolError("Choose a track and parameter shown in Studio.")
        track, parameter = key
        expected = self.expected[key]
        if type(args.get("expect")) is not int or args["expect"] != expected:
            raise ToolError(f"Use {expected} as expect for {track} {KIT_PARAMETERS[parameter].label}, "
                            "the last value confirmed in Studio.")
        try:
            with (self.transport if self.transport is not None else SequencerTransport()) as transport:
                session = nullcontext(transport)
                self._check_assignment(call(PREVIEW_TOOL, {"slot": self.view.pattern_slot},
                                            transport=session))
                result = call(EDIT_KIT_TOOL, args, transport=session)
                self.edits.append(result)
                self.expected[key] = result["after"]
        except ToolError as error:
            if isinstance(error.__cause__, (KitValueConflict, KitVerificationError)):
                self.needs_refresh = True
            raise
        except (TransportError, OSError, subprocess.SubprocessError) as error:
            raise ToolError(str(error)) from error
        return result

    def _edit_step(self, args: dict) -> PatternStepEdit:
        if self.needs_refresh:
            raise ToolError("Refresh the pattern before editing again.")
        variation, instrument, step = (args.get(key) for key in ("variation", "instrument", "step"))
        if type(variation) is not str or type(instrument) is not str or type(step) is not int:
            raise ToolError("Choose a captured step shown in Studio.")
        key = (variation, instrument, step)
        expected = self.step_values.get(key)
        if expected is None:
            raise ToolError("Choose a captured step shown in Studio.")
        if type(args.get("expect")) is not int or args["expect"] != expected:
            raise ToolError(f"Use {expected} as expect for {variation} {instrument} step {step}, "
                            "the last value confirmed in Studio.")
        try:
            result = call(PATTERN_EDIT_TOOL, args, transport=self.transport)
        except PatternStepConflict:
            self.needs_refresh = True
            raise
        self.pattern_edits.append(result)
        self.step_values[key] = result["after"]
        return result

    def dispatch(self, tool: str, args: dict) -> dict:
        try:
            name = self.tools.get(tool)
            if name is None:
                raise ToolError("Tool unavailable in TR-6S Studio chat.")
            if not isinstance(args, dict) or set(args) != set(REGISTRY[name]["input_schema"]["required"]):
                raise ToolError(f"Invalid arguments for {tool}.")
            slot = args["slot"]
            if name == PREVIEW_TOOL and type(slot) is str and len(slot) <= 16:
                try:
                    slot = _slot(slot)
                except ValueError as error:
                    raise ToolError(str(error)) from error
            pattern_tool = name in (PREVIEW_TOOL, PATTERN_EDIT_TOOL)
            shown_slot = self.view.pattern_slot if pattern_tool else self.view.kit_slot
            if shown_slot is None:
                raise ToolError("Load the pattern's kit in Studio before using a kit tool.")
            if not _valid_slot(slot) or slot != shown_slot:
                item = "pattern" if pattern_tool else "kit"
                raise ToolError(f"Chat can only use the {item} slot shown in Studio.")
            if name == EDIT_KIT_TOOL:
                result = self._edit(args)
            elif name == PATTERN_EDIT_TOOL:
                result = self._edit_step(args)
            else:
                result = self._read(name, slot)
            return {"ok": True, "result": result}
        except ToolError as error:
            message = str(error)
            if message not in self.errors:
                self.errors.append(message)
            return {"ok": False, "error": message}


def chat(request: ChatRequest, *, transport: SequencerTransport | None = None) -> dict:
    turn = _ToolTurn(request.context, transport)
    tools = [{"name": alias, "description": REGISTRY[name]["description"],
              "inputSchema": REGISTRY[name]["input_schema"]}
             for alias, name in turn.tools.items()]
    context = asdict(request)
    if not request.context.steps:
        del context["context"]["steps"]
    try:
        reply = run_codex(json.dumps(context), tools, turn.dispatch, instructions=INSTRUCTIONS)
    except CodexError as error:
        reply = "Codex could not complete this turn."
        turn.errors.append(str(error))
    response = {"reply": reply, "edits": turn.edits, "errors": turn.errors,
                "needs_refresh": turn.needs_refresh}
    if request.context.steps:
        response["pattern_edits"] = turn.pattern_edits
    return response
