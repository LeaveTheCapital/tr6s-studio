const picker = document.getElementById("kit-picker");
const kitNumber = document.getElementById("kit-number");
const loadButton = document.getElementById("kit-load");
const controls = document.getElementById("kit-controls");
const nameLabel = document.getElementById("kit-name");
const trackRows = document.getElementById("kit-tracks");
const undoButton = document.getElementById("kit-undo");
const status = document.getElementById("kit-status");

const parameters = {
  tune: { label: "Tune", min: -128, max: 127 },
  decay: { label: "Decay", min: 0, max: 255 },
};

let kit = null;
let lastEdit = null;
let busy = false;
let needsReload = false;

async function tool(name, args) {
  const response = await fetch("/api/tool", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name, args }),
  });
  const data = await response.json();
  if (!response.ok || data.error) throw new Error(data.error || `HTTP ${response.status}`);
  return data.result;
}

function updateControls() {
  loadButton.disabled = busy;
  kitNumber.disabled = busy;
  controls.hidden = kit === null;
  controls.disabled = busy || needsReload;
  undoButton.disabled = !lastEdit || lastEdit.slot !== kit?.slot;
}

function renderTracks() {
  nameLabel.textContent = `${String(kit.panel).padStart(3, "0")} ${kit.name}`;
  trackRows.replaceChildren();
  for (const [track, values] of Object.entries(kit.tracks)) {
    const row = trackRows.insertRow();
    const heading = document.createElement("th");
    heading.scope = "row";
    heading.textContent = track;
    row.append(heading);
    for (const [parameter, { label, min, max }] of Object.entries(parameters)) {
      const cell = row.insertCell();
      const input = document.createElement("input");
      input.id = `kit-${track}-${parameter}`;
      input.type = "number";
      input.min = min;
      input.max = max;
      input.required = true;
      input.value = values[parameter];
      input.setAttribute("aria-label", `${track} ${label}`);
      const apply = document.createElement("button");
      apply.type = "button";
      apply.textContent = "Apply";
      apply.setAttribute("aria-label", `Apply ${track} ${label}`);
      apply.addEventListener("click", () => {
        if (input.reportValidity()) edit(track, parameter, input.valueAsNumber);
      });
      cell.append(input, apply);
    }
  }
}

picker.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (busy) return;
  const slot = kitNumber.valueAsNumber - 1;
  busy = true;
  updateControls();
  status.textContent = "Reading kit…";
  try {
    kit = await tool("kit.read_parameters", { slot });
    needsReload = false;
    renderTracks();
    status.textContent = "Kit loaded.";
  } catch (error) {
    kit = null;
    status.textContent = error.message;
  } finally {
    busy = false;
    updateControls();
  }
});

async function edit(track, parameter, value, undo = null) {
  if (busy || needsReload || !kit) return;
  const expect = undo ? undo.after : kit.tracks[track][parameter];
  busy = true;
  updateControls();
  const label = `${track} ${parameters[parameter].label}`;
  status.textContent = `Verifying ${label}…`;
  try {
    const result = await tool("kit.edit_parameter", {
      slot: kit.slot, instrument: track, parameter, value, expect,
    });
    kit.tracks[track][parameter] = result.after;
    document.getElementById(`kit-${track}-${parameter}`).value = result.after;
    if (undo) lastEdit = null;
    else if (result.changed) lastEdit = result;
    status.textContent = result.changed
      ? `${label} ${result.before} → ${result.after} verified.`
      : `${label} is already ${result.after}.`;
  } catch (error) {
    needsReload = true;
    status.textContent = `${error.message} Load the kit again before editing.`;
  } finally {
    busy = false;
    updateControls();
  }
}

undoButton.addEventListener("click", () => {
  if (lastEdit && lastEdit.slot === kit?.slot) {
    edit(lastEdit.track, lastEdit.parameter, lastEdit.before, lastEdit);
  }
});
