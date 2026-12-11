import React, { useEffect, useRef, useState } from "react";
import { ArrowUpRight, Mic, MicOff, Send, Terminal } from "lucide-react";
import { useFridayStore } from "../../state/useFridayStore";

const QUICK_PROMPTS = [
  "Status report",
  "Weather",
  "News",
  "Remind me to check builds in 10 minutes",
  "Make a doc about Jarvis HUD",
];

export const VoiceConsole: React.FC = () => {
  const { bridge, state, transcript, openFullscreen } = useFridayStore();
  const [input, setInput] = useState("");
  const scrollRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [transcript]);

  const submitCommand = async (e?: React.FormEvent) => {
    e?.preventDefault();
    const cmd = input.trim();
    if (!cmd) return;
    setInput("");
    await bridge.sendTextCommand(cmd);
  };

  const isListening = state === "listening";

  return (
    <section className="hud-card voice-console">
      <div className="card-header">
        <div className="card-title">
          <Terminal size={14} />
          <span>VOICE &amp; NEURAL CONSOLE</span>
        </div>
        <span className="card-subtitle">{transcript.length} events</span>
      </div>

      <div ref={scrollRef} className="transcript-feed">
        {transcript.map((msg) => (
          <div key={msg.id} className={`transcript-item role-${msg.role}`}>
            <div className="transcript-meta">
              <span className="transcript-role">
                {msg.role === "user"
                  ? "SIR"
                  : msg.role === "friday"
                    ? "F.R.I.D.A.Y."
                    : "SYSTEM"}
              </span>
              {msg.provider && (
                <span className="provider-tag">{msg.provider}</span>
              )}
              <span className="transcript-time">{msg.timestamp}</span>
              {msg.role === "friday" && (
                <button
                  type="button"
                  className="expand-inline-btn"
                  onClick={() =>
                    openFullscreen(
                      msg.detailTitle ?? "F.R.I.D.A.Y. — RESPONSE",
                      msg.detailContent ?? msg.text
                    )
                  }
                  title="View in Big Screen Overlay"
                >
                  <ArrowUpRight size={12} />
                </button>
              )}
            </div>
            <p className="transcript-body">{msg.text}</p>
          </div>
        ))}
      </div>

      <div className="quick-prompts">
        {QUICK_PROMPTS.map((prompt) => (
          <button
            key={prompt}
            type="button"
            className="prompt-chip"
            onClick={() => void bridge.sendTextCommand(prompt)}
          >
            {prompt}
          </button>
        ))}
      </div>

      <form className="command-bar" onSubmit={(e) => void submitCommand(e)}>
        <button
          type="button"
          className={`mic-btn ${isListening ? "active" : ""}`}
          onClick={() => void bridge.toggleListening()}
          title={isListening ? "Stop Listening" : "Simulate Voice Input"}
        >
          {isListening ? <Mic size={16} /> : <MicOff size={16} />}
        </button>

        <input
          type="text"
          className="command-input"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder='Speak or type a command (e.g. "weather", "volume 75", "open chrome")...'
        />

        <button type="submit" className="send-btn" title="Execute Command">
          <Send size={15} />
        </button>
      </form>
    </section>
  );
};
