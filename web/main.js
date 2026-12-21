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
let build, device, prepared, retry;
let mode;
let room = 0;
let busy = false;

async function get(path) {
  const url = new URL(path, document.baseURI);
  const response = await fetch(url, {
    mode: "same-origin", credentials: "omit", redirect: "error", cache: "no-store",
  });
  requireCheck(response.ok, `Cannot load ${path}. Check the installer and try again.`);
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
  action.hidden = busy;
  action.classList.toggle("danger", full && ready);
  action.textContent = ready
    ? (full ? "Erase onboard saves and settings and install" : "Update firmware · Keep saves")
    : (retry ? "Reconnect for app-only retry" : "Connect handheld");
  confirm();
}

function start() {
  stage(0);
  const message = mode ? "Connect USB-to-UART with a data cable to check the board without writing."
    : "Choose an installation type to connect. Checking the board won’t write to it.";
  status(build.digest ? `Files verified locally. Compare the manifest SHA-256 under Builds & licenses with your Actions run. ${message}` : message);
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
  status(mode === "app" ? "Checking chip, layout, engine data and app. This can take several minutes."
    : "Checking chip and flash, then verifying the full download.");
  prepared = await prepare(device, build, mode, progress, retry);
  byId("meter").hidden = true;
  if (prepared.installed?.current) {
    await close();
    status("Already up to date. No write needed. Power-cycle to play.");
    return;
  }
  const { revision, installed } = prepared;
  const identity = `ESP32-P4 v${Math.floor(revision / 100)}.${revision % 100} · 32 MB.`;
  status(installed ? `${identity} Installed: ${installed.revision}. Verified app download. Only the app will change.`
    : `${identity} Verified full image. This will replace all onboard data.`);
}

async function write() {
  await prepared.flash(model.checked, erase.checked, receipt => {
    retry = receipt;
    stage(2);
    status("Writing firmware. Keep USB connected.");
  }, () => {
    stage(3);
    status("Verifying flash against the download. Keep USB connected.");
  });
  retry = null;
  byId("meter").hidden = true;
  status("Write verified. Restarting and checking startup…");
  let boot;
  try {
    boot = await device.restart(build.manifest.revision);
  } catch (error) {
    status(`Write verified. Restart not confirmed: ${error.message} Check the handheld for the game selector.`, true);
    return;
  }
  status(boot === "ready" ? "Write verified. The way is clear. Choose your quest."
    : boot === "revision" ? "Write verified. Expected build detected, but startup wasn’t confirmed. Check the handheld."
      : "Write verified. Check the handheld for the game selector.");
}

async function run(operation) {
  if (busy) return;
  busy = true;
  controls();
  try {
    await operation();
  } catch (error) {
    const prefix = room < 2 ? "No write started." : "Write not verified. The handheld may not boot.";
    const advice = retry ? " Keep this tab open and reconnect the same board for an app-only retry."
      : " See USB help.";
    status(`${prefix} ${error.name === "NotFoundError" ? "No port selected." : error.message}${advice}`, true);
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
  status("Disconnected without writing. Power-cycle to play.");
});
modes.onchange = event => {
  mode = event.target.value;
  byId("intro").textContent = mode === "app" ? "Save first. Only the app changes. Connecting USB can restart the handheld."
    : "For a new board only. Installation erases onboard data, not the microSD card. USB can restart the handheld.";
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
  byId("offered").textContent = `Available: ${manifest.revision.slice(0, 12)} · Debug`;
  if (!window.isSecureContext || !navigator.serial?.requestPort || window.self !== window.top) {
    status("To connect, open this page directly in desktop Chrome or Edge over HTTPS or localhost.");
  } else {
    start();
  }
  if (build.digest) {
    byId("local-info").textContent = `Selected build: ${manifest.revision} · Manifest SHA-256: ${build.digest}. See install.txt and GPL.txt in the extracted installer.`;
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
  byId("copy").hidden = Boolean(window.isSecureContext && navigator.serial?.requestPort && window.self === window.top);
  build = await loadBuild(get);
  if (build) {
    offer();
    return;
  }
  byId("private").hidden = byId("instructions").hidden = false;
  if (!window.isSecureContext || !navigator.serial?.requestPort || window.self !== window.top) {
    status("Open this page directly in desktop Chrome or Edge over HTTPS to use a private build.");
    return;
  }
  status("Select manifest.json, app.bin and install.bin from your extracted build. Files stay on this computer.");
  const access = byId("access");
  const picker = byId("picker");
  access.hidden = false;
  access.onclick = () => picker.click();
  picker.onchange = async () => {
    access.disabled = true;
    status("Checking both images and the manifest…");
    try {
      build = await loadLocal(picker.files);
      access.hidden = byId("instructions").hidden = true;
      offer();
    } catch (error) {
      status(`Build rejected. ${error.message}`, true);
      picker.value = "";
      access.disabled = false;
    }
  };
}

init().catch(error => status(`Installer unavailable. ${error.message} Open the complete site over HTTPS or localhost.`, true));
