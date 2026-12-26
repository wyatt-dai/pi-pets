'use strict';

/* The plugin host runs plugins in an Electron utility process whose environment has no
   XDG_RUNTIME_DIR, so the socket must still resolve to /run/user/<uid>: otherwise the link looked
   for /tmp/pi-pets-pet.sock, never connected and the pet got neither cards nor task notices. */
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const { socketPath } = require('../package/lib/pet-link.cjs');

test('socketPath uses XDG_RUNTIME_DIR when it is set', () => {
  const previous = process.env.XDG_RUNTIME_DIR;
  process.env.XDG_RUNTIME_DIR = '/tmp/pet-runtime-test';
  try {
    assert.equal(socketPath(), path.join('/tmp/pet-runtime-test', 'pi-pets-pet.sock'));
  } finally {
    if (previous === undefined) delete process.env.XDG_RUNTIME_DIR;
    else process.env.XDG_RUNTIME_DIR = previous;
  }
});

test('socketPath falls back to /run/user/<uid> when XDG_RUNTIME_DIR is missing', (t) => {
  const runtime = `/run/user/${process.getuid()}`;
  if (!fs.existsSync(runtime)) return t.skip('no per-user runtime directory on this machine');
  const previous = process.env.XDG_RUNTIME_DIR;
  delete process.env.XDG_RUNTIME_DIR;
  try {
    assert.equal(socketPath(), path.join(runtime, 'pi-pets-pet.sock'));
  } finally {
    if (previous !== undefined) process.env.XDG_RUNTIME_DIR = previous;
  }
});

test('socketPath only uses the temp directory when no runtime directory exists', () => {
  const previous = process.env.XDG_RUNTIME_DIR;
  const uid = process.getuid;
  delete process.env.XDG_RUNTIME_DIR;
  process.getuid = () => 4294967000;
  try {
    assert.equal(socketPath(), path.join(os.tmpdir(), 'pi-pets-pet.sock'));
  } finally {
    process.getuid = uid;
    if (previous !== undefined) process.env.XDG_RUNTIME_DIR = previous;
  }
});
