/** The browser voice call: the desk rings the open chat page, or the customer starts it here. Not a phone call. */
import { useEffect, useRef, useState } from "react";
import { api } from "./api";
import type { ConversationAgent, InteractionConfig } from "@sarvam/voice-agents-sdk/browser";

type Answered = { call: string; seconds: number; config: Record<string, unknown> };
type State = "idle" | "connecting" | "live" | "ended";

// Said for any failure of the voice service itself, such as no credit: the chat still works
const NO_CALL = "The voice call could not start. Please continue in this chat.";

export function Call({ path, ringing, canCall }: { path: string; ringing: boolean; canCall: boolean }) {
  const [state, setState] = useState<State>("idle");
  const [problem, setProblem] = useState("");
  const [left, setLeft] = useState(0);
  const agent = useRef<ConversationAgent | null>(null);
  const timer = useRef<number | undefined>(undefined);

  const hangUp = () => {
    window.clearInterval(timer.current);
    const running = agent.current;
    agent.current = null;
    if (running) void running.stop();
    setState((was) => (was === "idle" ? was : "ended"));
  };
  useEffect(() => hangUp, []); // leaving the page ends the call

  const connect = async (how: "answer" | "start") => {
    setState("connecting");
    setProblem("");
    let got: Answered;
    try {
      got = await api<Answered>(`${path}/call/${how}`, {});
    } catch (error) {
      setProblem((error as Error).message); // our server's own words, such as the daily limit
      setState("ended");
      return;
    }
    try {
      const sdk = await import("@sarvam/voice-agents-sdk/browser"); // only those who answer download it
      const running = new sdk.ConversationAgent({
        apiKey: "", // our server adds it
        baseUrl: `${path}/call/${got.call}/sarvam/`,
        config: { ...got.config, interaction_type: sdk.InteractionType.CALL, input_sample_rate: 16000, output_sample_rate: 16000 } as InteractionConfig,
        audioInterface: new sdk.BrowserAudioInterface(16000),
        endCallback: async () => hangUp(),
        // What Sarvam's speech-to-text heard. Our server trusts these words, not the voice agent's retelling
        transcriptCallback: async (heard) => {
          const text = heard.content?.trim();
          if (heard.role === "user" && text) void api(`${path}/call/${got.call}/heard`, { text: text.slice(0, 2000) }).catch(() => {});
        },
      });
      agent.current = running;
      await running.start();
      if (!(await running.waitForConnect(10))) throw new Error(NO_CALL);
      setState("live");
      setLeft(got.seconds);
      const until = Date.now() + got.seconds * 1000;
      timer.current = window.setInterval(() => {
        const seconds = Math.max(0, Math.ceil((until - Date.now()) / 1000));
        setLeft(seconds);
        if (!seconds) hangUp();
      }, 500);
    } catch {
      hangUp();
      setProblem(NO_CALL);
    }
  };

  const decline = async () => {
    try {
      await api(`${path}/call/decline`, {});
    } catch (error) {
      setProblem((error as Error).message);
    }
    setState("ended");
  };

  const rings = ringing && state === "idle";
  const offers = !rings && canCall && state === "idle";
  if (!rings && !offers && state === "idle" && !problem) return null;
  return (
    <section aria-label="Browser voice call" className="border-b border-line bg-wash px-5 py-3">
      <div className="flex items-center justify-between gap-3">
        <p role="status" className="font-medium">
          {rings ? "Incoming browser voice call" : offers ? "Would you rather talk?" : state === "connecting" ? "Connecting…"
            : state === "live" ? `Browser voice call · ${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")} left`
              : "Browser voice call ended. Please continue in this chat."}
        </p>
        <div className="flex gap-2">
          {rings && <><button className="btn-main h-10 px-4" onClick={() => connect("answer")}>Answer</button><button className="btn h-10 px-4" onClick={decline}>Decline</button></>}
          {offers && <button className="btn-main h-10 px-4" onClick={() => connect("start")}>Talk by voice</button>}
          {state === "live" && <button className="btn h-10 px-4" onClick={hangUp}>End call</button>}
        </div>
      </div>
      {(rings || offers) && <p className="label mt-1">{offers && "A browser voice call. "}Uses your microphone. Do not say your address; type it in this chat.</p>}
      {problem && <p role="alert" className="mt-1 text-bad">{problem}</p>}
    </section>
  );
}
