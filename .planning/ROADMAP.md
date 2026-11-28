# Roadmap: F.R.I.D.A.Y. Stabilization & Feature Wiring

## Overview

Transform F.R.I.D.A.Y. from a fragile brownfield prototype with unwired modules and thread-safety hazards into a reliable, secure, and testable Windows desktop voice assistant.

- **Phase 1:** Core Runtime Stability & Thread-Safe Architecture (Qt signals, async startup auth, serialized SAPI5 TTS worker, graceful shutdown, mic error resilience)
- **Phase 2:** Security, Configuration & Integration Hardening (AST math, no `shell=True`, shutdown confirmation, unified config/secrets, HTTPS/header fixes, Groq role fix, `notification_watcher` & Selenium cleanup)
- **Phase 3:** Persistent Reminders & File Analysis Integration (wire & harden `reminder_store.py`, wire `file_analyzer.py` with main-thread `QFileDialog` and deadline-to-reminder flow)
- **Phase 4:** Launchers, Repository Hygiene & Offline Test Suite (`start_friday.bat` & `__file__` path fixes, untrack `.pyc`, `requirements.txt`, `pytest` suite with hardware/network mocks)

---

## Phases

**Phase Numbering:**
- Integer phases (`1`, `2`, `3`, `4`): Planned milestone work
- Decimal phases (e.g., `2.1`): Urgent insertions if needed during execution

- [ ] **Phase 1: Core Runtime Stability & Thread-Safe Architecture** - Fix Qt thread-safety, main-thread startup blocking, SAPI5 TTS collisions, graceful exit, and mic/audio error handling
- [ ] **Phase 2: Security, Configuration & Integration Hardening** - Remove `eval()` and `shell=True`, protect secrets/keys, fix Groq/weather/news/Phone Link/YouTube integration bugs
- [ ] **Phase 3: Persistent Reminders & File Analysis Integration** - Wire and harden `reminder_store.py` and `file_analyzer.py` end-to-end in `friday.pyw`
- [ ] **Phase 4: Launchers, Repository Hygiene & Offline Test Suite** - Fix launchers and relative paths, clean git index, add `requirements.txt`, and build offline `pytest` suite

---

## Phase Details

### Phase 1: Core Runtime Stability & Thread-Safe Architecture
**Goal**: Eliminate Qt UI crashes/freezes, SAPI5 COM collisions, and abrupt process exits so the assistant runs reliably across all background threads.
**Depends on**: Nothing (first phase)
**Requirements**: `CON-01`, `CON-02`, `CON-03`, `CON-04`, `CON-05`
**Success Criteria** (what must be TRUE):
  1. Calling `HologramUI.set_state()` and `HologramUI.update_status()` from background threads dispatches through Qt `Signal`/`Slot` without direct cross-thread widget mutation.
  2. `HologramUI` animates smoothly immediately on launch while `verify_voice()` runs in a background thread, and `voice_auth.py` always closes `PyAudio` streams in `try...finally`.
  3. Concurrent `speak()` calls from `voice_loop`, reminders, and call alerts serialize cleanly through a dedicated COM-initialized (`CoInitialize`) `SpeechWorker` thread without `runAndWait()` errors, and `voice_loop` still waits for speech completion before listening.
  4. Saying `"bye"` / `"exit"` / `"goodbye"` shuts down worker threads and exits the Qt event loop cleanly without `os._exit(0)`.
  5. Microphone initialization or read failures in `friday.pyw` and `main_runner.py` degrade gracefully with backoff instead of crashing or spinning.
**Plans**: TBD (created by `/gsd-plan-phase 1`)

