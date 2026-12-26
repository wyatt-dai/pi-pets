"use strict";

/* Where the desktop pet opens.
 *
 * The widget reports the place it is resting (its own resting box in screen DIP) after a drag, and
 * on a first run with nothing stored yet it reports the place it already sits in, so the first
 * launch pins the pet where it is. Every later launch reads that point back and opens there, which
 * also covers a host that is killed instead of closing its plugins cleanly: nothing here depends on
 * a shutdown hook, the point is written while the pet is alive.
 *
 * Only one point is kept. It never names a display, so a layout change is handled by the widget
 * clamping the point back into whatever work area it lands on. A malformed or unreadable file is
 * treated as "no point yet" instead of failing the widget.
 */

const fs = require("node:fs");
const path = require("node:path");
const { randomUUID } = require("node:crypto");

const FILE_NAME = "widget-position.json";
const LIMIT = 100000; // a screen coordinate far outside any sane layout is rejected, not stored

function valid(point) {
  if (!point || typeof point !== "object") return null;
  const x = Number(point.x);
  const y = Number(point.y);
  if (!Number.isFinite(x) || !Number.isFinite(y)) return null;
  if (Math.abs(x) > LIMIT || Math.abs(y) > LIMIT) return null;
  return { x: Math.round(x), y: Math.round(y) };
}

function openPosition(root) {
  const file = path.join(root, FILE_NAME);
  return {
    read() {
      try {
        return valid(JSON.parse(fs.readFileSync(file, "utf8")));
      } catch {
        return null;
      }
    },
    write(point) {
      const clean = valid(point);
      if (!clean) throw new Error("Invalid position");
      const tmp = `${file}.${randomUUID()}.tmp`;
      try {
        fs.writeFileSync(tmp, JSON.stringify(clean), { flag: "wx" });
        fs.renameSync(tmp, file);
      } finally {
        fs.rmSync(tmp, { force: true });
      }
      return clean;
    },
  };
}

module.exports = { openPosition, POSITION_FILE: FILE_NAME };
