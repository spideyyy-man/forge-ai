import { WSMessage } from "@/types";

type MessageHandler = (message: WSMessage) => void;
type ConnectionHandler = () => void;

class WebSocketClient {
  private ws: WebSocket | null = null;
  private url: string = "";
  private reconnectAttempts: number = 0;
  private maxReconnectAttempts: number = 10;
  private reconnectInterval: number = 2000;
  private handlers: Set<MessageHandler> = new Set();
  private connectionHandlers: Set<ConnectionHandler> = new Set();
  private isExplicitlyClosed: boolean = false;
  private isAuthenticated: boolean = false;
  private pendingMessages: unknown[] = [];

  private getAccessToken(explicitToken?: string): string | null {
    if (explicitToken) return explicitToken;
    if (typeof window === "undefined") return null;
    return localStorage.getItem("forge_access_token");
  }

  connect(userId: string, accessToken?: string) {
    if (this.ws && (this.ws.readyState === WebSocket.OPEN || this.ws.readyState === WebSocket.CONNECTING)) {
      return;
    }

    const token = this.getAccessToken(accessToken);
    if (!token) {
      return;
    }

    const host = process.env.NEXT_PUBLIC_WS_URL || "ws://localhost:8000/ws/user";
    this.url = `${host}/${userId}`;
    this.isExplicitlyClosed = false;
    this.isAuthenticated = false;

    try {
      const socket = new WebSocket(this.url);
      this.ws = socket;

      socket.onopen = () => {
        // Authenticate via first frame — never via URL query string or logs.
        const currentToken = this.getAccessToken(accessToken);
        if (!currentToken) {
          this.isExplicitlyClosed = true;
          socket.close();
          return;
        }
        socket.send(JSON.stringify({ type: "auth", token: currentToken }));
      };

      socket.onmessage = (event) => {
        try {
          const parsed: WSMessage = JSON.parse(event.data);
          if (parsed.type === "auth_success") {
            this.isAuthenticated = true;
            this.reconnectAttempts = 0;
            this.flushPendingMessages();
            this.connectionHandlers.forEach((handler) => handler());
            return;
          }
          if (parsed.type === "auth_error") {
            console.warn("[Forge WS] Authentication rejected:", parsed.message ?? "Unauthorized");
            this.isAuthenticated = false;
            this.isExplicitlyClosed = true;
            this.pendingMessages = [];
            socket.close();
            return;
          }
          this.handlers.forEach((handler) => handler(parsed));
        } catch (err) {
          console.error("[Forge WS] Error parsing message:", err);
        }
      };

      socket.onclose = () => {
        this.isAuthenticated = false;
        if (this.ws === socket) {
          this.ws = null;
        }
        if (!this.isExplicitlyClosed) {
          console.log("[Forge WS] Disconnected, scheduling reconnect...");
          this.scheduleReconnect(userId);
        }
      };

      socket.onerror = () => {
        console.error("[Forge WS] WebSocket connection error");
      };
    } catch (e) {
      console.error("[Forge WS] Failed to initiate connection:", e);
      this.scheduleReconnect(userId);
    }
  }

  private flushPendingMessages() {
    if (!this.ws || this.ws.readyState !== WebSocket.OPEN || !this.isAuthenticated) {
      return;
    }
    const queue = this.pendingMessages.splice(0, this.pendingMessages.length);
    for (const msg of queue) {
      this.ws.send(JSON.stringify(msg));
    }
  }

  private scheduleReconnect(userId: string) {
    if (this.reconnectAttempts < this.maxReconnectAttempts) {
      this.reconnectAttempts++;
      const timeout = this.reconnectInterval * Math.min(this.reconnectAttempts, 5);
      setTimeout(() => {
        if (!this.isExplicitlyClosed) {
          this.connect(userId);
        }
      }, timeout);
    }
  }

  send(message: unknown) {
    if (this.ws && this.ws.readyState === WebSocket.OPEN && this.isAuthenticated) {
      this.ws.send(JSON.stringify(message));
    } else if (this.ws && (this.ws.readyState === WebSocket.CONNECTING || this.ws.readyState === WebSocket.OPEN)) {
      this.pendingMessages.push(message);
    } else {
      console.warn("[Forge WS] Cannot send, socket not open");
    }
  }

  subscribe(handler: MessageHandler): () => void {
    this.handlers.add(handler);
    return () => {
      this.handlers.delete(handler);
    };
  }

  subscribeConnection(handler: ConnectionHandler): () => void {
    this.connectionHandlers.add(handler);
    return () => {
      this.connectionHandlers.delete(handler);
    };
  }

  disconnect() {
    this.isExplicitlyClosed = true;
    this.isAuthenticated = false;
    this.pendingMessages = [];
    if (this.ws) {
      this.ws.close();
      this.ws = null;
    }
    this.handlers.clear();
    this.connectionHandlers.clear();
  }
}

export const wsClient = new WebSocketClient();
