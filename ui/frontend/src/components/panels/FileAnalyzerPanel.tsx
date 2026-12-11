import React, { useRef, useState } from "react";
import {
  CalendarClock,
  CheckCircle2,
  FileSearch,
  Maximize2,
  Upload,
} from "lucide-react";
import {
  readBrowserFileToPayload,
  useFridayStore,
} from "../../state/useFridayStore";

const SAMPLE_BRIEF = `PROJECT APOLLO — SUBMISSION BRIEF
Deadline: Tomorrow at 5:00 PM — Submit final HUD telemetry report.
Review meeting scheduled for Friday at 10:30 AM with architecture team.
Action: Verify offline Vosk passphrase model and Telegram bot dispatch.`;

export const FileAnalyzerPanel: React.FC = () => {
  const {
    bridge,
    lastAnalysis,
    setLastAnalysis,
    openFullscreen,
    markTimingScheduled,
  } = useFridayStore();
  const [isDragging, setIsDragging] = useState(false);
  const [busy, setBusy] = useState(false);
  const inputRef = useRef<HTMLInputElement | null>(null);

  const processFile = async (file: File) => {
    setBusy(true);
    try {
      const payload = await readBrowserFileToPayload(file);
      const res = await bridge.analyzeLocalFile(payload);
      setLastAnalysis(res);
    } finally {
      setBusy(false);
    }
  };

  const runSampleAnalysis = async () => {
    setBusy(true);
    try {
      const res = await bridge.analyzeLocalFile({
        name: "project_apollo_brief.txt",
        mimeType: "text/plain",
        size: SAMPLE_BRIEF.length,
        textContent: SAMPLE_BRIEF,
      });
      setLastAnalysis(res);
    } finally {
      setBusy(false);
    }
  };

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    setIsDragging(false);
    const file = e.dataTransfer.files?.[0];
    if (file) void processFile(file);
  };

  const scheduleFromTiming = async (
    timingId: string,
    text: string,
    target: string
  ) => {
    await bridge.addReminder(text, target);
    markTimingScheduled(timingId);
  };

  return (
    <div className="panel-body">
      <div className="panel-subhead">
        <span>FILE &amp; VISION ANALYZER</span>
        <button
          type="button"
          className="link-btn"
          onClick={() => void runSampleAnalysis()}
          disabled={busy}
        >
          Run Sample
        </button>
      </div>

      <div
        className={`dropzone ${isDragging ? "dragging" : ""}`}
        onDragOver={(e) => {
          e.preventDefault();
          setIsDragging(true);
        }}
        onDragLeave={() => setIsDragging(false)}
        onDrop={handleDrop}
        onClick={() => inputRef.current?.click()}
        role="button"
        tabIndex={0}
        onKeyDown={(e) => {
          if (e.key === "Enter" || e.key === " ") inputRef.current?.click();
        }}
      >
        <input
          ref={inputRef}
          type="file"
          hidden
          accept=".pdf,.docx,.doc,.xlsx,.xls,.csv,.txt,.md,.json,.py,.png,.jpg,.jpeg,.webp"
          onChange={(e) => {
            const file = e.target.files?.[0];
            if (file) void processFile(file);
            e.target.value = "";
          }}
        />
        <Upload size={20} />
        <p className="dropzone-title">
          {busy ? "Analyzing file..." : "Drop file or click to inspect"}
        </p>
        <span className="dropzone-sub">
          PDF, DOCX, XLSX, CSV, TXT, Code, or Images
        </span>
      </div>

      {lastAnalysis ? (
        <div className="analysis-result">
          <div className="analysis-head">
            <div>
              <strong>{lastAnalysis.fileName}</strong>
              <span>
                {lastAnalysis.fileType.toUpperCase()} • {lastAnalysis.sizeLabel}
              </span>
            </div>
            <button
              type="button"
              className="hud-icon-btn"
              onClick={() =>
                openFullscreen(
                  `FILE ANALYSIS — ${lastAnalysis.fileName}`,
                  lastAnalysis.fullReport
                )
              }
              title="Open Full Report"
            >
              <Maximize2 size={13} />
            </button>
          </div>

          {lastAnalysis.previewImageUrl && (
            <img
              className="analysis-thumb"
              src={lastAnalysis.previewImageUrl}
              alt={lastAnalysis.fileName}
            />
          )}

          <p className="analysis-summary">{lastAnalysis.summary}</p>

          {lastAnalysis.timings.length > 0 && (
            <div className="timings-box">
              <div className="timings-title">
                <CalendarClock size={13} />
                <span>DETECTED DEADLINES</span>
              </div>
              {lastAnalysis.timings.map((t) => (
                <div key={t.id} className="timing-row">
                  <p>{t.line}</p>
                  <button
                    type="button"
                    className={`mini-pill-btn ${
                      t.scheduled ? "done" : "accept"
                    }`}
                    disabled={Boolean(t.scheduled)}
                    onClick={() =>
                      void scheduleFromTiming(
                        t.id,
                        t.suggestedText,
                        t.suggestedTarget
                      )
                    }
                  >
                    {t.scheduled ? (
                      <>
                        <CheckCircle2 size={12} />
                        <span>Scheduled</span>
                      </>
                    ) : (
                      <span>+ Remind</span>
                    )}
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>
      ) : (
        <div className="empty-state compact">
          <FileSearch size={18} />
          <p>Drop any document or image to preview AI extraction &amp; deadline detection.</p>
        </div>
      )}
    </div>
  );
};
