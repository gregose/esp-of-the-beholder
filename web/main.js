// SPDX-License-Identifier: GPL-3.0-or-later
import { loadBuild, requireCheck } from "./firmware.js";
import { loadInstallerZip } from "./installer_zip.js";
import { FAST_BAUD, makeDevice, prepare } from "./device.js";
import { SerialTrace } from "./serial_trace.js";
import { lightTorches, openTreasure } from "./torches.js";

const byId = id => document.getElementById(id);
const action = byId("action");
const modes = byId("modes");
const back = byId("back");
const access = byId("access");
const picker = byId("picker");
const repository = byId("source").href;
const erase = byId("erase");
const rooms = document.querySelectorAll(".map li");
const PORT_HINT = "Use the upper USB-C port, farthest from the power LED.";
const SELECT = 0, CONNECT = 1, CHECK = 2, WRITE = 3, VERIFY = 4;
const supported = Boolean(window.isSecureContext && navigator.serial?.requestPort && window.self === window.top);
const debug = new URLSearchParams(location.search).get("debug") === "1";
const copyTrace = byId("copy-trace");
const showTrace = byId("show-trace");
const output = byId("trace");
let trace;
let build, device, prepared, retry;
let mode;
let room = SELECT;
let busy = false;
let transferStarted, waiting;
let stopReward;

async function get(path) {
  const url = new URL(path, document.baseURI);
  const response = await fetch(url, {
    mode: "same-origin", credentials: "omit", redirect: "error", cache: "no-store",
  });
  requireCheck(response.ok, `Couldn’t load ${path.split("/").pop()}. Reload the page.`);
  return new Uint8Array(await response.arrayBuffer());
}

function stage(index) {
  room = index;
  rooms.forEach((li, i) => {
    li.classList.toggle("lit", i <= index);
    if (i === index) li.setAttribute("aria-current", "step");
    else li.removeAttribute("aria-current");
  });
  byId("meter").hidden = true;
}

function status(message, error = false) {
  clearTimeout(waiting);
  byId("meter").hidden = true;
  byId("status").textContent = message;
  byId("status").classList.toggle("error", error);
}

function linkSpeed() {
  return `${device.baudrate} baud${device.baudrate === FAST_BAUD ? "" : " (fallback)"}`;
}

function expandTrace(open) {
  output.hidden = !open;
  showTrace.setAttribute("aria-expanded", String(open));
  showTrace.textContent = open ? "Hide USB trace" : "Show USB trace";
}

function renderTrace() {
  output.textContent = trace.lines.join("\n");
  copyTrace.hidden = showTrace.hidden = !output.textContent;
  const message = output.textContent ? "USB trace stays in this tab." : "Collecting USB trace…";
  if (byId("trace-status").textContent !== message) byId("trace-status").textContent = message;
}

byId("diagnostics").hidden = !debug;
showTrace.onclick = () => expandTrace(output.hidden);
copyTrace.onclick = async () => {
  const text = output.textContent;
  try {
    await navigator.clipboard.writeText(text);
    if (output.textContent === text) byId("trace-status").textContent = "Trace copied.";
  } catch {
    expandTrace(true);
    output.focus();
    window.getSelection().selectAllChildren(output);
    byId("trace-status").textContent = "Press Ctrl+C or ⌘C to copy the selected trace.";
  }
};

function progress(done, total) {
  clearTimeout(waiting);
  if (!done) transferStarted = performance.now();
  const elapsed = performance.now() - transferStarted;
  const rate = done && elapsed > 0 ? `${(done * 1000 / elapsed / 1024).toFixed(1)} KiB/s avg` : "Measuring…";
  if (trace) {
    trace.transfer(done, total, elapsed, rate);
    renderTrace();
  }
  byId("meter").hidden = false;
  byId("progress").max = total;
  byId("progress").value = done;
  byId("count").textContent = `${done.toLocaleString()} / ${total.toLocaleString()} compressed bytes sent`;
  byId("speed").textContent = `${linkSpeed()} · ${rate}`;
  const estimate = byId("estimate");
  if (done === total) {
    estimate.textContent = "Finishing the write…";
  } else if (elapsed < 5000 || !done) {
    estimate.textContent = "Keep USB connected.";
  } else {
    const minutes = Math.ceil(elapsed * (total - done) / done / 60000);
    estimate.textContent = minutes > 1 ? `About ${minutes} min of transfer left.` : "Less than a minute of transfer left.";
  }
  if (done < total) {
    waiting = setTimeout(() => {
      estimate.textContent = "Waiting for the board… Keep USB connected.";
    }, 3000);
  }
}

