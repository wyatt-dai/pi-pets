/* The bridge to the standalone pet (pi-pets-pet, a Qt app on the same desktop).
 *
 * The pet lives on its own: it can be up with no Pi Desktop at all. This link only carries what the
 * host knows — the session cards, their pose and the bubble switch — over a Unix socket in
 * $XDG_RUNTIME_DIR, and carries the pet's clicks back ("open that conversation", "stop that turn",
 * "dismiss that card"). If nothing listens yet the pet is started on the spot, so "Pi tells the pet"
 * works even when the user never launched it by hand.
 *
 * The socket is unidirectional per message and newline-delimited JSON, so either side can be
 * restarted at any time: a reconnect simply sends the current state again.
 */
const net = require("node:net");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { spawn } = require("node:child_process");

const HELLO = { t: "hello", v: 1 };
const RECONNECT_MIN_MS = 400;
const RECONNECT_MAX_MS = 6000;
const SPAWN_EVERY_MS = 15000;

/* The plugin host runs plugins in an Electron utility process whose environment is almost empty:
   XDG_RUNTIME_DIR is not there, so falling back to os.tmpdir() put the socket at
   /tmp/pi-pets-pet.sock while the pet listens in /run/user/<uid> — nothing ever connected and the
   pet got no state (no cards, no task notices). Use the same rule the pet's launcher uses:
   $XDG_RUNTIME_DIR, then /run/user/<uid>, and os.tmpdir() only when neither exists. */
function runtimeDir() {
  if (process.env.XDG_RUNTIME_DIR) return process.env.XDG_RUNTIME_DIR;
  const uid = typeof process.getuid === "function" ? process.getuid() : null;
  if (uid !== null && uid !== undefined) {
    const candidate = `/run/user/${uid}`;
    try {
      if (fs.statSync(candidate).isDirectory()) return candidate;
    } catch {
      /* no per-user runtime directory on this system */
    }
  }
  return os.tmpdir();
}

function socketPath() {
  return path.join(runtimeDir(), "pi-pets-pet.sock");
}

function petBinary() {
  const candidates = [
    process.env.PI_PETS_PET_BIN,
    path.join(os.homedir(), ".local", "bin", "pi-pets-pet"),
    path.join(os.homedir(), "workspace", "pi-pets-pet", "electron", "pi-pets-pet"),
    "/usr/local/bin/pi-pets-pet",
    "/usr/bin/pi-pets-pet",
  ].filter(Boolean);
  return candidates.find((file) => {
    try {
      fs.accessSync(file, fs.constants.X_OK);
      return true;
    } catch {
      return false;
    }
  });
}

function createPetLink({ onAction } = {}) {
  // A test run must never touch the real socket or start a pet: the unit tests drive the plugin
  // without a desktop. Node sets NODE_TEST_CONTEXT for every test file it runs.
  const inert = Boolean(process.env.NODE_TEST_CONTEXT);
  let socket = null;
  let connected = false;
  let stopped = false;
  let retryTimer = null;
  let attempts = 0;
  let lastSent = "";
  let buffer = "";
  let lastSpawn = 0;
  let waiters = [];

  const send = (message) => {
    if (!connected || !socket) return false;
    try {
      socket.write(`${JSON.stringify(message)}\n`);
      return true;
    } catch {
      return false;
    }
  };

  const settle = (value) => {
    for (const resolve of waiters) resolve(value);
    waiters = [];
  };

  function startPet() {
    const now = Date.now();
    if (now - lastSpawn < SPAWN_EVERY_MS) return;
    const binary = petBinary();
    if (!binary) return;
    lastSpawn = now;
    try {
      const child = spawn(binary, [], { detached: true, stdio: "ignore" });
      child.unref();
    } catch {
      /* nothing to do: the next reconnect tries again */
    }
  }

  function schedule() {
    if (stopped || retryTimer) return;
    const delay = Math.min(RECONNECT_MAX_MS, RECONNECT_MIN_MS * 2 ** Math.min(4, attempts));
    attempts += 1;
    retryTimer = setTimeout(() => {
      retryTimer = null;
      connect();
    }, delay);
    retryTimer.unref?.();
  }

  function connect() {
    if (inert || stopped || socket) return;
    buffer = "";
    const client = net.createConnection(socketPath());
    socket = client;
    client.setEncoding("utf8");
    client.on("connect", () => {
      connected = true;
      attempts = 0;
      lastSent = "";
      send(HELLO);
      settle(true);
    });
    client.on("data", (chunk) => {
      buffer += chunk;
      if (buffer.length > 1 << 20) buffer = ""; // a runaway peer never grows this buffer forever
      let index;
      while ((index = buffer.indexOf("\n")) >= 0) {
        const line = buffer.slice(0, index).trim();
        buffer = buffer.slice(index + 1);
        if (!line) continue;
        try {
          const message = JSON.parse(line);
          if (message && message.t === "action" && typeof onAction === "function") void onAction(message);
        } catch {
          /* a broken line is skipped, the link stays up */
        }
      }
    });
    client.on("error", (error) => {
      // Nobody is listening: bring the pet up and try again in a moment.
      if (error && (error.code === "ENOENT" || error.code === "ECONNREFUSED")) startPet();
    });
    client.on("close", () => {
      if (socket === client) socket = null;
      connected = false;
      settle(false);
      schedule();
    });
  }

  /* The newest state, sent only when it really changed: the host polls every 450 ms and most polls
     carry the same cards. */
  function push(state) {
    if (inert || !state) return;
    const text = JSON.stringify(state);
    if (text === lastSent) return;
    if (send({ t: "state", ...state })) lastSent = text;
  }

  return {
    connect,
    push,
    get connected() {
      return connected;
    },
    ready(timeoutMs = 400) {
      if (inert) return Promise.resolve(false);
      if (connected) return Promise.resolve(true);
      if (stopped) return Promise.resolve(false);
      return new Promise((resolve) => {
        const timer = setTimeout(() => resolve(connected), timeoutMs);
        timer.unref?.();
        waiters.push((value) => {
          clearTimeout(timer);
          resolve(value);
        });
      });
    },
    stop() {
      stopped = true;
      clearTimeout(retryTimer);
      retryTimer = null;
      settle(false);
      if (socket) socket.destroy();
      socket = null;
      connected = false;
    },
  };
}

module.exports = { createPetLink, socketPath, petBinary };
