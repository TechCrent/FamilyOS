import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import vm from "node:vm";

import { BLOCKING_THEME_SCRIPT, decideTheme } from "../src/design/appearance.ts";
import { TOKEN_NAMES, themes as webThemes } from "../src/design/tokens.ts";
import { themes as mobileThemes } from "../../family/design/tokens.ts";

test("web and mobile token objects match", () => {
  assert.deepEqual(mobileThemes, webThemes);
});

function blockFor(css, selector) {
  const start = css.indexOf(selector);
  assert.notEqual(start, -1, `missing ${selector}`);
  const open = css.indexOf("{", start);
  const close = css.indexOf("}", open);
  const body = css.slice(open + 1, close);
  const values = {};
  for (const name of TOKEN_NAMES) {
    const match = body.match(new RegExp(`--${name}:\\s*([^;]+);`));
    assert.ok(match, `${selector} missing --${name}`);
    values[name] = match[1].trim();
  }
  return values;
}

test("CSS theme blocks match the token module, including print Light", () => {
  const css = readFileSync(new URL("../src/app/globals.css", import.meta.url), "utf8");
  assert.deepEqual(blockFor(css, "[data-theme=\"light\"]"), webThemes.light);
  assert.deepEqual(blockFor(css, "[data-theme=\"dark\"]"), webThemes.dark);
  assert.deepEqual(blockFor(css, "[data-theme=\"gray\"]"), webThemes.gray);
  const root = css.slice(css.indexOf(":root,"), css.indexOf("@media (prefers-color-scheme: dark)"));
  for (const name of TOKEN_NAMES) {
    assert.match(root, new RegExp(`--${name}:\\s*${escapeRegExp(webThemes.light[name])};`));
  }
  const printStart = css.indexOf("@media print");
  const print = css.slice(printStart, css.indexOf("\n* {", printStart));
  for (const name of TOKEN_NAMES) {
    assert.match(print, new RegExp(`--${name}:\\s*${escapeRegExp(webThemes.light[name])};`));
  }
  for (const selector of [".sidebar", ".phone-bar", ".palette", ".account-menu", ".appearance-switch"]) {
    assert.match(print, new RegExp(escapeRegExp(selector)));
  }
});

function escapeRegExp(value) {
  return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function runScript(pathname, storage, storageThrows = false) {
  const root = {
    theme: null,
    colorScheme: "",
    setAttribute(name, value) {
      if (name === "data-theme") this.theme = value;
    },
    removeAttribute(name) {
      if (name === "data-theme") this.theme = null;
    },
    style: {
      set colorScheme(value) {
        root.colorScheme = value;
      },
    },
  };
  const context = {
    location: { pathname },
    localStorage: {
      getItem(key) {
        if (storageThrows) throw new Error("blocked");
        return Object.prototype.hasOwnProperty.call(storage, key) ? storage[key] : null;
      },
    },
    document: { documentElement: root },
  };
  vm.runInNewContext(BLOCKING_THEME_SCRIPT, context);
  return root.theme;
}

const gray = JSON.stringify({ version: 1, preference: "gray" });

test("appearance resolution matches the blocking script", () => {
  const cases = [
    { pathname: "/login", token: "t", username: "ada", stored: gray, expect: "system" },
    { pathname: "/unlock", token: "t", username: "ada", stored: gray, expect: "system" },
    { pathname: "/command-centre", token: null, username: "ada", stored: gray, expect: "system" },
    { pathname: "/command-centre", token: "t", username: null, stored: gray, expect: "system" },
    { pathname: "/command-centre", token: "t", username: "ada", stored: "{", expect: "system" },
    { pathname: "/command-centre", token: "t", username: "ada", stored: JSON.stringify({ version: 1, preference: "navy" }), expect: "system" },
    { pathname: "/command-centre", token: "t", username: "ada", stored: null, expect: "system" },
    { pathname: "/command-centre", token: "t", username: "ada", stored: JSON.stringify({ version: 1, preference: "dark" }), expect: "dark" },
    { pathname: "/command-centre", token: "t", username: "ada", stored: gray, expect: "gray" },
    { pathname: "/command-centre", token: "t", username: "ada", stored: JSON.stringify({ version: 1, preference: "system" }), expect: "system" },
  ];
  for (const item of cases) {
    const decided = decideTheme({
      pathname: item.pathname,
      token: item.token,
      username: item.username,
      stored: item.stored,
    });
    const painted = runScript(item.pathname, {
      "fos.sessionId": item.token,
      "fos.username": item.username,
      ...(item.username ? { [`fos.appearance.v1.${item.username}`]: item.stored } : {}),
    });
    const expectedAttr = item.expect === "system" ? null : item.expect;
    assert.equal(decided, item.expect);
    assert.equal(painted, expectedAttr);
  }
  assert.equal(runScript("/command-centre", {}, true), null);
});
