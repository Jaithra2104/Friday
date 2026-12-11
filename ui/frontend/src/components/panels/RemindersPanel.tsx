import React, { useState } from "react";
import { Bell, BellRing, Plus, Trash2 } from "lucide-react";
import { useFridayStore } from "../../state/useFridayStore";

export const RemindersPanel: React.FC = () => {
  const { bridge, reminders } = useFridayStore();
  const [text, setText] = useState("");
  const [minutes, setMinutes] = useState("15");

  const handleAdd = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!text.trim()) return;
    const mins = Math.max(1, Number(minutes) || 15);
    await bridge.addReminder(text.trim(), mins);
    setText("");
  };

  const pendingCount = reminders.filter((r) => !r.sent).length;

  return (
    <div className="panel-body">
      <div className="panel-subhead">
        <span>PERSISTENT REMINDERS</span>
        <span className="count-pill">{pendingCount} pending</span>
      </div>

      <form className="reminder-form" onSubmit={(e) => void handleAdd(e)}>
        <input
          type="text"
          className="hud-input"
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder="Remind me to..."
        />
        <div className="reminder-form-row">
          <div className="delay-field">
            <span>In</span>
            <input
              type="number"
              min={1}
              max={1440}
              value={minutes}
              onChange={(e) => setMinutes(e.target.value)}
              className="hud-input small"
              aria-label="Delay in minutes"
            />
            <span>min</span>
          </div>
          <button type="submit" className="hud-action-btn primary">
            <Plus size={14} />
            <span>Schedule</span>
          </button>
        </div>
      </form>

      <div className="panel-list">
        {reminders.length === 0 ? (
          <div className="empty-state">
            <Bell size={18} />
            <p>No reminders scheduled. Add one above or via voice.</p>
          </div>
        ) : (
          reminders.map((r) => (
            <div
              key={r.id}
              className={`reminder-card ${r.sent ? "sent" : ""}`}
            >
              <div className="reminder-info">
                <p className="reminder-text">{r.text}</p>
                <span className="reminder-meta">
                  {r.target} • {r.sent ? "Dispatched" : "Pending"}
                </span>
              </div>
              <div className="reminder-actions">
                {!r.sent && (
                  <button
                    type="button"
                    className="hud-icon-btn"
                    onClick={() => void bridge.simulateFireReminder(r.id)}
                    title="Simulate Reminder Firing (TTS + Mobile)"
                  >
                    <BellRing size={13} />
                  </button>
                )}
                <button
                  type="button"
                  className="hud-icon-btn danger"
                  onClick={() => void bridge.deleteReminder(r.id)}
                  title="Delete Reminder"
                >
                  <Trash2 size={13} />
                </button>
              </div>
            </div>
          ))
        )}
      </div>
    </div>
  );
};
