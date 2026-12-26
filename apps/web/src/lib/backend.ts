const LOOPBACK = /^(localhost|127\.\d+\.\d+\.\d+|\[::1\])$/;

/**
 * Where this page reaches the API. A build made for localhost can also be opened through a tunnel or
 * proxy, where "localhost" is the visitor's own PC: use the page's address (next.config.ts forwards it).
 */
export function backendUrls(api: string, ws: string, page?: { protocol: string; hostname: string; host: string }) {
  if (!page || LOOPBACK.test(page.hostname) || !LOOPBACK.test(new URL(api).hostname)) return { api, ws };
  return {
    api: `${page.protocol}//${page.host}/api`,
    ws: `${page.protocol.replace("http", "ws")}//${page.host}/ws/user`,
  };
}

export const { api: API_BASE_URL, ws: WS_BASE_URL } = backendUrls(
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api",
  process.env.NEXT_PUBLIC_WS_URL || "ws://localhost:8000/ws/user",
  typeof window === "undefined" ? undefined : window.location,
);
