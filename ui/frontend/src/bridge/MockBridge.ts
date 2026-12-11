import type {
  AIProvider,
  AssistantState,
  BridgeEvent,
  DetectedTiming,
  DocArtifact,
  FileAnalysisResult,
  FilePayload,
  FridayBridge,
  InstalledAppItem,
  MobileDispatchEntry,
  ReminderItem,
  ViewMode,
} from "./types";

const uid = () => `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 7)}`;

function nowTime(): string {
  return new Date().toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
  });
}

function formatTargetDate(date: Date): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(
    date.getDate()
  )} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function makeMockScreenshotDataUrl(): string {
  const canvas = document.createElement("canvas");
  canvas.width = 480;
  canvas.height = 270;
  const ctx = canvas.getContext("2d");
  if (!ctx) return "";

  const grad = ctx.createLinearGradient(0, 0, 480, 270);
  grad.addColorStop(0, "#041022");
  grad.addColorStop(1, "#081c36");
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, 480, 270);

  ctx.strokeStyle = "rgba(0, 229, 255, 0.35)";
  ctx.lineWidth = 1.5;
  ctx.strokeRect(18, 18, 444, 234);

  ctx.beginPath();
  ctx.arc(240, 135, 58, 0, Math.PI * 2);
  ctx.strokeStyle = "#00e5ff";
  ctx.lineWidth = 2.5;
  ctx.stroke();

  ctx.beginPath();
  ctx.arc(240, 135, 36, 0, Math.PI * 2);
  ctx.strokeStyle = "rgba(0, 255, 163, 0.7)";
  ctx.stroke();

  ctx.fillStyle = "#bfefff";
  ctx.font = "13px Consolas, monospace";
  ctx.fillText("FRIDAY CAPTURE // DESKTOP SNAPSHOT", 30, 42);
  ctx.fillStyle = "rgba(191, 239, 255, 0.7)";
  ctx.fillText(`TIMESTAMP: ${new Date().toLocaleString()}`, 30, 238);
  return canvas.toDataURL("image/png");
}

function extractTimingsFromText(text: string): DetectedTiming[] {
  const lines = text
    .split(/\r?\n/)
    .map((l) => l.trim())
    .filter((l) => l.length >= 8);

  const dateRx =
    /\b(\d{1,2}[\/\-.]\d{1,2}[\/\-.]\d{2,4}|\d{4}[\/\-.]\d{1,2}[\/\-.]\d{1,2}|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+\d{1,2}(?:st|nd|rd|th)?(?:,?\s+\d{4})?|tomorrow|today|next\s+(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday))\b/i;
  const timeRx = /\b(\d{1,2}:\d{2}\s*(?:am|pm)?|\d{1,2}\s*(?:am|pm)|noon|midnight)\b/i;
  const kwRx =
    /\b(deadline|due|submit|meeting|appointment|scheduled|interview|exam|presentation|call|review|reminder)\b/i;

  const found: DetectedTiming[] = [];
  for (const line of lines) {
    const hasDate = dateRx.test(line);
    const hasTime = timeRx.test(line);
    const hasKw = kwRx.test(line);
    if (hasDate || hasTime) {
      const target = new Date(Date.now() + (found.length + 1) * 3600_000);
      found.push({
        id: uid(),
        line: line.slice(0, 160),
        suggestedText: line.slice(0, 68),
        suggestedTarget: formatTargetDate(target),
        priority: hasKw && hasDate ? 3 : hasKw ? 2 : 1,
      });
    }
    if (found.length >= 5) break;
  }
  return found.sort((a, b) => b.priority - a.priority);
}

const INITIAL_REMINDERS: ReminderItem[] = [
  {
    id: "rem-1",
    text: "Review Mark VII telemetry & API credentials",
    target: formatTargetDate(new Date(Date.now() + 25 * 60_000)),
    sent: false,
    createdAt: "Today",
  },
  {
    id: "rem-2",
    text: "Standup sync with engineering team",
    target: formatTargetDate(new Date(Date.now() + 110 * 60_000)),
    sent: false,
    createdAt: "Today",
  },
];

