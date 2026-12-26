import test from "node:test";
import assert from "node:assert/strict";
import { backendUrls } from "../backend.ts";

const local = ["http://localhost:8217/api", "ws://localhost:8217/ws/user"];
const page = (url) => new URL(url);

test("a localhost build opened through a tunnel uses the tunnel's address", () => {
  assert.deepEqual(backendUrls(...local, page("https://a.example.com/projects")), {
    api: "https://a.example.com/api",
    ws: "wss://a.example.com/ws/user",
  });
});

test("localhost pages and real API addresses are left alone", () => {
  assert.deepEqual(backendUrls(...local, page("http://localhost:3217/")), { api: local[0], ws: local[1] });
  assert.deepEqual(backendUrls(...local, page("http://127.0.0.1:3217/")), { api: local[0], ws: local[1] });
  assert.deepEqual(backendUrls(...local), { api: local[0], ws: local[1] });
  const hosted = ["https://api.example.com/api", "wss://api.example.com/ws/user"];
  assert.deepEqual(backendUrls(...hosted, page("https://web.example.com/")), { api: hosted[0], ws: hosted[1] });
});
