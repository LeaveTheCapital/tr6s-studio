const $ = (id) => document.getElementById(id);
const TRACKS = ["BD", "SD", "LT", "HC", "CH", "OH"];
const VARIATIONS = ["A", "B", "C", "D", "E", "F", "G", "H"];
const SCALE_LABELS = { "8T": "8th triplet", "16T": "16th triplet", "16": "16th", "32": "32nd" };
const PULSES_PER_STEP = { "8T": 8, "16T": 4, "16": 6, "32": 3 };
const CHAT_HISTORY_LIMIT = 12;
const CHAT_ROLES = {
  user: ["you", "You"],
  assistant: ["bot", "Codex"],
  edit: ["", "Verified kit edit"],
  step: ["", "Verified step edit"],
  error: ["err", "Error"],
};
const state = {
  pattern: null,
  kit: null,
  variation: "A",
  track: "BD",
  lastEdit: null,
  lastStepEdit: null,
  operation: null,
  needsRefresh: false,
  chat: { view: null, history: [] },
  transport: {},
  follow: { revision: null, pending: null },
  stepEditing: false,
};
let drawnStep = null;

async function post(path, body) {
  const response = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const data = await response.json().catch(() => null);
  return { response, data };
}

async function tool(name, args) {
  const { response, data } = await post("/api/tool", { name, args });
  if (!response.ok || data?.error) throw new Error(data?.error || `HTTP ${response.status}`);
  if (!data?.result) throw new Error("Studio returned an empty tool result.");
  return data.result;
}

async function loadCapabilities() {
  try {
    const response = await fetch("/api/tools");
    if (!response.ok) return;
    const schemas = await response.json();
    state.stepEditing = schemas.some(({ name }) => name === "pattern.edit_step");
    if (state.pattern) renderVariation();
  } catch {
    state.stepEditing = false;
  }
}

function stepVelocity(variation, track, step) {
  return state.pattern?.velocities[variation]?.[track]?.[step - 1];
}

function isEditableStep(variation, track, step) {
  const velocity = stepVelocity(variation, track, step);
  return state.stepEditing && Number.isInteger(velocity) && velocity >= 0 && velocity <= 127 &&
    state.pattern.editable_steps?.[variation]?.[track]?.includes(step);
}

function renderStep(cell, velocity) {
  cell.classList.toggle("on", velocity > 0);
  const button = cell.firstElementChild;
  const description = velocity ? `Velocity ${velocity}` : "Rest";
  if (button) {
    button.textContent = velocity || "·";
    button.setAttribute("aria-pressed", String(velocity > 0));
    button.setAttribute("aria-description", description);
  } else {
    cell.textContent = velocity || "·";
    cell.setAttribute("aria-label", description);
  }
}

function renderFaders() {
  for (const strip of $("strips").children) {
    const level = state.kit.tracks[strip.dataset.inst].level;
    strip.classList.toggle("sel", strip.dataset.inst === state.track);
    strip.firstElementChild.setAttribute("aria-pressed", String(strip.dataset.inst === state.track));
    strip.querySelector(".lit-strip").style.height = `${4 + (level / 255) * 82}%`;
    strip.querySelector(".cap").style.bottom = `${2 + (level / 255) * 20}px`;
    strip.firstElementChild.title = `Level ${level}`;
  }
}

function renderVariation() {
  for (const button of $("variations").children) {
    button.setAttribute("aria-pressed", String(button.dataset.variation === state.variation));
  }
  $("grid").replaceChildren();
  for (const track of TRACKS) {
    const row = document.createElement("div");
    row.className = "row";
    row.dataset.inst = track;
    row.setAttribute("role", "row");
    const heading = document.createElement("div");
    heading.className = "name";
    heading.textContent = track;
    heading.setAttribute("role", "rowheader");
    row.append(heading);
    for (const [index, velocity] of state.pattern.velocities[state.variation][track].entries()) {
      const step = index + 1;
      const cell = document.createElement("div");
      cell.className = "cell";
      cell.dataset.step = step;
      cell.setAttribute("role", "cell");
      if (isEditableStep(state.variation, track, step)) {
        const variation = state.variation;
        const button = document.createElement("button");
        button.type = "button";
        button.className = "step-toggle";
        button.setAttribute("aria-label", `${variation} ${track} step ${step}`);
        button.addEventListener("click", () => {
          editStep(variation, track, step, stepVelocity(variation, track, step) === 0 ? 80 : 0);
        });
        cell.append(button);
      }
      renderStep(cell, velocity);
      row.append(cell);
    }
    $("grid").append(row);
  }
  $("pattern-caption").textContent = $("grid").querySelector(".step-toggle")
    ? "Step velocities · Toggle outlined steps while stopped"
    : "Step velocities · read-only preview";
  renderPlayhead(true);
  updateControls();
}

