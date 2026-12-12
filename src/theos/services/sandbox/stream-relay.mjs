// Runs inside the owner browser sandbox. Native WebSocket frames cross the
// sandbox's HTTP proxy as SSE; renderer acknowledgements travel back unchanged.
import http from "node:http";
import { readFileSync } from "node:fs";
import { timingSafeEqual } from "node:crypto";

const configPath = process.argv[2];
const clients = new Map();
const allowed = new Set([
  "ack",
  "input_mouse",
  "input_keyboard",
  "input_touch",
]);
const server = http.createServer(async (request, response) => {
  response.setHeader("Cache-Control", "no-store");
  let config;
  try {
    config = JSON.parse(readFileSync(configPath, "utf8"));
  } catch {
    response.writeHead(503).end();
    return;
  }
  const supplied = Buffer.from(request.headers["x-theos-browser-relay"] || "");
  const expected = Buffer.from(config.secret);
  if (
    supplied.length !== expected.length ||
    !timingSafeEqual(supplied, expected)
  ) {
    response.writeHead(403).end();
    return;
  }
  const url = new URL(request.url, "http://localhost");
  if (request.method === "GET" && url.pathname === "/health") {
    response.end("ready");
    return;
  }
  if (request.method === "GET" && url.pathname === "/stream") {
    const id = url.searchParams.get("id");
    if (
      !/^[a-f0-9]{32}$/.test(id || "") ||
      clients.has(id) ||
      clients.size >= 8
    ) {
      response.writeHead(409).end();
      return;
    }
    const socket = new WebSocket(
      `ws://127.0.0.1:${config.port}/?pacing=ack&maxFps=15`,
    );
    clients.set(id, socket);
    response.writeHead(200, {
      "Content-Type": "text/event-stream",
      "X-Accel-Buffering": "no",
    });
    response.flushHeaders();
    const heartbeat = setInterval(
      () => response.write(": keepalive\n\n"),
      10000,
    );
    const close = () => {
      clearInterval(heartbeat);
      clients.delete(id);
      socket.close();
      response.end();
    };
    response.on("close", close);
    socket.addEventListener("error", close);
    socket.addEventListener("close", close);
    socket.addEventListener("message", ({ data }) => {
      if (typeof data !== "string" || data.length > 2 * 1024 * 1024)
        return close();
      try {
        const message = JSON.parse(data);
        if (["frame", "url", "status"].includes(message.type))
          response.write(`data: ${JSON.stringify(message)}\n\n`);
      } catch {
        close();
      }
    });
    return;
  }
  if (request.method === "POST" && url.pathname === "/input") {
    let body = "";
    try {
      for await (const chunk of request) {
        body += chunk;
        if (Buffer.byteLength(body) > 32768) throw new Error("size");
      }
      const { id, events } = JSON.parse(body);
      const socket = clients.get(id);
      if (!socket || socket.readyState !== WebSocket.OPEN) {
        response.writeHead(409).end();
        return;
      }
      if (
        !Array.isArray(events) ||
        !events.length ||
        events.length > 32 ||
        events.some((event) => !allowed.has(event.type))
      )
        throw new Error("input");
      for (const event of events) {
        // CDP char events accept one Unicode character. A pasted string sent as
        // one event is silently discarded by Chromium.
        if (event.type === "input_keyboard" && event.eventType === "char") {
          for (const text of event.text || "")
            socket.send(JSON.stringify({ ...event, text }));
        } else socket.send(JSON.stringify(event));
      }
      response.writeHead(204).end();
    } catch {
      response.writeHead(400).end();
    }
    return;
  }
  response.writeHead(404).end();
});
server.listen(9224, "0.0.0.0");
