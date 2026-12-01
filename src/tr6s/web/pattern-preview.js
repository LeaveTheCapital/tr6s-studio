const picker = document.getElementById("pattern-picker");
const slot = document.getElementById("pattern-slot");
const load = document.getElementById("pattern-load");
const statusLabel = document.getElementById("pattern-status");
const details = document.getElementById("pattern-data");
const variations = document.getElementById("pattern-variations");
const grid = document.getElementById("pattern-grid");

const scaleLabels = { "8T": "8th triplet", "16T": "16th triplet", "16": "16th", "32": "32nd" };
let preview;

function showVariation(variation) {
  for (const button of variations.children) {
    button.setAttribute("aria-pressed", String(button.textContent === variation));
  }
  const body = grid.tBodies[0];
  body.replaceChildren();
  for (const [track, velocities] of Object.entries(preview.velocities[variation])) {
    const row = body.insertRow();
    const heading = document.createElement("th");
    heading.scope = "row";
    heading.textContent = track;
    row.append(heading);
    for (const velocity of velocities) {
      const cell = row.insertCell();
      cell.textContent = velocity || "·";
      cell.classList.toggle("has-step", velocity > 0);
    }
  }
}

function showPattern() {
  document.getElementById("pattern-name").textContent = `${preview.panel} ${preview.name}`;
  const scale = scaleLabels[preview.scale] ?? `scale ${preview.scale}`;
  const shuffle = preview.shuffle > 0 ? `+${preview.shuffle}` : preview.shuffle;
  document.getElementById("pattern-detail").textContent =
    `${preview.tempo.toFixed(1)} BPM · ${scale} · Shuffle ${shuffle}`;

  const kit = document.getElementById("pattern-kit");
  kit.hidden = preview.kit < 1 || preview.kit > 128;
  kit.textContent = `Kit ${String(preview.kit).padStart(3, "0")}`;
  kit.href = `/?kit=${preview.kit}`;

  variations.replaceChildren();
  for (const variation of Object.keys(preview.velocities)) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = variation;
    button.setAttribute("aria-label", `Variation ${variation}`);
    button.addEventListener("click", () => showVariation(variation));
    variations.append(button);
  }
  showVariation(Object.keys(preview.velocities)[0]);
  details.hidden = false;
}

for (let step = 1; step <= 16; step += 1) {
  const heading = document.createElement("th");
  heading.scope = "col";
  heading.textContent = step;
  grid.tHead.rows[0].append(heading);
}

picker.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (load.disabled) return;
  load.disabled = slot.disabled = true;
  details.hidden = true;
  statusLabel.textContent = "Reading pattern…";
  try {
    const response = await fetch("/api/tool", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: "pattern.read_preview", args: { slot: slot.value } }),
    });
    const data = await response.json();
    if (!response.ok || data.error) throw new Error(data.error || `HTTP ${response.status}`);
    preview = data.result;
    showPattern();
    statusLabel.textContent = `Pattern ${preview.panel} loaded.`;
  } catch (error) {
    statusLabel.textContent = error.message;
  } finally {
    load.disabled = slot.disabled = false;
  }
});