export class MockFridayBridge implements FridayBridge {
  public readonly kind = "mock" as const;
  private listeners = new Set<(event: BridgeEvent) => void>();
  private state: AssistantState = "standby";
  private volume = 68;
  private muted = false;
  private activeBrain: AIProvider = "gemini-2.0-flash";
  private reminders: ReminderItem[] = [...INITIAL_REMINDERS];
  private docs: DocArtifact[] = [];
  private activeTimer: number | null = null;
  private levelTimer: number | null = null;

  constructor() {
    // Periodic simulated telemetry fluctuations for alive HUD feel
    window.setInterval(() => {
      this.emit({
        type: "telemetry",
        patch: {
          cpuLoad: Math.round(14 + Math.random() * 18),
          memoryPercent: Math.round(41 + Math.random() * 9),
        },
      });
    }, 3200);
  }

  public isDesktopShell(): boolean {
    return false;
  }

  public onEvent(listener: (event: BridgeEvent) => void): () => void {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }

  private emit(event: BridgeEvent): void {
    for (const listener of this.listeners) {
      listener(event);
    }
  }

  private setState(state: AssistantState, statusText?: string): void {
    this.state = state;
    this.emit({ type: "state", state });
    if (statusText) {
      this.emit({ type: "status", text: statusText });
    }
    this.syncAudioMeter(state);
  }

  private syncAudioMeter(state: AssistantState): void {
    if (this.levelTimer !== null) {
      window.clearInterval(this.levelTimer);
      this.levelTimer = null;
    }
    if (state === "listening" || state === "speaking") {
      this.levelTimer = window.setInterval(() => {
        const base = state === "speaking" ? 0.45 : 0.25;
        this.emit({
          type: "audioLevel",
          level: Math.min(1, base + Math.random() * 0.65),
        });
      }, 90);
    } else {
      this.emit({ type: "audioLevel", level: 0.08 });
    }
  }

  private speakReply(
    text: string,
    options?: {
      provider?: AIProvider;
      fullscreen?: boolean;
      detailTitle?: string;
      detailContent?: string;
    }
  ): void {
    const provider = options?.provider ?? this.activeBrain;
    this.emit({
      type: "transcript",
      message: {
        id: uid(),
        role: "friday",
        text,
        timestamp: nowTime(),
        provider,
        detailTitle: options?.detailTitle,
        detailContent: options?.detailContent,
      },
    });

    if (options?.fullscreen) {
      this.emit({
        type: "fullscreen",
        title: options.detailTitle ?? "F.R.I.D.A.Y. — RESPONSE DISPLAY",
        content: options.detailContent ?? text,
      });
    }

    this.setState("speaking", text);
    if (this.activeTimer !== null) {
      window.clearTimeout(this.activeTimer);
    }
    const duration = Math.min(4800, Math.max(1500, text.length * 32));
    this.activeTimer = window.setTimeout(() => {
      if (this.state === "speaking") {
        this.setState("standby", "Ready for commands");
      }
    }, duration);
  }

  public async verifyPassphrase(
    phrase: string
  ): Promise<{ ok: boolean; message: string }> {
    const normalized = phrase.trim().toLowerCase();
    if (normalized.includes("hello friday") || normalized.includes("friday")) {
      this.emit({ type: "authChanged", unlocked: true });
      this.speakReply("Welcome back, sir. All holographic subsystems are online.");
      return { ok: true, message: "Passphrase verified." };
    }
    this.setState("alert", "Access denied — invalid passphrase");
    window.setTimeout(() => this.setState("locked", "Awaiting passphrase..."), 1100);
    return {
      ok: false,
      message: 'Passphrase mismatch. Say or enter "hello friday".',
    };
  }

  public async triggerVoiceAuth(): Promise<void> {
    this.setState("listening", 'Listening for passphrase ("hello friday")...');
    await new Promise((r) => setTimeout(r, 1200));
    await this.verifyPassphrase("hello friday");
  }

