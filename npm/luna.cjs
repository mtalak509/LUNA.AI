#!/usr/bin/env node
'use strict';

const { spawn } = require('node:child_process');
const path = require('node:path');
const manifest = require('../package.json');

function main() {
  const target = process.platform + '-' + process.arch;
  const suffix = target === 'win32-x64' ? 'windows-x64' : target;
  const name = manifest.name + '-' + suffix;
  const expected = manifest.optionalDependencies[name];
  if (!expected) {
    throw new Error('Unsupported platform ' + target + '. Expected Linux x64 or Windows x64.');
  }

  let metadata;
  try {
    metadata = require.resolve(name + '/package.json');
  } catch {
    throw new Error('Missing ' + name + '@' + expected +
      '. Reinstall with optional dependencies enabled (--include=optional).');
  }
  const installed = require(metadata);
  if (installed.name !== name || installed.version !== expected) {
    throw new Error('Expected ' + name + '@' + expected + '. Reinstall the matching packages.');
  }
  const binary = path.join(path.dirname(metadata), 'luna',
    process.platform === 'win32' ? 'luna.exe' : 'luna');
  const child = spawn(binary, process.argv.slice(2), { stdio: 'inherit' });
  const handlers = new Map();
  for (const signal of ['SIGINT', 'SIGTERM', 'SIGHUP']) {
    const forward = () => { if (child.pid) child.kill(signal); };
    handlers.set(signal, forward);
    process.on(signal, forward);
  }
  child.once('error', error => {
    console.error('luna: unable to start ' + binary + ': ' + error.message);
    process.exitCode = 1;
  });
  child.once('exit', (code, signal) => {
    for (const [key, handler] of handlers) process.off(key, handler);
    if (signal) process.kill(process.pid, signal);
    else process.exitCode = code;
  });
}

try {
  main();
} catch (error) {
  console.error('luna: ' + error.message);
  process.exitCode = 1;
}