function renderPattern() {
  const { panel, name, tempo, scale, shuffle } = state.pattern;
  $("m-name").textContent = `${panel} ${name}`;
  const scaleName = SCALE_LABELS[scale] ?? `Scale ${scale}`;
  $("m-detail").textContent = `${tempo.toFixed(1)} BPM · ${scaleName} · Shuffle ${shuffle > 0 ? "+" : ""}${shuffle}`;
  $("pattern-slot").value = panel;
  $("pattern-data").hidden = false;
  renderVariation();
}

function undoableEdit() {
  const { kit, lastEdit } = state;
  return kit && lastEdit && lastEdit.slot === kit.slot &&
    kit.tracks[lastEdit.track][lastEdit.parameter] === lastEdit.after ? lastEdit : null;
}

function undoableStepEdit() {
  const { pattern, lastStepEdit } = state;
  return pattern && lastStepEdit && lastStepEdit.slot === pattern.slot &&
    isEditableStep(lastStepEdit.variation, lastStepEdit.track, lastStepEdit.step) &&
    stepVelocity(lastStepEdit.variation, lastStepEdit.track, lastStepEdit.step) === lastStepEdit.after
    ? lastStepEdit : null;
}

function updateControls() {
  const { operation, needsRefresh, pattern, kit } = state;
  const busy = operation !== null;
  const playing = state.transport.playing === true;
  const lastEdit = undoableEdit();
  const lastStepEdit = undoableStepEdit();
  $("pattern-load").disabled = $("pattern-slot").disabled = busy || playing;
  $("pattern-refresh").disabled = busy || playing || !pattern;
  $("pattern-undo").hidden = !state.stepEditing || !Object.keys(pattern?.editable_steps || {}).length;
  $("pattern-undo").disabled = busy || playing || needsRefresh || !lastStepEdit;
  $("pattern-undo").title = lastStepEdit ? `Restore ${stepLabel(lastStepEdit)}` : "";
  for (const button of $("grid").querySelectorAll(".step-toggle")) {
    button.disabled = busy || playing || needsRefresh;
  }
  $("kit-controls").disabled = busy || playing || needsRefresh || !kit;
  $("kit-undo").disabled = busy || playing || needsRefresh || !lastEdit;
  $("kit-undo").title = lastEdit ? `Restore ${lastEdit.track} ${kit.parameters[lastEdit.parameter].label}` : "";
  for (const button of document.querySelectorAll("#variations button, #strips button")) {
    button.disabled = busy;
  }

  $("chat-input").readOnly = busy || playing || needsRefresh || !pattern;
  $("chat-send").disabled = $("chat-input").readOnly || !$("chat-input").value.trim();
  let chatStatus = "";
  if (operation === "chat") chatStatus = "Waiting for Codex…";
  else if (busy) chatStatus = "Waiting for Studio…";
  else if (playing) chatStatus = "Stop playback to use Codex.";
  else if (needsRefresh && pattern) chatStatus = "Refresh the pattern to continue.";
  else if (!pattern) chatStatus = "Load a pattern to chat with Codex.";
  else if (!kit) chatStatus = "Kit unavailable. You can ask Codex about the pattern.";
  if ($("chat-status").textContent !== chatStatus) $("chat-status").textContent = chatStatus;
}

function stepLabel({ variation, track, step }) {
  return `${variation} ${track} step ${step}`;
}

