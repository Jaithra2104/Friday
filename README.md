<div align="center">

<img src="docs/assets/friday-hologram-hero.svg" alt="F.R.I.D.A.Y. 3.0 3D Holographic Arc Reactor" width="100%" />

<br/>

[![Python](https://img.shields.io/badge/Python-3.13-00e5ff?style=for-the-badge&logo=python&logoColor=white&labelColor=061224)](https://www.python.org/)
[![React](https://img.shields.io/badge/React_19-TypeScript-38bdf8?style=for-the-badge&logo=react&logoColor=white&labelColor=061224)](ui/frontend/package.json)
[![Three.js](https://img.shields.io/badge/3D_Reactor-Three.js_WebGL2-00ffa3?style=for-the-badge&logo=threedotjs&logoColor=white&labelColor=061224)](ui/frontend/src/components/reactor/ReactorCanvas.tsx)
[![PySide6](https://img.shields.io/badge/Desktop_Shell-PySide6_%2B_QWebChannel-38bdf8?style=for-the-badge&labelColor=061224)](ui/desktop_shell.py)
[![Gemini](https://img.shields.io/badge/Intelligence-Gemini_2.5_Flash-facc15?style=for-the-badge&logo=googlegemini&logoColor=white&labelColor=061224)](gemini_brain.py)
[![Supabase](https://img.shields.io/badge/Memory-Supabase_Persistent-00ffa3?style=for-the-badge&logo=supabase&logoColor=white&labelColor=061224)](memory_manager.py)

<p>
  <a href="#-3d-holographic-hud--interface-modes"><b>3D Hologram HUD</b></a> •
  <a href="#-how-friday-works"><b>Architecture</b></a> •
  <a href="#-whatsapp-email--smart-voice-capabilities"><b>WhatsApp &amp; Email AI</b></a> •
  <a href="#-interactive-voice-command-explorer"><b>Voice Commands</b></a> •
  <a href="#-setup--launch"><b>Setup &amp; Launch</b></a>
</p>

</div>

---

> [!NOTE]
> **F.R.I.D.A.Y. 3.0** transforms the classic Windows voice assistant into a **3D holographic desktop AI workstation** — combining a custom **Three.js + GLSL Arc Reactor HUD**, **Google Gemini 2.5 Flash** NLU, **Supabase cross-session memory**, **Windows UI Automation for WhatsApp**, **n8n + Gmail email intelligence**, and **link-free spoken summaries**.

---

## ⚛️ 3D Holographic HUD & Interface Modes

<div align="center">
  <img src="docs/assets/friday-command-deck.svg" alt="F.R.I.D.A.Y. Command Deck and Compact Orb HUD Showcase" width="100%" />
</div>

Built with **React 19 + TypeScript + Three.js (`WebGLRenderer`)** inside a frameless **PySide6 `QWebEngineView`** shell communicating exclusively over a trusted local **`QWebChannel`** bridge (`desktop_bridge.py`).

### Inside the Three.js Mark II Quantum Arc Reactor ([`ReactorCanvas.tsx`](ui/frontend/src/components/reactor/ReactorCanvas.tsx))

| Hologram Layer | Geometry & Shader Detail | Real-Time Reactivity |
|---|---|---|
| **Volumetric Plasma Core** | Custom GLSL vertex & fragment shaders ([`reactorShaders.ts`](ui/frontend/src/components/reactor/reactorShaders.ts)) | Shifts color, turbulence & energy per assistant state |
| **Volumetric Halo** | Additive billboard shader behind the reactor sphere | Expands softly with live speech / microphone level |
| **Wireframe Lattice Cage** | `IcosahedronGeometry` additive crystalline mesh | Counter-rotates dynamically around the plasma core |
| **12 Stator Emitter Coils** | 12 radially positioned `BoxGeometry` emitter fins | Pulses opacity synchronized with active voice amplitude |
| **3 Counter-Rotating Gimbal Rings** | 6 segmented precision arcs + 24 tick-marker torus + outer containment brackets | Orbit at independent 3D inclinations (interactive drag-to-orbit) |
| **240 Orbiting Particles & Shockwave** | 3D particle cloud + expanding shockwave `RingGeometry` | Accelerates on wake/listening/thinking events |
| **36-Bar Audio Spectrum** | Live FFT/amplitude spectrum (`AudioSpectrum.tsx`) | Synchronized with microphone input and TTS speech |

### Live Reactor States

<div align="center">

| State | Primary Color | Triggered When |
|---|---|---|
| `LOCKED` | `#ff4d6d` Crimson | Waiting for offline `"hello friday"` Vosk passphrase / UI unlock |
| `STANDBY` | `#00e5ff` Arc Cyan | Authenticated and listening silently in background / tray |
| `LISTENING` | `#00ffa3` Emerald | Active voice command capture & speaker verification |
| `THINKING` | `#38bdf8` / `#facc15` Gold | Parsing intent, retrieving Supabase memory, or executing actions |
| `SPEAKING` | `#00e5ff` / `#38bdf8` Sky | Delivering concise, link-free TTS spoken response |
| `ALERT` | `#fb7185` / `#f59e0b` Amber | Incoming Phone Link call, email alert, or confirmation prompt |

</div>

---

## 🧠 How FRIDAY Works

```mermaid
flowchart LR
    V["Voice / Text Input\n('Hello Friday')"] --> VA["Voice Auth & Speaker Verification\n(voice_auth.py + speaker_verifier.py)"]
    VA --> CE["Command Engine & Fast-Path\n(command_engine.py)"]
    CE -->|"Explicit Desktop / WhatsApp"| AD["Allowlisted Action Dispatcher\n(action_dispatcher.py)"]
    CE -->|"Natural Language / Follow-Up"| GB["Gemini 2.5 Flash Brain\n(gemini_brain.py)"]
    MM["Supabase Persistent Memory\n(memory_manager.py + conversation_manager.py)"] <--> GB
    GB --> AD

    AD --> WA["WhatsApp Desktop UIA\nUnread Scan, Open & Reply\n(whatsapp_automation.py)"]
    AD --> PC["Windows App & System Control\n(app_launcher.py, system_control.py, file_manager.py)"]
    AD --> EM["Email Intelligence\nn8n Webhook + Read-Only IMAP\n(email_integration.py)"]

    WA & EM & AD --> SUM["Link-Free Message Summarizer\n(message_summarizer.py)"]
    SUM --> TTS["Natural Voice & Hologram Bridge\n(voice_engine.py + desktop_bridge.py)"]
    TTS --> HUD["Three.js 3D Reactor HUD\n(Command Deck / Compact Orb)"]
```

<details>
<summary><b>🔍 Click to inspect the step-by-step execution pipeline</b></summary>

1. **Always-On Background Tray & Wake Gate:** Running `python friday.pyw` (or `start_friday.bat`) minimizes cleanly to the Windows system tray, keeps the microphone listener active even when closed to tray, and verifies your speaker embedding alongside the offline **Vosk `"hello friday"`** passphrase.
2. **Dual-Speed Understanding:** High-frequency desktop commands (`WhatsApp`, `Exit`, explicit controls) fast-path directly in `< 1 ms` via `command_engine.py`, while natural-language questions, pronoun follow-ups (`"close it"`, `"what project was I building?"`), and speech-error corrections (`"what sap"` → `WhatsApp`, `"crom"` → `Chrome`) route through `gemini_brain.py` hydrated with cross-session context.
3. **Cross-Session Memory (`memory_manager.py` & `conversation_manager.py`):** Conversations and facts persist to Supabase so FRIDAY recalls previous discussions across restarts, keeping permanent user preferences isolated from temporary cleanup policies.
4. **Safe Allowlisted Execution (`action_dispatcher.py`):** Gemini never runs shell commands directly. Every intent maps to validated Python handlers using argument arrays (`shell=False`), immediate execution for user-requested app/window closes (`Close Friday` / `Close this window`), and confirmation gates only for destructive PC power/file operations.
5. **Link-Free Voice Output (`message_summarizer.py` + `voice_engine.py`):** URLs are automatically translated into spoken media labels (*"a YouTube Shorts"*, *"an Instagram Reel"*, *"a LinkedIn link"*) and long messages are condensed to key takeaways before reaching `pyttsx3`.

</details>

---

## 💬 WhatsApp, Email & Smart Voice Capabilities

<table>
  <tr>
    <td width="50%" valign="top">
      <h3>📱 WhatsApp Live UIA &amp; Reply Engine</h3>
      <ul>
        <li><b>True Unread Detection (<code>whatsapp_automation.py</code>):</b> Inspects the live WhatsApp Desktop (<code>WhatsApp.Root.exe</code>) UI Automation tree, activates the <b>Unread</b> filter pill, and reads actual unread senders and counts (with OS toast fallback only when UIA is unavailable).</li>
        <li><b>Real Click + Verified Open:</b> Performs native Windows clicks inside <code>#pane-side</code> and verifies the active chat header/compose box, falling back cleanly to the sidebar search box if needed.</li>
        <li><b>Unread Queue Progression:</b> Say <code>"open"</code>, <code>"open next unread"</code>, or <code>"open message from Mom"</code> to step through unread conversations.</li>
        <li><b>Spoken Reply Flow:</b> Say <code>"reply like I'll reach in 10 minutes"</code> (replies directly in the open chat) or <code>"reply to Rahul saying ok"</code>; if no body is given, FRIDAY prompts once and sends your next phrase.</li>
      </ul>
    </td>
    <td width="50%" valign="top">
      <h3>📧 Real-Time Email &amp; Link-Free Summaries</h3>
      <ul>
        <li><b>n8n Webhook + Gmail IMAP (<code>email_integration.py</code>):</b> Local HTTP listener (<code>/webhook/email</code>) plus read-only IMAP polling classifies LinkedIn connections, job offers, interviews, certificates, OTPs, and placement updates.</li>
        <li><b>Immediate Spoken Alerts:</b> Announces arriving emails naturally (e.g., <i>"Sir, you got a new email: Rahul accepted your LinkedIn connection request."</i>) with tray &amp; fullscreen cards.</li>
        <li><b>Never Reads Raw URLs Aloud (<code>message_summarizer.py</code>):</b> Turns <code>youtube.com/shorts/...</code> into <i>"a YouTube Shorts"</i> and <code>instagram.com/reel/...</code> into <i>"an Instagram Reel"</i>, both in chat previews and globally inside <code>VoiceEngine.speak()</code>.</li>
        <li><b>Important-Point Condensation:</b> Summarizes long WhatsApp messages and email bodies into 1–2 concise sentences.</li>
      </ul>
    </td>
  </tr>
</table>

---

## 🎙️ Interactive Voice Command Explorer

<details open>
<summary><b>💬 WhatsApp &amp; Smart Replies</b></summary>

| Say This | What FRIDAY Does |
|---|---|
| `"Friday, check any messages from WhatsApp"` | Opens WhatsApp, toggles the Unread filter, lists unread senders & counts, and asks which to open |
| `"Open"` / `"Yes"` / `"Open next unread"` | Clicks the top (or next) unread chat and summarizes any shared links/messages |
| `"Open the message from Rahul"` | Switches directly to Rahul's chat via sidebar or live search |
| `"Read the WhatsApp message"` / `"What did he send?"` | Summarizes the latest unread/incoming messages in the open chat without reading URLs |
| `"Reply like I am on my way"` | Focuses the WhatsApp compose box in the active chat, pastes text, and sends it |
| `"Reply to Mom saying I'll call at 7"` | Opens Mom's chat and immediately sends the reply |

</details>

<details>
<summary><b>📧 Email Intelligence &amp; Phone Calls</b></summary>

| Say This | What FRIDAY Does |
|---|---|
| `"Check my email"` / `"Any placement emails?"` | Queries live IMAP + Supabase n8n webhook events and summarizes unread/priority mail |
| `"Read my latest email"` / `"What does that email say?"` | Summarizes the key content (link-free) and opens the reader card |
| `"Pick up"` / `"Reject"` | Answers or declines incoming Windows Phone Link call notifications |

</details>

<details>
<summary><b>🖥️ Universal Windows Apps, Files &amp; System Automation</b></summary>

| Say This | What FRIDAY Does |
|---|---|
| `"Open Chrome / VS Code / Spotify / WhatsApp"` | Dynamically discovers & launches Start Menu, UWP/Store, Registry, and PATH apps |
| `"Open Downloads"` / `"Find quarterly report file"` | Opens user directories or searches documents safely via `file_manager.py` |
| `"Volume up / Set volume to 60"` / `"Brightness down"` | Adjusts Windows `pycaw` audio or WMI display brightness |
| `"Close this window"` / `"Close Spotify"` | Immediately closes the active or named window cleanly (`WM_CLOSE`) |
| `"Close Friday"` / `"Exit the program"` | Cleanly terminates workers, mic threads, tray, and UI immediately |

</details>

<details>
<summary><b>🧠 Gemini Intelligence, Documents &amp; Persistent Memory</b></summary>

| Say This | What FRIDAY Does |
|---|---|
| `"Remember that I am building FRIDAY"` | Stores long-term project context in Supabase (`memory_manager.py`) |
| `"What project was I working on?"` | Retrieves relevant cross-session conversations & memories across restarts |
| `"Make a doc about Quantum Computing"` | Generates structured Markdown and creates an open `.docx` Word document |
| `"Analyze this file"` | Inspects PDF, DOCX, XLSX, CSV, TXT, or images with deadline extraction |
| `"Compact mode"` / `"Show me on big screen"` | Switches seamlessly between Command Deck, Compact Orb, and Fullscreen overlay |

</details>

---

## 📁 Project Architecture

<details>
<summary><b>🗂️ Click to expand full module map</b></summary>

```text
friday/
├── friday.pyw                    # Main desktop launcher (PySide6 HUD + backend services)
├── start_friday.bat              # Quick Windows startup script
├── config.py                     # .env & runtime configuration loader
├── desktop_bridge.py             # QWebChannel trusted local bridge (UI <-> Python)
│
├── gemini_brain.py               # Gemini 2.5 Flash structured intent + conversational Q&A
├── command_engine.py             # Fast rule-based NLU, transcription correction & entity parser
├── action_dispatcher.py          # Allowlisted intent router, confirmations & follow-up state
├── conversation_manager.py       # Multi-turn pronoun/anaphora resolution & session state
├── memory_manager.py             # Supabase cross-session memory, preferences & cleanup
│
├── whatsapp_automation.py        # Windows UIA WhatsApp unread scanner, opener & reply sender
├── message_summarizer.py         # Link descriptors (Shorts/Reels) & important-point summarizer
├── email_integration.py          # n8n HTTP webhook listener (:8765) + read-only Gmail IMAP
├── notification_watcher.py       # Windows wpndatabase.db watcher for Phone Link & WhatsApp
│
├── app_launcher.py               # Dynamic Windows Start Menu / UWP / Registry app catalog
├── system_control.py             # Volume, brightness, Windows settings, telemetry, power controls
├── file_manager.py               # Safe folder opening & user file search
├── voice_engine.py               # pyttsx3 COM-safe SpeechWorker + recognition worker
├── voice_auth.py                 # Offline Vosk passphrase authentication ("hello friday")
├── speaker_verifier.py           # Speaker voiceprint enrollment & environmental filtering
├── doc_handler.py                # Word (.docx) report generation
├── file_analyzer.py              # PDF / DOCX / XLSX / Image AI analysis
├── mobile_sender.py              # Telegram Bot + Email dispatch
├── reminder_store.py             # Persistent reminder scheduling & alerts
├── fullscreen_ui.py              # Auto-dismissing expanded response card overlay
│
├── ui/
│   ├── desktop_shell.py          # PySide6 QWebEngineView window, tray icon & mode switching
│   ├── INTEGRATION_GUIDE.md      # Frontend <-> Backend QWebChannel contract
│   └── frontend/                 # React 19 + TypeScript + Three.js 3D Arc Reactor HUD
│
├── docs/assets/                  # Animated 3D Hologram & HUD SVG showcase assets
├── tests/                        # Integration, intelligence & cross-session memory pytest suites
├── supabase_schema.sql           # Supabase tables, indexes, RLS policies & 72h cleanup SQL
├── .env.example                  # Safe environment variable template
└── chira_preferences.json        # Local optional preferences (placeholder values only in repo)
```

</details>

---

## 🚀 Setup & Launch

### 1. Install Python Dependencies
```powershell
pip install PySide6 google-genai python-dotenv supabase speechrecognition pyttsx3 wikipedia requests psutil pycaw comtypes pywin32 pyautogui pyperclip python-docx pdfplumber openpyxl vosk pyaudio pillow pystray pytest
```

### 2. Configure Environment (`.env`)
Copy [`.env.example`](.env.example) to `.env` (never commit `.env`):
```env
GEMINI_API_KEY=your_gemini_api_key_here
GEMINI_MODEL=gemini-2.5-flash

SUPABASE_URL=https://your-project.supabase.co
SUPABASE_SERVICE_ROLE_KEY=your_supabase_service_role_key_here

# Optional Email Intelligence (n8n Webhook + Gmail IMAP)
EMAIL_WEBHOOK_HOST=127.0.0.1
EMAIL_WEBHOOK_PORT=8765
EMAIL_ADDRESS=
EMAIL_APP_PASSWORD=
```
Optionally apply [`supabase_schema.sql`](supabase_schema.sql) in your Supabase SQL Editor for dedicated `friday_preferences`, `friday_conversations`, `friday_actions`, and `friday_email_events` tables with RLS enabled.

### 3. Build Frontend (Only Needed If Modifying `ui/frontend`)
```powershell
cd ui/frontend
npm install
npm run build
```

### 4. Launch F.R.I.D.A.Y.
```powershell
python friday.pyw
```
Or double-click [`start_friday.bat`](start_friday.bat). Say **`"hello friday"`** to unlock and engage the 3D holographic core.

### 5. Run Automated Tests
```powershell
python -m pytest tests/test_friday_v3_intelligence.py tests/test_friday_integration.py -v
```

---

<div align="center">
  <sub>Built by <b>Jaithra</b> • Windows 11 • Python 3.13 • Three.js WebGL2 • PySide6 • Gemini 2.5 Flash • Supabase</sub>
</div>