  public async lockAssistant(): Promise<void> {
    this.emit({ type: "authChanged", unlocked: false });
    this.setState("locked", "Security gate engaged — passphrase required");
  }

  public async toggleListening(): Promise<void> {
    if (this.state === "locked") return;
    if (this.state === "listening") {
      this.setState("standby", "Microphone paused");
      return;
    }
    this.setState("listening", "Listening for voice command...");
    if (this.activeTimer !== null) {
      window.clearTimeout(this.activeTimer);
    }
    this.activeTimer = window.setTimeout(() => {
      if (this.state === "listening") {
        void this.sendTextCommand("status report");
      }
    }, 2200);
  }

  public setDemoState(state: AssistantState): void {
    const labels: Record<AssistantState, string> = {
      locked: "Security gate engaged",
      standby: "Standby — awaiting directive",
      listening: "Acoustic array active...",
      thinking: "Synthesizing neural response...",
      speaking: "Transmitting vocal telemetry...",
      alert: "Priority alert active",
    };
    this.setState(state, labels[state]);
  }

  public async sendTextCommand(rawCommand: string): Promise<void> {
    const cmd = rawCommand.trim();
    if (!cmd) return;
    const lower = cmd.toLowerCase();

    this.emit({
      type: "transcript",
      message: {
        id: uid(),
        role: "user",
        text: cmd,
        timestamp: nowTime(),
      },
    });

    this.setState("thinking", "Processing directive...");
    await new Promise((r) => setTimeout(r, 550));

    if (lower.includes("weather")) {
      this.speakReply(
        "Current telemetry for Hyderabad: 29°C, clear skies, humidity 48%, light breeze at 11 km/h."
      );
      return;
    }

    if (lower.includes("news")) {
      this.speakReply(
        "Top headlines: AI desktop interfaces shift toward spatial WebGL HUDs; open-source voice models hit sub-80ms latency; clean-energy grid milestones reached.",
        {
          fullscreen: true,
          detailTitle: "LIVE BRIEFING — TOP HEADLINES",
          detailContent:
            "1. Spatial & Holographic Desktop Interfaces\nWebGL-accelerated HUD layers embedded in native Qt shells are enabling 60 FPS telemetry dashboards.\n\n2. Edge Speech Recognition\nLightweight acoustic models keep offline passphrase verification instantaneous.\n\n3. Grid Storage Expansion\nNew utility-scale battery deployments lower evening peak loads across major metros.",
        }
      );
      return;
    }

    if (lower.includes("remind me to")) {
      const match = lower.match(/remind me to (.+?) in (\d+)/);
      const task = match ? match[1] : cmd.replace(/remind me to/i, "").trim();
      const mins = match ? Number(match[2]) : 15;
      const item = await this.addReminder(task || "Follow up", mins);
      this.speakReply(`Reminder locked in, sir: "${item.text}" at ${item.target}.`);
      return;
    }

    if (lower.includes("list reminders")) {
      const pending = this.reminders.filter((r) => !r.sent);
      if (pending.length === 0) {
        this.speakReply("No pending reminders in the queue, sir.");
      } else {
        this.speakReply(
          `You have ${pending.length} pending reminders. Next up: ${pending[0].text} at ${pending[0].target}.`
        );
      }
      return;
    }

    if (lower.includes("volume")) {
      const digits = lower.match(/\d+/);
      if (lower.includes("mute")) {
        await this.toggleMute();
        return;
      }
      const next = digits
        ? Math.min(100, Math.max(0, Number(digits[0])))
        : lower.includes("down")
          ? Math.max(0, this.volume - 15)
          : Math.min(100, this.volume + 15);
      await this.setVolume(next);
      this.speakReply(`Master audio calibrated to ${next} percent, sir.`);
      return;
    }

    if (lower.startsWith("open ")) {
      const app = cmd.slice(5).trim();
      const res = await this.launchApp(app);
      this.speakReply(res.message);
      return;
    }

    if (lower.includes("screenshot")) {
      const shot = await this.takeScreenshot();
      this.speakReply(`Desktop snapshot captured and saved to ${shot.path}, sir.`);
      return;
    }

    if (lower.includes("make a doc") || lower.includes("create a doc")) {
      const topic = cmd.replace(/make a doc(ument)?( about)?|create a doc(ument)?( about)?/i, "").trim() || "Project Architecture";
      const doc = await this.generateDocument(topic);
      this.speakReply(
        `Document "${doc.filename}" compiled and ready for inspection, sir.`,
        {
          fullscreen: true,
          detailTitle: `DOCUMENT AI — ${doc.filename}`,
          detailContent: doc.markdown,
        }
      );
      return;
    }

    if (lower.includes("status report") || lower.includes("status")) {
      this.speakReply(
        "All core systems nominal, sir. Arc reactor output steady at 98.4%, Phone Link watcher armed, and reminder scheduler active."
      );
      return;
    }

    if (lower.includes("big screen") || lower.includes("fullscreen")) {
      this.emit({
        type: "fullscreen",
        title: "F.R.I.D.A.Y. — EXPANDED HUD",
        content:
          "F.R.I.D.A.Y. 2.0 Holographic Command Deck is active in preview simulation mode.\n\nUse the Command Deck panels or voice bar to test reminders, file analysis, PC controls, and Phone Link call alerts.",
      });
      this.speakReply("Expanding telemetry to full-screen overlay, sir.");
      return;
    }

    // Default intelligent response
    const providers: AIProvider[] = ["gemini-2.0-flash", "groq-llama3", "wikipedia"];
    const chosen = providers[cmd.length % providers.length];
    this.activeBrain = chosen;
    this.emit({ type: "telemetry", patch: { activeBrain: chosen } });

    this.speakReply(
      `Simulated ${chosen} analysis for "${cmd}": Command routed cleanly through the FRIDAY 2.0 frontend bridge and ready for Phase 2 Python integration, sir.`,
      { provider: chosen }
    );
  }

