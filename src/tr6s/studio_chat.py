"""Run a Codex turn against the pattern and kit shown in TR-6S Studio."""

from __future__ import annotations

import json
import subprocess
from contextlib import nullcontext
from dataclasses import asdict, dataclass, field

from .codex_backend import CodexError, run_codex
from .pattern import TRACKS, VARIATIONS
from .sequencer import (KIT_PARAMETERS, KitEditResult, KitValueConflict,
                        KitVerificationError, SequencerTransport)
from .tools import REGISTRY, STUDIO_TOOLS, ToolError, _slot, call
from .transport import MAX_SLOT, TransportError

MAX_MESSAGE_LENGTH = 4000
MAX_HISTORY_ENTRIES = 12

PREVIEW_TOOL = "pattern.read_preview"
READ_KIT_TOOL = "kit.read_parameters"
EDIT_KIT_TOOL = "kit.edit_parameter"
CHAT_TOOLS = {name.replace(".", "_"): name for name in STUDIO_TOOLS}

INSTRUCTIONS = """You are the assistant in TR-6S Studio. The input contains the
current browser view, recent conversation, and the user's new request. Tool
slots are zero-based. "This kit" means the kit in the current view. When the
user means the selected track, use context.track. Use previous messages to
understand the current request. Apply changes only when the current request
asks for them. Use kit_edit_parameter for supported writes. For each edit,
use the shown value for that track and parameter as expect, or the confirmed
after value from an earlier edit in this turn. Use Studio's displayed units.
Treat tool errors as authoritative. If playback blocks a tool, ask the user
to stop it. If the view is stale or the write could not be verified, ask the
user to refresh it. Never claim an edit succeeded without a successful tool
result. Pattern previews are read-only. Keep your reply short and specific.
"""


def _valid_slot(value: object) -> bool:
    return type(value) is int and 0 <= value <= MAX_SLOT


def _message(value: object, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must be a non-empty string.")
    if len(value) > MAX_MESSAGE_LENGTH:
        raise ValueError(f"{label} must be at most {MAX_MESSAGE_LENGTH} characters.")
    return value.strip()


@dataclass(frozen=True)
class ChatView:
    pattern_slot: int
    variation: str
    kit_slot: int | None
    track: str
    tracks: dict[str, dict[str, int]] | None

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
        if kit_slot is None and tracks is None:
            return cls(pattern_slot, variation, None, track, None)
        if not _valid_slot(kit_slot) or not isinstance(tracks, dict) or not tracks:
            raise ValueError("kit_slot and tracks must identify the same displayed kit.")
        for instrument, values in tracks.items():
            if instrument not in TRACKS or not isinstance(values, dict) or not values:
                raise ValueError("tracks must map TR-6S instruments to displayed kit parameters.")
            for name, value in values.items():
                parameter = KIT_PARAMETERS.get(name)
                if parameter is None or type(value) is not int or not 0 <= value + parameter.bias <= 255:
                    raise ValueError(f"Invalid displayed value for {instrument} {name}.")
        return cls(pattern_slot, variation, kit_slot, track, tracks)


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
    edits: list[KitEditResult] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    needs_refresh: bool = False

    def __post_init__(self):
        self.expected = {(track, parameter): value
                         for track, values in (self.view.tracks or {}).items()
                         for parameter, value in values.items()}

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

    def dispatch(self, tool: str, args: dict) -> dict:
        try:
            name = CHAT_TOOLS.get(tool)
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
            shown_slot = self.view.pattern_slot if name == PREVIEW_TOOL else self.view.kit_slot
            if shown_slot is None:
                raise ToolError("Load the pattern's kit in Studio before using a kit tool.")
            if not _valid_slot(slot) or slot != shown_slot:
                item = "pattern" if name == PREVIEW_TOOL else "kit"
                raise ToolError(f"Chat can only use the {item} slot shown in Studio.")
            result = self._edit(args) if name == EDIT_KIT_TOOL else self._read(name, slot)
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
             for alias, name in CHAT_TOOLS.items()]
    try:
        reply = run_codex(json.dumps(asdict(request)), tools, turn.dispatch, instructions=INSTRUCTIONS)
    except CodexError as error:
        reply = "Codex could not complete this turn."
        turn.errors.append(str(error))
    return {"reply": reply, "edits": turn.edits, "errors": turn.errors,
            "needs_refresh": turn.needs_refresh}