function updateAction() {
  action.disabled = action.hidden || !mode || (prepared && mode === "install" && !erase.checked);
}

function controls() {
  const ready = Boolean(prepared);
  const full = mode === "install";
  const needsClose = Boolean(device) && !ready;
  const choosing = room === CONNECT && !retry && !needsClose;
  const canReturn = !retry && (room >= CHECK || !build.folder);
  modes.hidden = modes.disabled = busy || !choosing;
  back.hidden = busy || (!device && !canReturn);
  back.textContent = needsClose ? "Disconnect" : room >= WRITE ? "Start over" : "Back";
  byId("loss").hidden = !ready || busy || !full;
  action.hidden = busy || needsClose || !(choosing || ready || retry);
  byId("commands").hidden = back.hidden && action.hidden;
  action.classList.toggle("danger", full && ready);
  byId("action-label").textContent = ready
    ? (full ? "Erase saves & install" : "Update firmware")
    : (retry ? "Reconnect for app-only retry" : "Connect handheld");
  updateAction();
}

function resetChoices() {
  mode = null;
  for (const input of modes.elements) input.checked = false;
  erase.checked = false;
}

function chooseMode() {
  resetChoices();
  stage(CONNECT);
  status(PORT_HINT);
}

async function close() {
  prepared = null;
  erase.checked = false;
  if (device) await device.close();
  device = null;
}

async function goBack() {
  const reselect = room === CONNECT && !device && !retry && !build.folder;
  await close();
  stopReward?.();
  stopReward = null;
  if (retry) {
    stage(CONNECT);
    status("Keep this tab open. Reconnect the same board to retry.");
    return;
  }
  if (reselect) {
    resetChoices();
    build = null;
    byId("offered").textContent = "";
    byId("version").hidden = true;
    byId("source").href = repository;
    stage(SELECT);
    status("");
  } else {
    chooseMode();
  }
}

async function connect() {
  erase.checked = false;
  stage(CONNECT);
  status("Select the ESP32-P4 serial port.");
  if (debug) {
    trace = new SerialTrace();
    expandTrace(false);
    renderTrace();
  }
  const port = await navigator.serial.requestPort();
  device = makeDevice(port, trace);
  stage(CHECK);
  status("Identifying the board and flash…");
  prepared = await prepare(device, build, mode, progress, retry, status);
  trace?.lines.push(`${mode === "app" ? "Update (partition checked)" : "First-time install"}: preflight passed at ${device.baudrate} baud`);
  const { revision } = prepared;
  const identity = `ESP32-P4 v${Math.floor(revision / 100)}.${revision % 100} · 32 MB · ${linkSpeed()}`;
  status(mode === "app" ? `${identity}. Update assumes a compatible installation.` : identity);
}

async function write() {
  status("Rechecking the board before writing…");
  await prepared.flash(erase.checked, receipt => {
    retry = receipt;
    if (trace) {
      trace.startWrite();
      renderTrace();
    }
    stage(WRITE);
    status("Writing firmware…");
  }, () => {
    stage(VERIFY);
    status(`Verifying the checksum on the board at ${linkSpeed()}… Keep USB connected.`);
  });
  if (trace) {
    trace.lines.push("Verification: checksum matched");
    renderTrace();
  }
  retry = null;
  status("Restarting…");
  let boot;
  try {
    boot = await device.restart(build.manifest.revision);
  } catch (error) {
    trace?.failure("Startup unconfirmed", error);
    status(`Write verified. Startup unconfirmed: ${error.message} Check the screen.`, true);
    return;
  }
  if (boot === "ready") status(mode === "app" ? "Update complete." : "Installation complete.");
  else if (boot === "revision") status("New build detected. Check the screen for the game selector.");
  else status("Write verified. Startup unconfirmed. Check the screen.");
  return boot;
}