  public async setVolume(level: number): Promise<void> {
    this.volume = Math.max(0, Math.min(100, Math.round(level)));
    this.muted = this.volume === 0;
    this.emit({
      type: "telemetry",
      patch: { volume: this.volume, muted: this.muted },
    });
  }

  public async toggleMute(): Promise<void> {
    this.muted = !this.muted;
    this.emit({ type: "telemetry", patch: { muted: this.muted } });
    this.emit({
      type: "toast",
      toast: {
        tone: "info",
        title: this.muted ? "Audio muted" : `Audio restored (${this.volume}%)`,
      },
    });
  }

  public async listApps(): Promise<InstalledAppItem[]> {
    return [
      { name: "WhatsApp", norm_name: "whatsapp", launch_type: "uwp", target: "Mock", source: "mock" },
      { name: "Google Chrome", norm_name: "google chrome", launch_type: "uwp", target: "Mock", source: "mock" },
      { name: "Visual Studio Code", norm_name: "visual studio code", launch_type: "uwp", target: "Mock", source: "mock" },
      { name: "Notepad", norm_name: "notepad", launch_type: "exe", target: "notepad.exe", source: "mock" },
      { name: "Calculator", norm_name: "calculator", launch_type: "uwp", target: "Mock", source: "mock" },
      { name: "File Explorer", norm_name: "file explorer", launch_type: "exe", target: "explorer.exe", source: "mock" },
    ];
  }

  public async refreshApps() {
    const apps = await this.listApps();
    return { ok: true, count: apps.length, apps };
  }

  public async focusApp(appName: string) {
    return { ok: true, message: `Simulated focus: ${appName}` };
  }

  public async setBrightness(level: number): Promise<void> {
    this.emit({ type: "telemetry", patch: { brightness: level } });
  }

