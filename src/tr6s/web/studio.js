const $ = (id) => document.getElementById(id);
const TRACKS = ["BD", "SD", "LT", "HC", "CH", "OH"];
const VARIATIONS = ["A", "B", "C", "D", "E", "F", "G", "H"];
const SCALE_LABELS = { "8T": "8th triplet", "16T": "16th triplet", "16": "16th", "32": "32nd" };
const state = {
  pattern: null,
  kit: null,
  variation: "A",
  track: "BD",
  lastEdit: null,
  busy: false,
  needsRefresh: false,
};

async function tool(name, args) {
  const response = await fetch("/api/tool", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name, args }),
  });
  const data = await response.json().catch(() => null);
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
  const { busy, needsRefresh, pattern, kit } = state;
  const lastEdit = undoableEdit();
  $("pattern-load").disabled = $("pattern-slot").disabled = busy;
  $("pattern-refresh").disabled = busy || !pattern;
  $("kit-controls").disabled = busy || needsRefresh || !kit;
  $("kit-undo").disabled = !lastEdit;
  $("kit-undo").title = lastEdit ? `Restore ${lastEdit.track} ${kit.parameters[lastEdit.parameter].label}` : "";
  for (const button of document.querySelectorAll("#strips button")) {
    button.disabled = busy;
  }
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
  if (state.busy) return;
  const previous = state.pattern;
  state.busy = true;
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
      state.needsRefresh = false;
      $("kit-panel").hidden = $("kit-controls").hidden = false;
      $("studio-status").textContent = `Pattern ${state.pattern.panel} and kit ${panelKit} loaded.`;
    } catch (error) {
      state.kit = null;
      $("studio-status").textContent = `Could not load kit ${panelKit}. ${error.message}`;
    }
  }
  state.busy = false;
  updateControls();
}

async function edit(track, parameter, value, undo = false) {
  const { kit, busy, needsRefresh } = state;
  if (busy || needsRefresh || !kit) return;
  const expect = kit.tracks[track][parameter];
  const label = `${track} ${kit.parameters[parameter].label}`;
  state.busy = true;
  updateControls();
  $("studio-status").textContent = `Verifying ${label}…`;
  try {
    const result = await tool("kit.edit_parameter", {
      slot: kit.slot, instrument: track, parameter, value, expect,
    });
    kit.tracks[track][parameter] = result.after;
    if (track === state.track) $(`kit-${parameter}`).value = result.after;
    if (undo) state.lastEdit = null;
    else if (result.changed) state.lastEdit = result;
    renderFaders();
    $("studio-status").textContent = result.changed
      ? `${label} ${result.before} → ${result.after} verified.`
      : `${label} is already ${result.after}.`;
  } catch (error) {
    state.needsRefresh = true;
    $("studio-status").textContent = `${error.message} Refresh the pattern before editing.`;
  } finally {
    state.busy = false;
    updateControls();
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
    if (track === state.track) return;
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