function applyStepEdit(result, undo = false) {
  const { slot, variation, track, step, before, after, changed } = result;
  if (slot !== state.pattern?.slot || !isEditableStep(variation, track, step) ||
      stepVelocity(variation, track, step) !== before ||
      !Number.isInteger(after) || after < 0 || after > 127) {
    throw new Error("A verified step edit could not be matched to the displayed pattern.");
  }
  state.pattern.velocities[variation][track][step - 1] = after;
  if (variation === state.variation) {
    const cell = $("grid").querySelector(`[data-inst="${track}"] [data-step="${step}"]`);
    renderStep(cell, after);
  }
  if (undo) state.lastStepEdit = null;
  else if (changed) state.lastStepEdit = result;
}

function stepEditSummary(result) {
  return result.changed ? `${stepLabel(result)} velocity ${result.before} → ${result.after}.`
    : `${stepLabel(result)} velocity is already ${result.after}.`;
}

async function editStep(variation, track, step, velocity, undo = false) {
  if (state.operation || state.transport.playing === true || state.needsRefresh ||
      !isEditableStep(variation, track, step)) return;
  state.operation = "step";
  updateControls();
  $("studio-status").textContent = `Verifying ${stepLabel({ variation, track, step })}…`;
  try {
    const result = await tool("pattern.edit_step", {
      slot: state.pattern.slot, variation, instrument: track, step, velocity,
      expect: stepVelocity(variation, track, step),
    });
    applyStepEdit(result, undo);
    $("studio-status").textContent = stepEditSummary(result);
  } catch (error) {
    state.needsRefresh = true;
    $("studio-status").textContent = `${error.message} Refresh the pattern before editing.`;
  } finally {
    finishOperation();
  }
}

function slotToPanel(slot) {
  return `${Math.floor(slot / 16) + 1}-${String(slot % 16 + 1).padStart(2, "0")}`;
}

function renderPlayhead(force = false) {
  const { playing, step, pulse } = state.transport;
  const division = PULSES_PER_STEP[state.pattern?.scale];
  let current = null;
  if (playing === true && state.pattern) {
    if (Number.isInteger(step) && step >= 0 && step < 16) current = step + 1;
    else if (Number.isInteger(pulse) && pulse >= 0 && division) current = Math.floor(pulse / division) % 16 + 1;
  }
  if (current === drawnStep && !force) return;
  drawnStep = current;
  for (const element of document.querySelectorAll("#ruler [data-step], #grid [data-step]")) {
    const active = Number(element.dataset.step) === current;
    element.classList.toggle("here", active);
    if (element.parentElement === $("ruler")) {
      if (active) element.setAttribute("aria-current", "step");
      else element.removeAttribute("aria-current");
    }
  }
}

function renderTransport() {
  const { playing, clock, bpm, source } = state.transport;
  const running = $("transport-running");
  const clockLabel = clock && Number.isFinite(bpm) ? `${bpm.toFixed(1)} BPM` : clock ? "Receiving" : "—";
  const runningLabel = playing === true ? "PLAY" : playing === false ? "STOP" : "Unknown";
  if (running.textContent !== runningLabel) running.textContent = runningLabel;
  running.dataset.playing = String(playing === true);
  if ($("transport-clock").textContent !== clockLabel) $("transport-clock").textContent = clockLabel;
  if ($("transport-source").textContent !== (source ?? "")) $("transport-source").textContent = source ?? "";
  $("transport-source").hidden = !source;
  renderPlayhead();
}

function renderFollow() {
  const slot = state.follow.pending;
  const label = $("pattern-follow");
  label.hidden = slot === null;
  if (slot === null) return;
  const message = state.transport.playing === false ? `Pattern ${slotToPanel(slot)} queued.`
    : `Pattern ${slotToPanel(slot)} will load after Stop.`;
  if (label.textContent !== message) label.textContent = message;
}

function followPending() {
  const slot = state.follow.pending;
  if (slot === null || state.operation || state.transport.playing !== false) return;
  state.follow.pending = null;
  renderFollow();
  loadPattern(slotToPanel(slot), slot);
}

function finishOperation() {
  state.operation = null;
  updateControls();
  followPending();
}