  public async openSettings(section: string) {
    return { ok: true, message: `Simulated settings: ${section}` };
  }

  public async openFolder(folder: string) {
    return { ok: true, message: `Simulated open folder: ${folder}` };
  }

  public async confirmPending(_accept: boolean): Promise<void> {
    this.emit({ type: "confirmRequest", pending: null });
  }

  public async launchApp(
    appName: string
  ): Promise<{ ok: boolean; message: string }> {
    const msg = `Simulated launch: ${appName} (will invoke pc_control.open_app in Phase 2).`;
    this.emit({
      type: "toast",
      toast: { tone: "success", title: `Launching ${appName}`, detail: msg },
    });
    return { ok: true, message: `Opening ${appName}, sir.` };
  }

  public async openRecentDocs(): Promise<{ ok: boolean; message: string }> {
    const msg = "Simulated opening most recent Windows shell document.";
    this.emit({
      type: "toast",
      toast: { tone: "info", title: "Recent Document", detail: msg },
    });
    return { ok: true, message: "Opening your latest recent document, sir." };
  }

  public async takeScreenshot(): Promise<{
    ok: boolean;
    path: string;
    previewDataUrl?: string;
  }> {
    const stamp = new Date().toISOString().replace(/[:.]/g, "-").slice(0, 19);
    const path = `Desktop/friday_screenshot_${stamp}.png`;
    const previewDataUrl = makeMockScreenshotDataUrl();
    this.emit({
      type: "toast",
      toast: {
        tone: "success",
        title: "Screenshot Captured (Simulated)",
        detail: path,
      },
    });
    return { ok: true, path, previewDataUrl };
  }

  public async executePowerAction(
    action: "lock" | "sleep" | "restart" | "shutdown"
  ): Promise<{ ok: boolean; message: string }> {
    this.setState("alert", `Power action simulated: ${action.toUpperCase()}`);
    this.emit({
      type: "toast",
      toast: {
        tone: "warning",
        title: `Power Action Simulated: ${action.toUpperCase()}`,
        detail: "Frontend dry-run only; Python pc_control is untouched.",
      },
    });
    window.setTimeout(() => {
      if (this.state === "alert") this.setState("standby", "Ready for commands");
    }, 1800);
    return { ok: true, message: `Simulated ${action} command confirmed, sir.` };
  }

  public async listReminders(): Promise<ReminderItem[]> {
    return [...this.reminders];
  }

  public async addReminder(
    text: string,
    targetOrMinutes: string | number
  ): Promise<ReminderItem> {
    const target =
      typeof targetOrMinutes === "number"
        ? formatTargetDate(new Date(Date.now() + targetOrMinutes * 60_000))
        : targetOrMinutes;
    const item: ReminderItem = {
      id: uid(),
      text: text.trim(),
      target,
      sent: false,
      createdAt: nowTime(),
    };
    this.reminders = [item, ...this.reminders];
    this.emit({ type: "remindersUpdated", reminders: [...this.reminders] });
    this.emit({
      type: "toast",
      toast: {
        tone: "success",
        title: "Reminder Scheduled",
        detail: `${item.text} (${item.target})`,
      },
    });
    return item;
  }

  public async deleteReminder(id: string): Promise<void> {
    this.reminders = this.reminders.filter((r) => r.id !== id);
    this.emit({ type: "remindersUpdated", reminders: [...this.reminders] });
  }

  public async simulateFireReminder(id: string): Promise<void> {
    const target = this.reminders.find((r) => r.id === id);
    if (!target) return;
    this.reminders = this.reminders.map((r) =>
      r.id === id ? { ...r, sent: true } : r
    );
    this.emit({ type: "remindersUpdated", reminders: [...this.reminders] });
    const entry = await this.sendToMobile({
      text: `Friday Reminder: ${target.text}`,
    });
    this.emit({ type: "mobileDispatch", entry });
    this.speakReply(`Reminder alert, sir: ${target.text}`);
  }

