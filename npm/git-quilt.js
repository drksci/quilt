#!/usr/bin/env node
// Runs quilt through npx or bunx: fetches the ready-built binary for this machine from the
// release on first use, keeps it in the user's cache, and hands every argument to it.
//   npx -y github:drksci/quilt status
"use strict";
const { spawnSync } = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");

const version = require("../package.json").version;
const targets = {
  "linux-x64": "x86_64-unknown-linux-gnu",
  "linux-arm64": "aarch64-unknown-linux-gnu",
  "darwin-arm64": "aarch64-apple-darwin",
  "darwin-x64": "x86_64-apple-darwin",
};
const target = targets[`${process.platform}-${process.arch}`];
const stop = (words) => {
  console.error(`git quilt: ${words}`);
  process.exit(1);
};
if (!target) {
  stop(
    `there is no ready-built binary for ${process.platform} on ${process.arch}. ` +
      "Build it from source with `cargo install --git https://github.com/drksci/quilt`. " +
      "On Windows, run quilt inside WSL 2.",
  );
}

const cache = process.env.XDG_CACHE_HOME || path.join(os.homedir(), ".cache");
const home = path.join(cache, "quilt", version);
const binary = path.join(home, "git-quilt");
// QUILT_RELEASE names another place to fetch from, for testing a release before it is public.
const base = process.env.QUILT_RELEASE || `https://github.com/drksci/quilt/releases/download/v${version}`;
const archive = `git-quilt-${target}.tar.gz`;

if (!fs.existsSync(binary)) {
  fs.mkdirSync(home, { recursive: true });
  const file = path.join(home, archive);
  const got = spawnSync("curl", ["-fsSL", "--retry", "2", "-o", file, `${base}/${archive}`], { stdio: "inherit" });
  if (got.error || got.status !== 0) {
    stop(
      `could not fetch ${base}/${archive}. Check the network, or build from source with ` +
        "`cargo install --git https://github.com/drksci/quilt`.",
    );
  }
  const opened = spawnSync("tar", ["-xzf", file, "-C", home], { stdio: "inherit" });
  if (opened.error || opened.status !== 0 || !fs.existsSync(binary)) {
    stop(`${file} could not be unpacked. Delete ${home} and run this again.`);
  }
  fs.rmSync(file);
  fs.chmodSync(binary, 0o755);
}

const ran = spawnSync(binary, process.argv.slice(2), { stdio: "inherit" });
if (ran.error) stop(`${binary} could not start: ${ran.error.message}. Delete ${home} and run this again.`);
process.exit(ran.status === null ? 1 : ran.status);
