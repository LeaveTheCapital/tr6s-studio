"""Expose TR-6S Studio tools over MCP on stdin and stdout."""

from __future__ import annotations

import json
import sys
import traceback

from . import config
from .sequencer import SequencerTransport
from .tools import PATTERN_EDIT_TOOL, REGISTRY, ToolError, available_studio_tools, call, close, schemas

PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
SERVER_INFO = {"name": "tr6s", "version": "0.1.0"}


def _mcp_name(name: str) -> str:
    return name.replace(".", "_")


def _registry_name(mcp_name: str) -> str | None:
    for real in REGISTRY:
        if _mcp_name(real) == mcp_name:
            return real
    return None


def log(msg: str):
    print(f"[tr6s-mcp] {msg}", file=sys.stderr, flush=True)


# ------------------------------------------------------------------ resources

RESOURCES = [
    {
        "uri": "tr6s://device/state",
        "name": "Device state",
        "description": "Read the connected TR-6S firmware and playback status.",
        "mimeType": "application/json",
    },
    {
        "uri": "tr6s://tones/catalog",
        "name": "Tone catalogue",
        "description": "Every melodic tone measured for its real root pitch, "
                       "loudness, decay and brightness.",
        "mimeType": "application/json",
    },
    {
        "uri": "tr6s://docs/constraints",
        "name": "Hardware constraints",
        "description": "Supported device operations for TR-6S Studio.",
        "mimeType": "text/markdown",
    },
]

LEGACY_CONSTRAINTS = """\
# TR-8S constraints that software cannot work around

1. **MOTION [ON] must be lit** for any melody (per-step tune motion) to be
   audible. It is a front-panel state; nothing over USB can set it. If a user
   writes a melody and hears nothing, this is the first thing to check.

2. **Coarse Tune exists only on SAMPLE tones.** ACB modelled tones -- the
   808/909/707 drums -- have no semitone control at all. Filter with
   `tones_search {"melodic": true}`; a tone's `type` is 2 for sample, 1 for ACB.
   Melodies on an ACB tone can only use fine Tune, which spans under an octave.

3. **Level is owned by the physical faders.** It can be read but never written.
   Do not offer to balance a kit's levels.

4. **Per-pattern tempo, shuffle and kit are ignored** unless the matching
   `[UTILITY] GENERAL` source is set to `PTN` rather than `SYSTEM`.

5. **`commit: false` is not a scratch edit.** Any transfer changes the slot
   immediately and it reads back changed. A pattern is re-read by the sequencer
   at once, so you hear it; a kit is not, so the loaded kit keeps playing until
   committed. Commit is presumed to be what survives power-off. If a user wants
   a pattern left alone, do not write to it at all -- there is no undo.

6. **A sample tone needs its sample parameters.** Assigning a sample tone id to
   an instrument whose record holds ACB defaults produces a near-silent sound.
   Pass `inherit_from` / `sample_donor` pointing at a working sample instrument.

7. **Coarse Tune is relative to the sample's own pitch.** Always take `root`
   from `tones_search`; guessing it transposes the whole melody.
"""


CONSTRAINTS = """\
# TR-6S Studio

Stop playback before reading or editing a slot. Read a kit with
`kit_read_parameters`, then pass the observed value as `expect` to
`kit_edit_parameter`. Each edit is checked against a fresh read of the full kit.
Kit selection can refresh track levels from the physical faders.

`pattern_read_preview` reads a slot without selecting it.
Arbitrary bulk uploads and hardware commits are unavailable.
"""

PATTERN_STEP_CONSTRAINTS = """
Use `pattern_read_preview` to find captured positions in `editable_steps`.
Pass the shown velocity as `expect` to `pattern_edit_step` to change one
captured step while stopped. The edit checks every byte on read-back.
"""


def read_resource(uri: str, *, legacy: bool = False) -> dict:
    if uri == "tr6s://tones/catalog":
        p = config.tone_catalog_path()
        text = p.read_text() if p.exists() else "{}"
        return {"uri": uri, "mimeType": "application/json", "text": text}
    if uri == "tr6s://docs/constraints":
        text = LEGACY_CONSTRAINTS if legacy else CONSTRAINTS
        if not legacy and PATTERN_EDIT_TOOL in available_studio_tools():
            text += PATTERN_STEP_CONSTRAINTS
        return {"uri": uri, "mimeType": "text/markdown", "text": text}
    if uri == "tr6s://device/state":
        try:
            if legacy:
                state = call("device.info")
            else:
                with SequencerTransport() as transport:
                    state = {"connected": True, **transport.info()}
        except Exception as e:  # device may simply be unplugged
            state = {"connected": False, "error": str(e)}
        return {"uri": uri, "mimeType": "application/json",
                "text": json.dumps(state, indent=2, default=str)}
    raise ToolError(f"unknown resource {uri!r}")


