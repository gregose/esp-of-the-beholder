// SPDX-License-Identifier: GPL-3.0-or-later
import { loadBuild, loadLocal, requireCheck } from "./firmware.js";
import { makeDevice, prepare } from "./device.js";

const byId = id => document.getElementById(id);
const action = byId("action");
const modes = byId("modes");
const cancel = byId("cancel");
const model = byId("confirm");
const erase = byId("erase");
const rooms = document.querySelectorAll(".map li");
const supported = Boolean(window.isSecureContext && navigator.serial?.requestPort && window.self === window.top);
let build, device, prepared, retry;
let mode;
let room = 0;
let busy = false;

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
  byId("status").textContent = message;
  byId("status").classList.toggle("error", error);
}

function progress(done, total) {
  byId("meter").hidden = false;
  byId("progress").max = total;
  byId("progress").value = done;
  byId("count").textContent = `${done.toLocaleString()} / ${total.toLocaleString()} ${room === 2 ? "compressed bytes sent" : "bytes read"}`;
}

function confirm() {
  action.disabled = !mode || busy || Boolean(prepared && (!model.checked || (mode === "install" && !erase.checked)));
}

function controls() {
  const ready = Boolean(prepared);
  const full = mode === "install";
  modes.disabled = busy || ready || Boolean(retry);
  cancel.hidden = busy || !ready;
  byId("model").hidden = !ready || busy;
  byId("loss").hidden = !ready || busy || !full;
  byId("instructions").hidden = !build.digest || busy || room !== 0;
  action.hidden = busy;
  action.classList.toggle("danger", full && ready);
  action.textContent = ready
    ? (full ? "Erase onboard saves and settings and install" : "Update firmware")
    : (retry ? "Reconnect for app-only retry" : "Connect handheld");
  confirm();
}

function start() {
  stage(0);
  status(mode === "app" ? "Save your game before connecting. USB can restart the board." : "");
  controls();
}

async function close() {
  const connection = device;
  device = prepared = null;
  model.checked = erase.checked = false;
  if (connection) await connection.close();
}

async function connect() {
  stage(0);
  status("Select the ESP32-P4 USB-to-UART port.");
  const port = await navigator.serial.requestPort();
  device = makeDevice(port);
  stage(1);
  status("Checking device…");
  prepared = await prepare(device, build, mode, progress, retry);
  byId("meter").hidden = true;
  if (prepared.installed?.current) {
    await close();
    status("Already up to date. Power-cycle to play.");
    return;
  }
  const { revision, installed } = prepared;
  const identity = `ESP32-P4 v${Math.floor(revision / 100)}.${revision % 100} · 32 MB`;
  status(installed && !retry ? `${identity} · Installed: ${installed.revision}` : identity);
}

async function write() {
  await prepared.flash(model.checked, erase.checked, receipt => {
    retry = receipt;
    stage(2);
    status("Writing firmware… Keep USB connected.");
  }, () => {
    stage(3);
    status("Verifying…");
  });
  retry = null;
  byId("meter").hidden = true;
  status("Restarting…");
  let boot;
  try {
    boot = await device.restart(build.manifest.revision);
  } catch (error) {
    status(`Write verified. Startup unconfirmed: ${error.message} Check the screen.`, true);
    return;
  }
  if (boot === "ready") status(mode === "app" ? "Update complete." : "Installation complete.");
  else if (boot === "revision") status("New build detected. Check the screen for the game selector.");
  else status("Write verified. Startup unconfirmed. Check the screen.");
}

async function run(operation) {
  if (busy) return;
  busy = true;
  controls();
  try {
    await operation();
  } catch (error) {
    if (room === 0 && error.name === "NotFoundError") {
      status("No port selected.");
    } else {
      const advice = retry ? " Keep this tab open and reconnect the same board to retry."
        : room >= 2 ? " The board may not boot. See USB help." : " Nothing written.";
      status(`${room >= 2 ? "Write not verified. " : ""}${error.message}${advice}`, true);
    }
    prepared = null;
  } finally {
    if (operation === write || !prepared) {
      try {
        await close();
      } catch (error) {
        status(`${byId("status").textContent} Could not close USB: ${error.message}`, true);
      }
    }
    busy = false;
    controls();
  }
}

model.onchange = erase.onchange = confirm;
action.onclick = () => run(prepared ? write : connect);
cancel.onclick = () => run(async () => {
  await close();
  start();
  status("Disconnected. Power-cycle to play.");
});
modes.onchange = event => {
  mode = event.target.value;
  if (build && !action.hidden) start();
};
window.addEventListener("beforeunload", event => {
  if (busy || retry) event.preventDefault();
});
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
  const { manifest, folder } = build;
  byId("offered").textContent = `USB-to-UART · Debug ${manifest.revision.slice(0, 12)}`;
  if (supported) start();
  if (build.digest) {
    byId("instructions").textContent = "Compare checksum";
    byId("local-info").textContent = `Build: ${manifest.revision} · Manifest SHA-256: ${build.digest}`;
    return;
  }
  const repo = "https://github.com/gregose/esp-of-the-beholder";
  byId("source").href = `${repo}/tree/${manifest.revision}`;
  byId("source").textContent = `Source at ${manifest.revision.slice(0, 12)}`;
  byId("manifest").href = folder + "manifest.json";
  for (const key of ["app", "install"]) {
    const file = manifest.files[key];
    byId(key).href = folder + file.path;
    byId(`${key}-hash`).textContent = `${file.size.toLocaleString()} bytes · SHA-256 ${file.sha256}`;
  }
  byId("files").hidden = false;
}

async function init() {
  stage(0);
  for (const input of modes.elements) input.checked = false;
  byId("copy").hidden = supported;
  if (!supported) status("USB requires desktop Chrome or Edge over HTTPS or localhost.");
  build = await loadBuild(get);
  if (build) {
    offer();
    return;
  }
  byId("private").hidden = byId("instructions").hidden = false;
  if (!supported) return;
  status("Select manifest.json, app.bin and install.bin together.");
  const access = byId("access");
  const picker = byId("picker");
  access.hidden = false;
  access.onclick = () => picker.click();
  picker.onchange = async () => {
    access.disabled = true;
    status("Checking files…");
    try {
      build = await loadLocal(picker.files);
      access.hidden = true;
      offer();
    } catch (error) {
      status(error instanceof SyntaxError ? "Invalid manifest.json. Extract a fresh build." : error.message, true);
      picker.value = "";
      access.disabled = false;
    }
  };
}

init().catch(error => status(`Installer unavailable: ${error.message}`, true));