### Phase 2: Security, Configuration & Integration Hardening
**Goal**: Eliminate code/shell injection risks, standardize credential/config loading, and fix broken external API and Windows watcher behaviors.
**Depends on**: Phase 1
**Requirements**: `SEC-01`, `SEC-02`, `SEC-03`, `SEC-04`, `SEC-05`, `SEC-06`, `SEC-07`, `SEC-08`, `SEC-09`
**Success Criteria** (what must be TRUE):
  1. `evaluate_math()` evaluates arithmetic safely via `ast` without `eval()`, handles `^` and standalone multiplication words cleanly, and does not corrupt normal commands containing `'x'`.
  2. `pc_control.open_app()` launches apps without `shell=True`, and `"shutdown"` / `"restart"` commands require explicit voice confirmation.
  3. All API keys and preferences resolve from CWD-independent `chira_preferences.json` (with env-var overrides and an untracked local override / example template pattern); no hardcoded placeholder weather/news keys remain in `friday.pyw`.
  4. `ask_groq()` succeeds with non-empty `conversation_history` (mapping `"model"` to `"assistant"`), `conversation_history` stays bounded, OpenWeather uses `https://` + `quote_plus` + `timeout`, and Gemini uses `x-goog-api-key` headers.
  5. `notification_watcher.py` uses `NamedTemporaryFile` (no `mktemp()`), ignores pre-existing historical call notifications on startup, bounds `_seen_ids`, and `play_youtube_video()` cleans up Selenium WebDriver resources.
**Plans**: TBD (created by `/gsd-plan-phase 2`)

### Phase 3: Persistent Reminders & File Analysis Integration
**Goal**: Wire `reminder_store.py` and `file_analyzer.py` end-to-end into `friday.pyw` with hardened persistence and thread-safe Qt file selection.
**Depends on**: Phase 1, Phase 2
**Requirements**: `REM-01`, `REM-02`, `REM-03`, `FIL-01`, `FIL-02`, `FIL-03`
**Success Criteria** (what must be TRUE):
  1. Creating, listing, and deleting reminders via voice persists to `reminders_data.json` across restarts, announces pending reminders at startup, and fires both TTS and mobile delivery without duplicate firing.
  2. `reminder_store.py` writes atomically (`os.replace`), protects `_loaded_ids` with `_lock`, generates collision-free IDs, and dispatches mobile alerts without blocking the scheduler loop.
  3. Saying `"analyze this file"` opens a `QFileDialog` safely on the Qt main thread, extracts content across supported formats (or sends images to Gemini Vision), displays full analysis in `FullscreenUI`, speaks the short summary, and offers to save detected deadlines (`find_timings()`) into `reminder_store`.
**Plans**: TBD (created by `/gsd-plan-phase 3`)

### Phase 4: Launchers, Repository Hygiene & Offline Test Suite
**Goal**: Align launchers, git tracking, and dependency manifests, and establish a repeatable offline `pytest` verification suite.
**Depends on**: Phase 1, Phase 2, Phase 3
**Requirements**: `OPS-01`, `OPS-02`, `OPS-03`, `OPS-04`
**Success Criteria** (what must be TRUE):
  1. `start_friday.bat` and all module config/asset paths work regardless of launch working directory or repo location (`%~dp0` / `__file__`).
  2. Tracked `__pycache__/*.pyc` artifacts are untracked from git and `requirements.txt` accurately captures all runtime + test dependencies.
  3. `pytest` runs cleanly offline in the workspace (`python -m pytest`) with all tests passing using mocked audio, TTS, GUI, Windows DB, and HTTP boundaries.
**Plans**: TBD (created by `/gsd-plan-phase 4`)

---

## Progress

**Execution Order:**
Phases execute in order: `1` → `2` → `3` → `4`.

| Phase | Plans Complete | Status | Completed |
|---|---|---|---|
| 1. Core Runtime Stability & Thread-Safe Architecture | 0/? | Not started | - |
| 2. Security, Configuration & Integration Hardening | 0/? | Not started | - |
| 3. Persistent Reminders & File Analysis Integration | 0/? | Not started | - |
| 4. Launchers, Repository Hygiene & Offline Test Suite | 0/? | Not started | - |
