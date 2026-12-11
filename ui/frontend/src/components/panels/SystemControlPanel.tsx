import React, { useMemo, useState } from "react";
import {
  Bluetooth,
  Camera,
  FolderOpen,
  Lock,
  Monitor,
  Moon,
  Power,
  RefreshCw,
  RotateCcw,
  Search,
  Sliders,
  Sun,
  Volume2,
  VolumeX,
  Wifi,
} from "lucide-react";
import { useFridayStore } from "../../state/useFridayStore";

const QUICK_APPS = [
  { id: "WhatsApp", label: "WhatsApp" },
  { id: "Google Chrome", label: "Chrome" },
  { id: "Visual Studio Code", label: "VS Code" },
  { id: "Notepad", label: "Notepad" },
  { id: "Calculator", label: "Calculator" },
  { id: "File Explorer", label: "Explorer" },
];

export const SystemControlPanel: React.FC = () => {
  const {
    bridge,
    telemetry,
    installedApps,
    lastScreenshotUrl,
    setLastScreenshotUrl,
    requestPowerConfirm,
    openFullscreen,
  } = useFridayStore();

  const [appQuery, setAppQuery] = useState("");
  const [refreshing, setRefreshing] = useState(false);

  const filteredApps = useMemo(() => {
    const q = appQuery.trim().toLowerCase();
    if (!q) return [];
    return installedApps
      .filter((a) => a.name.toLowerCase().includes(q))
      .slice(0, 6);
  }, [appQuery, installedApps]);

  const handleScreenshot = async () => {
    const res = await bridge.takeScreenshot();
    if (res.previewDataUrl) {
      setLastScreenshotUrl(res.previewDataUrl);
    }
  };

  const handleRefreshCatalog = async () => {
    setRefreshing(true);
    try {
      await bridge.refreshApps();
    } finally {
      setRefreshing(false);
    }
  };

  return (
    <aside className="hud-card system-panel">
      <div className="card-header">
        <div className="card-title">
          <Sliders size={14} />
          <span>SYSTEM &amp; PC CONTROL</span>
        </div>
        <span className="card-subtitle">{telemetry.city}</span>
      </div>

      {/* Telemetry bars */}
      <div className="telemetry-grid">
        <div className="telemetry-metric">
          <div className="metric-label">
            <span>CPU LOAD</span>
            <span>{telemetry.cpuLoad}%</span>
          </div>
          <div className="metric-bar">
            <div
              className="metric-fill"
              style={{ width: `${telemetry.cpuLoad}%` }}
            />
          </div>
        </div>
        <div className="telemetry-metric">
          <div className="metric-label">
            <span>MEMORY</span>
            <span>{telemetry.memoryPercent}%</span>
          </div>
          <div className="metric-bar">
            <div
              className="metric-fill secondary"
              style={{ width: `${telemetry.memoryPercent}%` }}
            />
          </div>
        </div>
      </div>

      {/* Master Volume & Brightness */}
      <div className="control-block">
        <div className="control-label-row">
          <span>MASTER AUDIO</span>
          <span className="mono-val">
            {telemetry.muted ? "MUTED" : `${telemetry.volume}%`}
          </span>
        </div>
        <div className="volume-row">
          <button
            type="button"
            className={`hud-icon-btn ${telemetry.muted ? "danger" : ""}`}
            onClick={() => void bridge.toggleMute()}
            title={telemetry.muted ? "Unmute" : "Mute"}
          >
            {telemetry.muted ? <VolumeX size={15} /> : <Volume2 size={15} />}
          </button>
          <input
            type="range"
            min={0}
            max={100}
            value={telemetry.muted ? 0 : telemetry.volume}
            onChange={(e) => void bridge.setVolume(Number(e.target.value))}
            className="hud-slider"
            aria-label="Master Volume"
          />
        </div>

        {telemetry.brightness !== null && telemetry.brightness !== undefined && (
          <>
            <div className="control-label-row">
              <span>BRIGHTNESS</span>
              <span className="mono-val">{telemetry.brightness}%</span>
            </div>
            <div className="volume-row">
              <span className="hud-icon-btn">
                <Sun size={14} />
              </span>
              <input
                type="range"
                min={5}
                max={100}
                value={telemetry.brightness}
                onChange={(e) =>
                  void bridge.setBrightness(Number(e.target.value))
                }
                className="hud-slider"
                aria-label="Screen Brightness"
              />
            </div>
          </>
        )}
      </div>

      {/* Universal App Launcher */}
      <div className="control-block">
        <div className="control-label-row">
          <span>APP LAUNCHER ({installedApps.length})</span>
          <button
            type="button"
            className="link-btn"
            onClick={() => void handleRefreshCatalog()}
            title="Refresh installed Windows apps catalog"
          >
            <RefreshCw size={11} className={refreshing ? "spin" : ""} />
            <span>Scan</span>
          </button>
        </div>

        <div className="app-search-wrap">
          <Search size={12} className="app-search-icon" />
          <input
            type="text"
            className="hud-input app-search-input"
            value={appQuery}
            onChange={(e) => setAppQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && appQuery.trim()) {
                void bridge.launchApp(appQuery.trim());
                setAppQuery("");
              }
            }}
            placeholder="Search installed PC apps..."
          />
        </div>

        {filteredApps.length > 0 && (
          <div className="app-search-results">
            {filteredApps.map((app) => (
              <button
                key={`${app.norm_name}-${app.target}`}
                type="button"
                className="app-result-row"
                onClick={() => {
                  void bridge.launchApp(app.name);
                  setAppQuery("");
                }}
              >
                <span>{app.name}</span>
                <small>{app.launch_type.toUpperCase()}</small>
              </button>
            ))}
          </div>
        )}

        <div className="app-grid">
          {QUICK_APPS.map((app) => (
            <button
              key={app.id}
              type="button"
              className="hud-tile-btn"
              onClick={() => void bridge.launchApp(app.id)}
            >
              {app.label}
            </button>
          ))}
        </div>
      </div>

      {/* Quick Folders & Settings */}
      <div className="control-block">
        <div className="control-label-row">
          <span>FOLDERS &amp; SETTINGS</span>
          <Monitor size={12} />
        </div>
        <div className="folder-row">
          <button
            type="button"
            className="hud-tile-btn"
            onClick={() => void bridge.openFolder("downloads")}
          >
            Downloads
          </button>
          <button
            type="button"
            className="hud-tile-btn"
            onClick={() => void bridge.openFolder("documents")}
          >
            Docs
          </button>
          <button
            type="button"
            className="hud-tile-btn"
            onClick={() => void bridge.openFolder("desktop")}
          >
            Desktop
          </button>
        </div>
        <div className="action-pair">
          <button
            type="button"
            className="hud-tile-btn"
            onClick={() => void bridge.openSettings("wifi")}
          >
            <Wifi size={12} />
            <span>Wi-Fi</span>
          </button>
          <button
            type="button"
            className="hud-tile-btn"
            onClick={() => void bridge.openSettings("bluetooth")}
          >
            <Bluetooth size={12} />
            <span>Bluetooth</span>
          </button>
        </div>
      </div>

      {/* Capture & Recent Docs */}
      <div className="control-block">
        <div className="action-pair">
          <button
            type="button"
            className="hud-action-btn"
            onClick={() => void handleScreenshot()}
          >
            <Camera size={14} />
            <span>Screenshot</span>
          </button>
          <button
            type="button"
            className="hud-action-btn"
            onClick={() => void bridge.openRecentDocs()}
          >
            <FolderOpen size={14} />
            <span>Recent Doc</span>
          </button>
        </div>
        {lastScreenshotUrl && (
          <button
            type="button"
            className="screenshot-preview-btn"
            onClick={() =>
              openFullscreen(
                "DESKTOP CAPTURE PREVIEW",
                "Desktop capture saved to Desktop/friday_screenshot_*.png."
              )
            }
          >
            <img src={lastScreenshotUrl} alt="Desktop capture" />
            <span>Last Capture</span>
          </button>
        )}
      </div>

      {/* Power Controls */}
      <div className="control-block">
        <div className="control-label-row">
          <span>POWER &amp; SESSION</span>
        </div>
        <div className="power-grid">
          <button
            type="button"
            className="hud-tile-btn"
            onClick={() => void bridge.executePowerAction("lock")}
          >
            <Lock size={13} />
            <span>Lock</span>
          </button>
          <button
            type="button"
            className="hud-tile-btn"
            onClick={() => void bridge.executePowerAction("sleep")}
          >
            <Moon size={13} />
            <span>Sleep</span>
          </button>
          <button
            type="button"
            className="hud-tile-btn warn"
            onClick={() => requestPowerConfirm("restart")}
          >
            <RotateCcw size={13} />
            <span>Restart</span>
          </button>
          <button
            type="button"
            className="hud-tile-btn danger"
            onClick={() => requestPowerConfirm("shutdown")}
          >
            <Power size={13} />
            <span>Shutdown</span>
          </button>
        </div>
      </div>
    </aside>
  );
};