# -------------------------------------------------------------------- server

class Server:
    def __init__(self, *, legacy: bool = False):
        self.initialized = False
        self.legacy = legacy
        self.tools = REGISTRY.keys() - {PATTERN_EDIT_TOOL} if legacy else available_studio_tools()
        self.resources = [resource for resource in RESOURCES
                          if legacy or resource["uri"] != "tr6s://tones/catalog"]

    def handle(self, req: dict) -> dict | None:
        method = req.get("method")
        rid = req.get("id")
        params = req.get("params") or {}

        # notifications carry no id and expect no reply
        if rid is None and method and method.startswith("notifications/"):
            return None

        try:
            if method == "initialize":
                want = params.get("protocolVersion")
                version = want if want in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0]
                self.initialized = True
                return self.ok(rid, {
                    "protocolVersion": version,
                    "capabilities": {"tools": {}, "resources": {}},
                    "serverInfo": SERVER_INFO,
                    "instructions": ("Read tr6s://docs/constraints for supported "
                                     "device operations."),
                })

            if method == "ping":
                return self.ok(rid, {})

            if method == "tools/list":
                return self.ok(rid, {"tools": [
                    {
                        "name": _mcp_name(t["name"]),
                        "description": t["description"],
                        "inputSchema": t["input_schema"],
                        "annotations": {
                            "readOnlyHint": not t["mutates_device"],
                            "destructiveHint": t["mutates_device"],
                        },
                    }
                    for t in schemas() if t["name"] in self.tools
                ]})

            if method == "tools/call":
                name = params.get("name", "")
                real = _registry_name(name)
                if real not in self.tools:
                    return self.tool_error(
                        rid, f"unknown tool {name!r}; call tools/list for the set")
                args = params.get("arguments") or {}
                try:
                    result = call(real, args)
                except ToolError as e:
                    return self.tool_error(rid, str(e))
                except Exception as e:
                    log(traceback.format_exc())
                    return self.tool_error(rid, f"{type(e).__name__}: {e}")
                text = json.dumps(result, indent=2, default=str)
                return self.ok(rid, {
                    "content": [{"type": "text", "text": text}],
                    "isError": False,
                })

            if method == "resources/list":
                return self.ok(rid, {"resources": self.resources})

            if method == "resources/read":
                uri = params.get("uri", "")
                if not any(resource["uri"] == uri for resource in self.resources):
                    raise ToolError(f"unknown resource {uri!r}")
                return self.ok(rid, {"contents": [read_resource(uri, legacy=self.legacy)]})

            return self.err(rid, -32601, f"method not found: {method}")

        except ToolError as e:
            return self.err(rid, -32602, str(e))
        except Exception as e:
            log(traceback.format_exc())
            return self.err(rid, -32603, f"internal error: {e}")

    @staticmethod
    def ok(rid, result):
        return {"jsonrpc": "2.0", "id": rid, "result": result}

    @staticmethod
    def err(rid, code, message):
        return {"jsonrpc": "2.0", "id": rid,
                "error": {"code": code, "message": message}}

    @staticmethod
    def tool_error(rid, message):
        """Tool failures are results, not protocol errors -- the model sees them."""
        return {"jsonrpc": "2.0", "id": rid, "result": {
            "content": [{"type": "text", "text": message}],
            "isError": True,
        }}


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(prog="tr6s-mcp")
    parser.add_argument("--legacy", action="store_true", help="expose the inherited tool suite")
    args = parser.parse_args(argv)
    server = Server(legacy=args.legacy)
    log(f"ready: {len(server.tools)} tools, data in {config.data_dir()}")
    try:
        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            try:
                req = json.loads(line)
            except json.JSONDecodeError as e:
                print(json.dumps(Server.err(None, -32700, f"parse error: {e}")),
                      flush=True)
                continue
            for one in (req if isinstance(req, list) else [req]):
                resp = server.handle(one)
                if resp is not None:
                    print(json.dumps(resp, default=str), flush=True)
    except KeyboardInterrupt:
        pass
    finally:
        close()
        log("shutdown")
    return 0


if __name__ == "__main__":
    sys.exit(main())