async function run(operation) {
  if (busy || !build) return;
  busy = true;
  controls();
  let result;
  try {
    result = await operation();
  } catch (error) {
    if (trace && operation === goBack) trace.failure("USB close", error);
    else if (trace && (!trace.lines.length || trace.identified || device?.step === "USB close")) {
      trace.failure(device?.step ?? "Port selection", error);
      if (room === WRITE) trace.lines.push("Verification: not started");
    }
    if (operation === goBack) {
      status(`Could not close USB: ${error.message}`, true);
    } else if (room === CONNECT && error.name === "NotFoundError") {
      status(retry ? "No port selected. Reconnect the same board to retry." : "No port selected.");
    } else {
      const advice = retry ? " Keep this tab open and reconnect the same board to retry."
        : room >= WRITE ? " The board may not boot. See USB help." : " Nothing written.";
      const checkpoint = device ? `${device.checkpoint}: ` : "";
      status(`${room >= WRITE ? "Write not verified. " : ""}${checkpoint}${error.message}${advice}`, true);
    }
    prepared = null;
  } finally {
    byId("meter").hidden = true;
    if (operation !== goBack && (operation === write || !prepared)) {
      try {
        await close();
      } catch (error) {
        trace?.failure("USB close", error);
        status(`${byId("status").textContent} Could not close USB: ${error.message}`, true);
      }
    }
    busy = false;
    if (trace) renderTrace();
    if (build) controls();
    else selectFirmware();
    if (operation === goBack && !device && !retry) (build ? modes.elements[0] : access).focus({ preventScroll: true });
    else if (trace && operation === connect) copyTrace.focus({ preventScroll: true });
    else if (prepared) (mode === "install" ? erase : action).focus({ preventScroll: true });
  }
  if (operation === write && result === "ready" && !device) stopReward = openTreasure(byId("reward"));
}

erase.onchange = updateAction;
action.onclick = () => {
  if (!action.disabled) run(prepared ? write : connect);
};
back.onclick = () => {
  if (!back.hidden) run(goBack);
};
modes.onchange = event => {
  if (modes.disabled) return;
  mode = event.target.value;
  status(mode === "app" ? "Save first. Update needs a compatible installation." : PORT_HINT);
  updateAction();
};
window.addEventListener("beforeunload", event => {
  if (busy || retry) event.preventDefault();
});
for (const link of document.querySelectorAll("nav a")) {
  link.onkeydown = event => {
    if (event.key === "Enter") link.classList.add("pressed");
  };
  link.onkeyup = link.onblur = () => link.classList.remove("pressed");
}
byId("copy").onclick = async () => {
  const url = new URL("#gate", document.baseURI).href;
  try {
    await navigator.clipboard.writeText(url);
    byId("copied").textContent = "Link copied.";
  } catch {
    byId("copied").textContent = `Copy this address: ${url}`;
  }
};

function offer() {
  const { manifest, folder, release } = build;
  byId("offered").textContent = `Current firmware: ${release} · ${manifest.revision.slice(0, 12)}`;
  byId("source").href = `${repository}/tree/${manifest.revision}`;
  byId("release").textContent = release;
  byId("release").href = `${repository}/releases/tag/${release}`;
  byId("version").hidden = false;
  if (supported) {
    chooseMode();
    controls();
  }
  if (!folder) return;
  byId("manifest").href = folder + "manifest.json";
  for (const key of ["app", "install"]) {
    const file = manifest.files[key];
    byId(key).href = folder + file.path;
    byId(key).textContent = file.path;
    byId(`${key}-hash`).textContent = `${file.size.toLocaleString()} bytes · SHA-256 ${file.sha256}`;
  }
  byId("files").hidden = false;
}

function selectFirmware() {
  access.hidden = byId("treasure").hidden = false;
  access.disabled = false;
}

access.onclick = () => picker.click();
picker.onchange = async () => {
  const [file] = picker.files;
  picker.value = "";
  if (!file || busy || access.hidden) return;
  busy = access.disabled = true;
  status("Checking firmware…");
  try {
    build = await loadInstallerZip(file);
  } catch (error) {
    status(error instanceof SyntaxError ? "Invalid build metadata. Download a fresh ZIP." : error.message, true);
    access.disabled = false;
    return;
  } finally {
    busy = false;
  }
  access.hidden = byId("treasure").hidden = true;
  offer();
  modes.elements[0].focus({ preventScroll: true });
};

async function init() {
  stage(SELECT);
  resetChoices();
  byId("copy").hidden = supported;
  if (!supported) status("USB requires desktop Chrome or Edge over HTTPS or localhost.");
  build = await loadBuild(get);
  if (build) {
    offer();
    return;
  }
  byId("private").hidden = false;
  if (supported) selectFirmware();
}

init().catch(error => status(`Installer unavailable: ${error.message}`, true));
lightTorches();
