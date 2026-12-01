const $ = (id) => document.getElementById(id);
const TRACKS = ["BD", "SD", "LT", "HC", "CH", "OH"];
const VARIATIONS = ["A", "B", "C", "D", "E", "F", "G", "H"];
const SCALE_LABELS = { "8T": "8th triplet", "16T": "16th triplet", "16": "16th", "32": "32nd" };
const CHAT_HISTORY_LIMIT = 12;
const CHAT_ROLES = {
  user: ["you", "You"],
  assistant: ["bot", "Codex"],
  edit: ["", "Verified kit edit"],
  error: ["err", "Error"],
};
const state = {
  pattern: null,
  kit: null,
  variation: "A",
  track: "BD",
  lastEdit: null,
  operation: null,
  needsRefresh: false,
  chat: { view: null, history: [] },
};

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
      const cell = document.createElement("div");
      cell.className = velocity > 0 ? "cell on" : "cell";
      cell.dataset.step = index + 1;
      cell.textContent = velocity || "·";
      cell.setAttribute("role", "cell");
      cell.setAttribute("aria-label", velocity ? String(velocity) : "Rest");
      row.append(cell);
    }
    $("grid").append(row);
  }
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

function updateControls() {
  const { operation, needsRefresh, pattern, kit } = state;
  const busy = operation !== null;
  const lastEdit = undoableEdit();
  $("pattern-load").disabled = $("pattern-slot").disabled = busy;
  $("pattern-refresh").disabled = busy || !pattern;
  $("kit-controls").disabled = busy || needsRefresh || !kit;
  $("kit-undo").disabled = busy || needsRefresh || !lastEdit;
  $("kit-undo").title = lastEdit ? `Restore ${lastEdit.track} ${kit.parameters[lastEdit.parameter].label}` : "";
  for (const button of document.querySelectorAll("#variations button, #strips button")) {
    button.disabled = busy;
  }

  $("chat-input").readOnly = busy || needsRefresh || !pattern;
  $("chat-send").disabled = $("chat-input").readOnly || !$("chat-input").value.trim();
  let chatStatus = "";
  if (operation === "chat") chatStatus = "Waiting for Codex…";
  else if (busy) chatStatus = "Waiting for Studio…";
  else if (needsRefresh && pattern) chatStatus = "Refresh the pattern to continue.";
  else if (!pattern) chatStatus = "Load a pattern to chat with Codex.";
  else if (!kit) chatStatus = "Kit unavailable. You can ask Codex about the pattern.";
  if ($("chat-status").textContent !== chatStatus) $("chat-status").textContent = chatStatus;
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

async function loadPattern(slot) {
  if (state.operation) return;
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

  if (state.pattern) {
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
  state.operation = null;
  updateControls();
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
  if (operation || needsRefresh || !kit) return;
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
    state.operation = null;
    updateControls();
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

async function sendChat() {
  const { operation, needsRefresh, pattern, variation, kit, track, chat } = state;
  const input = $("chat-input");
  const message = input.value.trim();
  if (operation || needsRefresh || !pattern || !message) return;
  const restoreFocus = document.activeElement === $("chat-send");

  state.operation = "chat";
  input.value = "";
  addChatMessage("user", message);
  updateControls();
  try {
    const { response, data } = await post("/api/chat", {
      message,
      context: {
        pattern_slot: pattern.slot,
        variation,
        kit_slot: kit?.slot ?? null,
        track,
        tracks: kit?.tracks ?? null,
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
    for (const error of data.errors) addChatMessage("error", error);
  } catch (error) {
    state.needsRefresh = kit !== null;
    addChatMessage("error", error.message);
  } finally {
    state.operation = null;
    updateControls();
    if (restoreFocus && document.activeElement === document.body && !input.readOnly) input.focus();
  }
}

for (let step = 1; step <= 16; step += 1) {
  const heading = document.createElement("span");
  heading.textContent = step;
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
$("kit-undo").addEventListener("click", () => {
  const lastEdit = undoableEdit();
  if (lastEdit) edit(lastEdit.track, lastEdit.parameter, lastEdit.before, true);
});
$("chat-input").addEventListener("input", updateControls);
$("chat-form").addEventListener("submit", (event) => {
  event.preventDefault();
  sendChat();
});
