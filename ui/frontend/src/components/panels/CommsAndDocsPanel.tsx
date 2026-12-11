import React, { useState } from "react";
import {
  FileText,
  Maximize2,
  PhoneIncoming,
  Send,
  Smartphone,
} from "lucide-react";
import { useFridayStore } from "../../state/useFridayStore";

export const CommsAndDocsPanel: React.FC = () => {
  const {
    bridge,
    lastDoc,
    setLastDoc,
    mobileLog,
    openFullscreen,
  } = useFridayStore();

  const [docTopic, setDocTopic] = useState("");
  const [mobileMsg, setMobileMsg] = useState("");

  const handleGenerateDoc = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!docTopic.trim()) return;
    const doc = await bridge.generateDocument(docTopic.trim());
    setLastDoc(doc);
    setDocTopic("");
  };

  const handleSendMobile = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!mobileMsg.trim()) return;
    await bridge.sendToMobile({ text: mobileMsg.trim() });
    setMobileMsg("");
  };

  return (
    <div className="panel-body">
      {/* Document AI */}
      <div className="comms-section">
        <div className="panel-subhead">
          <span>DOCUMENT AI (.DOCX)</span>
          <FileText size={13} />
        </div>
        <form className="inline-form" onSubmit={(e) => void handleGenerateDoc(e)}>
          <input
            type="text"
            className="hud-input"
            value={docTopic}
            onChange={(e) => setDocTopic(e.target.value)}
            placeholder="Topic (e.g. Q4 Security Audit)..."
          />
          <button type="submit" className="hud-action-btn primary">
            Generate
          </button>
        </form>

        {lastDoc && (
          <div className="doc-preview-card">
            <div className="doc-preview-head">
              <div>
                <strong>{lastDoc.filename}</strong>
                <span>{lastDoc.createdAt}</span>
              </div>
              <div className="doc-preview-actions">
                <button
                  type="button"
                  className="hud-icon-btn"
                  onClick={() =>
                    openFullscreen(
                      `DOCUMENT AI — ${lastDoc.filename}`,
                      lastDoc.markdown
                    )
                  }
                  title="Inspect Document"
                >
                  <Maximize2 size={13} />
                </button>
                <button
                  type="button"
                  className="hud-icon-btn"
                  onClick={() =>
                    void bridge.sendToMobile({ filename: lastDoc.filename })
                  }
                  title="Send Document to Mobile"
                >
                  <Send size={13} />
                </button>
              </div>
            </div>
          </div>
        )}
      </div>

      {/* Mobile Dispatch & Phone Link */}
      <div className="comms-section">
        <div className="panel-subhead">
          <span>MOBILE &amp; PHONE LINK</span>
          <button
            type="button"
            className="link-btn"
            onClick={() => void bridge.simulateIncomingCall("Pepper Potts")}
          >
            <PhoneIncoming size={12} />
            <span>Simulate Call</span>
          </button>
        </div>

        <form className="inline-form" onSubmit={(e) => void handleSendMobile(e)}>
          <input
            type="text"
            className="hud-input"
            value={mobileMsg}
            onChange={(e) => setMobileMsg(e.target.value)}
            placeholder="Send message to Telegram + Gmail..."
          />
          <button type="submit" className="hud-action-btn">
            <Smartphone size={13} />
            <span>Send</span>
          </button>
        </form>

        <div className="dispatch-log">
          {mobileLog.length === 0 ? (
            <p className="muted-note">
              No dispatches yet. Messages &amp; files route to Telegram + Gmail.
            </p>
          ) : (
            mobileLog.slice(0, 4).map((entry) => (
              <div key={entry.id} className="dispatch-row">
                <span className="dispatch-target">{entry.targetLabel}</span>
                <span className="dispatch-meta">
                  TG:{entry.telegramOk ? "OK" : "ERR"} • Mail:
                  {entry.emailOk ? "OK" : "ERR"} • {entry.timestamp}
                </span>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
};