  public async analyzeLocalFile(
    payload: FilePayload
  ): Promise<FileAnalysisResult> {
    this.setState("thinking", `Analyzing ${payload.name}...`);
    await new Promise((r) => setTimeout(r, 700));

    const ext = payload.name.split(".").pop()?.toLowerCase() ?? "txt";
    const isImage = payload.mimeType.startsWith("image/") ||
      ["png", "jpg", "jpeg", "gif", "webp", "bmp"].includes(ext);

    const fileType: FileAnalysisResult["fileType"] = isImage
      ? "image"
      : ext === "pdf"
        ? "pdf"
        : ext === "docx" || ext === "doc"
          ? "docx"
          : ext === "xlsx" || ext === "xls"
            ? "excel"
            : ext === "csv"
              ? "csv"
              : "text";

    const rawText = payload.textContent ?? "";
    const timings = isImage
      ? [
          {
            id: uid(),
            line: "Visual scan detected event notice: Tomorrow at 10:30 AM",
            suggestedText: `Follow up on ${payload.name}`,
            suggestedTarget: formatTargetDate(new Date(Date.now() + 86_400_000)),
            priority: 2 as const,
          },
        ]
      : extractTimingsFromText(rawText);

    const summary = isImage
      ? `Gemini Vision simulation inspected "${payload.name}" (${formatBytes(payload.size)}). Detected visual layout structure, readable labels, and high-contrast regions.`
      : rawText
        ? `Analyzed "${payload.name}" (${rawText.split(/\r?\n/).length} lines, ${formatBytes(payload.size)}). Extracted primary structure and ${timings.length} date/time reference(s).`
        : `Parsed binary ${fileType.toUpperCase()} document "${payload.name}" (${formatBytes(payload.size)}). Ready for full Python backend extraction in Phase 2.`;

    const keyPoints = isImage
      ? [
          `Image format: ${ext.toUpperCase()} (${formatBytes(payload.size)})`,
          "Visual OCR & object context pipeline ready for Gemini Vision",
          timings.length
            ? `${timings.length} schedule reference(s) flagged`
            : "No explicit deadline text detected",
        ]
      : [
          `Document type: ${fileType.toUpperCase()} • Size: ${formatBytes(payload.size)}`,
          rawText
            ? `First line preview: "${rawText.split(/\r?\n/)[0]?.slice(0, 72) || "(empty)"}"`
            : "Binary stream staged for pdfplumber / python-docx / openpyxl",
          timings.length
            ? `Detected ${timings.length} timing/deadline mention(s)`
            : "No explicit date/time lines detected in sample",
        ];

    const actionItems = timings.length
      ? ["Review detected deadlines below and schedule reminders in one click."]
      : ["Review extracted summary or send report to mobile."];

    const fullReport = [
      `FILE ANALYSIS REPORT — ${payload.name}`,
      `Type: ${fileType.toUpperCase()} | Size: ${formatBytes(payload.size)}`,
      "",
      "1. SUMMARY",
      summary,
      "",
      "2. KEY POINTS",
      ...keyPoints.map((k) => `- ${k}`),
      "",
      "3. DATES & DEADLINES",
      ...(timings.length
        ? timings.map((t) => `- [P${t.priority}] ${t.line}`)
        : ["- None detected"]),
      "",
      "4. ACTION ITEMS",
      ...actionItems.map((a) => `- ${a}`),
    ].join("\n");

    const result: FileAnalysisResult = {
      id: uid(),
      fileName: payload.name,
      fileType,
      sizeLabel: formatBytes(payload.size),
      previewText: rawText ? rawText.slice(0, 1200) : undefined,
      previewImageUrl: isImage ? payload.dataUrl : undefined,
      summary,
      keyPoints,
      timings,
      actionItems,
      fullReport,
    };

    this.speakReply(summary, {
      detailTitle: `FILE ANALYSIS — ${payload.name}`,
      detailContent: fullReport,
    });
    return result;
  }

