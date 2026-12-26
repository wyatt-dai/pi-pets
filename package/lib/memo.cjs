/* The memo list the pet book keeps.
 *
 * One plain file next to the widget position: what the user still has to do today is written the
 * moment it changes, so it is still there tomorrow even if Pi Desktop was killed instead of closing
 * its plugins cleanly. Entries are never invented here — an unreadable or corrupt file simply means
 * "no memo yet" (an empty list), and invalid input is refused instead of overwriting a good list.
 *
 * Each entry is { id, text, done, createdAt, doneAt }. Text is one line, trimmed and capped, so a
 * pasted multi-line paragraph cannot turn one entry into an unreadable block in a narrow panel. Ids
 * are kept as the renderer made them (they are what the toggle/edit/remove clicks refer to); an
 * entry without a usable id gets a fresh one instead of colliding.
 */

const fs = require("node:fs");
const path = require("node:path");
const { randomUUID } = require("node:crypto");

const FILE_NAME = "memo.json";
const MAX_ITEMS = 200; // a memo list is a handful of lines; anything longer is a runaway writer
const MAX_TEXT = 200; // characters of one entry, in UTF-16 units (as typed)
const ID = /^[A-Za-z0-9_-]{1,64}$/;

function cleanText(value) {
  if (typeof value !== "string") return "";
  return value.replace(/\s+/g, " ").trim().slice(0, MAX_TEXT);
}

function stamp(value, fallback) {
  const n = Number(value);
  return Number.isFinite(n) && n > 0 ? Math.round(n) : fallback;
}

function validItem(raw) {
  if (!raw || typeof raw !== "object") return null;
  const text = cleanText(raw.text);
  if (!text) return null;
  const createdAt = stamp(raw.createdAt, Date.now());
  const done = raw.done === true;
  return {
    id: typeof raw.id === "string" && ID.test(raw.id) ? raw.id : `m_${randomUUID()}`,
    text,
    done,
    createdAt,
    doneAt: done ? stamp(raw.doneAt, createdAt) : null,
  };
}

/* A list is refused as a whole when it is not a list at all; single unusable entries inside a list
   are dropped (and a repeated id keeps the first) so one stale entry never blocks saving the rest. */
function validList(raw) {
  const items = Array.isArray(raw) ? raw : raw && typeof raw === "object" && Array.isArray(raw.items) ? raw.items : null;
  if (!items) return null;
  const out = [];
  const seen = new Set();
  for (const entry of items) {
    const item = validItem(entry);
    if (!item || seen.has(item.id)) continue;
    seen.add(item.id);
    out.push(item);
    if (out.length >= MAX_ITEMS) break;
  }
  return out;
}

function openMemo(root) {
  const file = path.join(root, FILE_NAME);
  return {
    read() {
      try {
        return validList(JSON.parse(fs.readFileSync(file, "utf8"))) || [];
      } catch {
        return [];
      }
    },
    write(list) {
      const clean = validList(list);
      if (!clean) throw new Error("Invalid memo list");
      const tmp = `${file}.${randomUUID()}.tmp`;
      try {
        fs.writeFileSync(tmp, JSON.stringify({ version: 1, items: clean }), { flag: "wx" });
        fs.renameSync(tmp, file);
      } finally {
        fs.rmSync(tmp, { force: true });
      }
      return clean;
    },
  };
}

module.exports = { openMemo, memoText: cleanText, MEMO_FILE: FILE_NAME, MEMO_LIMITS: { MAX_ITEMS, MAX_TEXT } };
