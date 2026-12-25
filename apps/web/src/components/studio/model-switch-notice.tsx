"use client";

import React, { useEffect, useState } from "react";
import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import { ArrowRightLeft } from "lucide-react";
import { wsClient } from "@/lib/ws";
import { describeFailure } from "@/lib/model-switch";

/** Says out loud when Forge moved to another model during this conversation's run. */
export function ModelSwitchNotice({ conversationId }: { conversationId: string | null }) {
  const reduced = useReducedMotion();
  const [notice, setNotice] = useState<{ conversationId: string; text: string } | null>(null);

  useEffect(() => {
    let failure = "";
    return wsClient.subscribe((message) => {
      const msg = message as unknown as Record<string, unknown>;
      if (msg.event_type === "model_wait" && msg.conversation_id === conversationId && conversationId) {
        setNotice({ conversationId, text: `This model allows only so many requests a minute. Continuing in ${msg.seconds} seconds.` });
        return;
      }
      if (msg.event_type !== "model_call" || msg.conversation_id !== conversationId || !conversationId) return;
      if (!msg.ok) {
        failure = describeFailure(String(msg.provider), msg.reason as string | null);
        setNotice({ conversationId, text: `${failure}.` });
      } else if (msg.switched_from) {
        setNotice({ conversationId, text: `${failure}. Switched to ${msg.model}.` });
      }
    });
  }, [conversationId]);

  useEffect(() => {
    if (!notice) return;
    const timer = setTimeout(() => setNotice(null), 9000);
    return () => clearTimeout(timer);
  }, [notice]);

  return (
    <div role="status" aria-live="polite">
      <AnimatePresence>
        {notice && notice.conversationId === conversationId && (
          <motion.p
            initial={{ opacity: 0, x: reduced ? 0 : -24 }}
            animate={{ opacity: 1, x: 0 }}
            exit={{ opacity: 0 }}
            className="flex items-center gap-2 rounded-lg border border-iris/40 bg-iris/10 px-3 py-2 text-sm text-iris-bright"
          >
            <ArrowRightLeft aria-hidden className="h-4 w-4 shrink-0" />
            {notice.text}
          </motion.p>
        )}
      </AnimatePresence>
    </div>
  );
}