function acceptTransport(transport) {
  if (!transport || typeof transport !== "object") return;
  const previousPlaying = state.transport.playing;
  state.transport = transport;
  const { pattern, pattern_revision: revision } = transport;
  const previous = state.follow.revision;
  if (Number.isInteger(revision) && revision >= 0) {
    if (previous !== null) {
      if (revision < previous) state.follow.pending = null;
      if (revision > previous && Number.isInteger(pattern) && pattern >= 0 && pattern < 128) {
        state.follow.pending = pattern;
      }
    }
    state.follow.revision = revision;
  }
  renderTransport();
  renderFollow();
  if (transport.playing !== previousPlaying) updateControls();
  followPending();
}

function connectTransport() {
  const events = new EventSource("/api/transport");
  events.onmessage = (event) => {
    try { acceptTransport(JSON.parse(event.data)); } catch {}
  };
  events.onerror = () => acceptTransport({});
}

async function loadCurrentPattern() {
  state.operation = "startup";
  updateControls();
  $("studio-status").textContent = "Reading the current TR-6S pattern…";
  let slot = null;
  try {
    const response = await fetch("/api/current-pattern");
    const data = await response.json();
    if (!response.ok || !Number.isInteger(data.slot) || data.slot < 0 || data.slot > 127) {
      throw new Error(data.error || "Invalid current pattern reply.");
    }
    slot = data.slot;
  } catch {
    $("studio-status").textContent = "Could not read the current pattern. Choose a pattern and load it.";
  }
  state.operation = null;
  updateControls();
  if (state.follow.pending !== null) slot = state.follow.pending;
  if (slot !== null) {
    const panel = slotToPanel(slot);
    $("pattern-slot").value = panel;
    if (state.transport.playing === true) {
      $("studio-status").textContent = "Stop playback to load the current pattern.";
      state.follow.pending = slot;
      renderFollow();
    } else {
      state.follow.pending = null;
      renderFollow();
      await loadPattern(panel, slot);
    }
  }
  followPending();
}

function renderFields() {
  const { kit, track } = state;
  $("track-name").textContent = `${track} parameters`;
  $("kit-fields").replaceChildren();
  for (const [parameter, { label, min, max }] of Object.entries(kit.parameters)) {
    const field = document.createElement("form");
    const input = document.createElement("input");
    input.id = `kit-${parameter}`;
    input.type = "number";
    input.min = min;
    input.max = max;
    input.required = true;
    input.value = kit.tracks[track][parameter];
    const fieldLabel = document.createElement("label");
    fieldLabel.htmlFor = input.id;
    fieldLabel.textContent = label;
    input.setAttribute("aria-label", `${track} ${label}`);
    const apply = document.createElement("button");
    apply.textContent = "Apply";
    apply.setAttribute("aria-label", `Apply ${track} ${label}`);
    field.append(fieldLabel, input, apply);
    field.addEventListener("submit", (event) => {
      event.preventDefault();
      edit(track, parameter, input.valueAsNumber);
    });
    $("kit-fields").append(field);
  }
  updateControls();
}

