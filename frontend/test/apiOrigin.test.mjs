import assert from "node:assert/strict";
import test from "node:test";

import { validatedApiBase } from "../src/apiOrigin.mjs";

test("accepts only loopback HTTP(S) API origins", () => {
  assert.equal(validatedApiBase("http://127.0.0.1:8000/"), "http://127.0.0.1:8000");
  assert.equal(validatedApiBase("https://localhost:8443"), "https://localhost:8443");
  assert.equal(validatedApiBase("http://[::1]:8000"), "http://[::1]:8000");
});

test("rejects remote hosts and non-HTTP protocols", () => {
  for (const value of [
    "https://example.com",
    "http://192.168.1.20:8000",
    "ftp://127.0.0.1:8000",
    "not a URL",
  ]) {
    assert.throws(() => validatedApiBase(value), /loopback|invalid/i, value);
  }
});

test("rejects credentials, query strings, and fragments before use as an API base", () => {
  for (const value of [
    "http://user:secret@127.0.0.1:8000",
    "http://127.0.0.1:8000?redirect=https://example.com",
    "http://127.0.0.1:8000#fragment",
  ]) {
    assert.throws(() => validatedApiBase(value), /loopback/i, value);
  }
});