  public async generateDocument(topic: string): Promise<DocArtifact> {
    const cleanTopic = topic.trim() || "Executive Brief";
    const safeName = cleanTopic
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "_")
      .replace(/^_|_$/g, "")
      .slice(0, 32);
    const doc: DocArtifact = {
      id: uid(),
      title: cleanTopic,
      filename: `${safeName || "friday_doc"}.docx`,
      createdAt: nowTime(),
      markdown: [
        `# ${cleanTopic}`,
        "",
        "## Executive Summary",
        `Generated by F.R.I.D.A.Y. Document AI (frontend simulation). This outline structures key objectives, system dependencies, and execution milestones for **${cleanTopic}**.`,
        "",
        "## Core Highlights",
        "- Modular architecture ready for automated python-docx export",
        "- Consistent typography, headers, and structured bullet blocks",
        "- Direct one-click dispatch to Telegram and Gmail mobile endpoints",
        "",
        "## Next Steps",
        "Connect `doc_handler.create_doc_from_content()` in Phase 2 to persist directly to `docs_folder`.",
      ].join("\n"),
    };
    this.docs = [doc, ...this.docs];
    this.emit({
      type: "toast",
      toast: {
        tone: "success",
        title: "Document Drafted",
        detail: doc.filename,
      },
    });
    return doc;
  }

  public async appendDocument(content: string): Promise<DocArtifact | null> {
    if (this.docs.length === 0) return null;
    const latest = this.docs[0];
    const updated: DocArtifact = {
      ...latest,
      markdown: `${latest.markdown}\n\n## Appended Note (${nowTime()})\n${content}`,
    };
    this.docs = [updated, ...this.docs.slice(1)];
    return updated;
  }

  public async sendToMobile(payload: {
    text?: string;
    filename?: string;
  }): Promise<MobileDispatchEntry> {
    const entry: MobileDispatchEntry = {
      id: uid(),
      kind: payload.filename ? "file" : "text",
      targetLabel: payload.filename ?? (payload.text?.slice(0, 42) || "Message"),
      telegramOk: true,
      emailOk: true,
      message: `Telegram + Email simulated dispatch succeeded (${nowTime()}).`,
      timestamp: nowTime(),
    };
    this.emit({ type: "mobileDispatch", entry });
    this.emit({
      type: "toast",
      toast: {
        tone: "success",
        title: "Mobile Dispatch Sent",
        detail: `${entry.targetLabel} → Telegram & Gmail`,
      },
    });
    return entry;
  }

  public async simulateIncomingCall(callerName = "Pepper Potts"): Promise<void> {
    const call = {
      id: uid(),
      callerName,
      sourceApp: "Windows Phone Link",
      timestamp: nowTime(),
    };
    this.emit({ type: "incomingCall", call });
    this.setState("alert", `Incoming call: ${callerName}`);
  }

  public async answerCall(): Promise<void> {
    this.emit({ type: "incomingCall", call: null });
    this.speakReply("Opening the Phone Link call for you, sir.");
  }

  public async declineCall(): Promise<void> {
    this.emit({ type: "incomingCall", call: null });
    this.speakReply("Call declined, sir.");
  }

  // Fallback window actions when running in browser
  public setViewMode(mode: ViewMode): void {
    this.emit({ type: "viewModeChanged", mode });
  }

  public setAlwaysOnTop(enabled: boolean): void {
    this.emit({
      type: "toast",
      toast: {
        tone: "info",
        title: enabled
          ? "Always-on-top requires PySide6 desktop shell"
          : "Always-on-top disabled",
      },
    });
  }

  public minimizeWindow(): void {
    this.emit({
      type: "toast",
      toast: {
        tone: "info",
        title: "Minimize works inside ui/desktop_shell.py",
      },
    });
  }

  public closeWindow(): void {
    this.emit({
      type: "toast",
      toast: {
        tone: "info",
        title: "Close works inside ui/desktop_shell.py",
      },
    });
  }

  public startWindowDrag(): void {
    // No-op in standalone browser
  }
}