async function loadPattern(slot, followedSlot = null) {
  if (state.operation || state.transport.playing === true) return;
  if (followedSlot === null) {
    state.follow.pending = null;
    renderFollow();
  }
  const previous = state.pattern;
  state.operation = "load";
  state.kit = null;
  $("pattern-data").hidden = $("kit-panel").hidden = $("kit-controls").hidden = true;
  updateControls();
  $("studio-status").textContent = `Reading pattern ${slot}…`;
  try {
    const pattern = await tool("pattern.read_preview", { slot });
    if (previous?.slot !== pattern.slot || previous.kit !== pattern.kit) {
      state.variation = VARIATIONS[0];
      state.track = TRACKS[0];
    }
    state.pattern = pattern;
    renderPattern();
    state.needsRefresh = false;
    const view = `${pattern.slot}/${pattern.kit}`;
    if (view !== state.chat.view) {
      state.chat = { view, history: [] };
      $("chat-log").replaceChildren();
      $("chat-input").value = "";
    }
  } catch (error) {
    state.pattern = null;
    $("pattern-data").hidden = true;
    $("studio-status").textContent = error.message;
  }

  if (state.pattern && state.transport.playing === true) {
    $("studio-status").textContent = "Stop playback to read the assigned kit.";
  } else if (state.pattern) {
    const number = state.pattern.kit;
    const panelKit = String(number).padStart(3, "0");
    $("studio-status").textContent = `Reading kit ${panelKit}…`;
    try {
      if (!Number.isInteger(number) || number < 1 || number > 128) {
        throw new Error("Pattern kit is outside the range 001–128.");
      }
      const kit = await tool("kit.read_parameters", { slot: number - 1 });
      if (kit.slot !== number - 1) throw new Error("Studio returned a different kit slot.");
      state.kit = kit;
      $("kit-name").textContent = `Kit ${panelKit} ${state.kit.name}`;
      renderFaders();
      renderFields();
      $("kit-panel").hidden = $("kit-controls").hidden = false;
      $("studio-status").textContent = `Pattern ${state.pattern.panel} and kit ${panelKit} loaded.`;
    } catch (error) {
      state.kit = null;
      $("studio-status").textContent = `Could not load kit ${panelKit}. ${error.message}`;
    }
  }
  if (followedSlot !== null && !state.kit && state.transport.playing === true && state.follow.pending === null) {
    state.follow.pending = followedSlot;
    renderFollow();
  }
  finishOperation();
}

function applyKitEdit(result, undo = false) {
  const { track, parameter, after, changed } = result;
  state.kit.tracks[track][parameter] = after;
  if (track === state.track) $(`kit-${parameter}`).value = after;
  if (undo) state.lastEdit = null;
  else if (changed) state.lastEdit = result;
  renderFaders();
}

async function edit(track, parameter, value, undo = false) {
  const { kit, operation, needsRefresh } = state;
  if (operation || state.transport.playing === true || needsRefresh || !kit) return;
  const expect = kit.tracks[track][parameter];
  const label = `${track} ${kit.parameters[parameter].label}`;
  state.operation = "edit";
  updateControls();
  $("studio-status").textContent = `Verifying ${label}…`;
  try {
    const result = await tool("kit.edit_parameter", {
      slot: kit.slot, instrument: track, parameter, value, expect,
    });
    applyKitEdit(result, undo);
    $("studio-status").textContent = result.changed
      ? `${label} ${result.before} → ${result.after} verified.`
      : `${label} is already ${result.after}.`;
  } catch (error) {
    state.needsRefresh = true;
    $("studio-status").textContent = `${error.message} Refresh the pattern before editing.`;
  } finally {
    finishOperation();
  }
}

function addChatMessage(role, text) {
  const [kind, label] = CHAT_ROLES[role];
  const message = document.createElement("div");
  message.className = `msg ${kind}`;
  const sender = document.createElement("strong");
  sender.textContent = label;
  message.append(sender, document.createTextNode(text));
  const log = $("chat-log");
  log.append(message);
  log.scrollTop = log.scrollHeight;
}

function displayedStepValues(pattern) {
  const values = {};
  if (!state.stepEditing) return values;
  for (const [variation, tracks] of Object.entries(pattern.editable_steps || {})) {
    for (const [track, steps] of Object.entries(tracks)) {
      for (const step of steps) {
        if (!isEditableStep(variation, track, step)) continue;
        values[variation] ??= {};
        values[variation][track] ??= {};
        values[variation][track][step] = stepVelocity(variation, track, step);
      }
    }
  }
  return values;
}

async function sendChat() {
  const { operation, needsRefresh, pattern, variation, kit, track, chat } = state;
  const input = $("chat-input");
  const message = input.value.trim();
  if (operation || state.transport.playing === true || needsRefresh || !pattern || !message) return;
  const restoreFocus = document.activeElement === $("chat-send");

  state.operation = "chat";
  input.value = "";
  addChatMessage("user", message);
  updateControls();
  try {
    const steps = displayedStepValues(pattern);
    const { response, data } = await post("/api/chat", {
      message,
      context: {
        pattern_slot: pattern.slot,
        variation,
        kit_slot: kit?.slot ?? null,
        track,
        tracks: kit?.tracks ?? null,
        ...(Object.keys(steps).length > 0 && { steps }),
      },
      history: chat.history,
    });
    if (!response.ok && response.status < 500 && data?.error) {
      addChatMessage("error", data.error);
      return;
    }
    if (!response.ok || typeof data?.reply !== "string" ||
        !Array.isArray(data.edits) || !Array.isArray(data.errors) ||
        typeof data.needs_refresh !== "boolean") {
      throw new Error(data?.error || "Studio did not receive a complete chat result.");
    }
    state.needsRefresh = data.needs_refresh;
    const reply = data.reply.trim();
    if (reply) {
      addChatMessage("assistant", reply);
      const recentReply = Array.from(reply).slice(0, input.maxLength).join("");
      chat.history = [...chat.history, { role: "user", text: message }, { role: "assistant", text: recentReply }]
        .slice(-CHAT_HISTORY_LIMIT);
    }
    for (const result of data.edits) {
      if (!kit || result.slot !== kit.slot ||
          !Object.hasOwn(kit.tracks, result.track) || !Object.hasOwn(kit.parameters, result.parameter)) {
        state.needsRefresh = true;
        addChatMessage("error", "A verified kit edit could not be matched to the displayed kit.");
        continue;
      }
      applyKitEdit(result);
      const label = `${result.track} ${kit.parameters[result.parameter].label}`;
      addChatMessage("edit", result.changed
        ? `${label} ${result.before} → ${result.after}.`
        : `${label} is already ${result.after}.`);
    }
    for (const result of data.pattern_edits || []) {
      try {
        applyStepEdit(result);
        addChatMessage("step", stepEditSummary(result));
      } catch (error) {
        state.needsRefresh = true;
        addChatMessage("error", error.message);
      }
    }
    for (const error of data.errors) addChatMessage("error", error);
  } catch (error) {
    state.needsRefresh = kit !== null || state.stepEditing;
    addChatMessage("error", error.message);
  } finally {
    finishOperation();
    if (restoreFocus && document.activeElement === document.body && !input.readOnly) input.focus();
  }
}

for (let step = 1; step <= 16; step += 1) {
  const heading = document.createElement("span");
  heading.textContent = step;
  heading.dataset.step = step;
  heading.classList.toggle("beat", step % 4 === 1);
  heading.setAttribute("role", "columnheader");
  $("ruler").append(heading);
}

for (const variation of VARIATIONS) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "has";
  button.dataset.variation = variation;
  button.textContent = variation;
  button.setAttribute("aria-label", `Variation ${variation}`);
  button.addEventListener("click", () => {
    if (state.operation) return;
    state.variation = variation;
    renderVariation();
  });
  $("variations").append(button);
}

for (const track of TRACKS) {
  const strip = document.createElement("div");
  strip.className = "strip has";
  strip.dataset.inst = track;
  const button = document.createElement("button");
  button.type = "button";
  button.className = "ibtn";
  button.textContent = track;
  button.addEventListener("click", () => {
    if (state.operation || track === state.track) return;
    state.track = track;
    renderFaders();
    renderFields();
  });
  const fader = document.createElement("div");
  fader.className = "fader";
  fader.setAttribute("aria-hidden", "true");
  for (const part of ["track", "lit-strip", "cap"]) {
    const div = document.createElement("div");
    div.className = part;
    fader.append(div);
  }
  strip.append(button, fader);
  $("strips").append(strip);
}

$("pattern-picker").addEventListener("submit", (event) => {
  event.preventDefault();
  loadPattern($("pattern-slot").value);
});
$("pattern-refresh").addEventListener("click", () => loadPattern(state.pattern.panel));
$("pattern-undo").addEventListener("click", () => {
  const lastEdit = undoableStepEdit();
  if (lastEdit) editStep(lastEdit.variation, lastEdit.track, lastEdit.step, lastEdit.before, true);
});
$("kit-undo").addEventListener("click", () => {
  const lastEdit = undoableEdit();
  if (lastEdit) edit(lastEdit.track, lastEdit.parameter, lastEdit.before, true);
});
$("chat-input").addEventListener("input", updateControls);
$("chat-form").addEventListener("submit", (event) => {
  event.preventDefault();
  sendChat();
});
connectTransport();
loadCapabilities();
loadCurrentPattern();
