"""
message_summarizer.py — Natural spoken summaries and link-safe formatting for FRIDAY.

Converts raw URLs into conversational labels ("a YouTube Shorts", "an Instagram Reel")
and summarizes long WhatsApp/email messages into 1-2 crisp important takeaways.
"""

from __future__ import annotations

import logging
import re
from typing import Optional
from urllib.parse import urlparse

_logger = logging.getLogger("friday.summarizer")

_URL_RE = re.compile(r"(?:https?://[^\s<>'\"`]+|\bwww\.[^\s<>'\"`]+)", re.I)

_DOMAIN_LABEL_RE = re.compile(
    r"\b(?:youtube\.com|youtu\.be|instagram\.com|facebook\.com|fb\.watch|tiktok\.com|"
    r"twitter\.com|x\.com|linkedin\.com|github\.com|open\.spotify\.com|spotify\.com|"
    r"docs\.google\.com|drive\.google\.com|wa\.me|chat\.whatsapp\.com)/\S*",
    re.I,
)

_BOILERPLATE_PATTERNS = (
    r"\b(?:unsubscribe|view in browser|manage preferences|privacy policy|terms of service)\b.*$",
    r"\bsent from my (?:iphone|ipad|android|mobile)\b.*$",
    r"messages and calls are end-to-end encrypted\.?",
)


def describe_url(url: str) -> str:
    """Turn a raw URL into a short, natural spoken phrase."""
    raw = (url or "").strip().rstrip(".,!?;:)'\"")
    if not raw:
        return "a link"
    if not raw.lower().startswith(("http://", "https://")):
        raw = "https://" + raw

    try:
        parsed = urlparse(raw)
        host = (parsed.netloc or "").lower().lstrip("www.")
        path = (parsed.path or "").lower()
    except Exception:
        host = raw.lower()
        path = ""

    if "youtube.com" in host or host == "youtu.be":
        if "/shorts" in path:
            return "a YouTube Shorts"
        if "music.youtube.com" in host:
            return "a YouTube Music link"
        return "a YouTube video"

    if "instagram.com" in host:
        if "/reel" in path:
            return "an Instagram Reel"
        if "/stories" in path:
            return "an Instagram story"
        if "/p/" in path:
            return "an Instagram post"
        return "an Instagram link"

    if "facebook.com" in host or "fb.watch" in host:
        if "/reel" in path or "fb.watch" in host or "/watch" in path or "/videos" in path:
            return "a Facebook video"
        return "a Facebook link"

    if "tiktok.com" in host:
        return "a TikTok video"

    if host in ("x.com", "twitter.com") or host.endswith(".x.com") or host.endswith(".twitter.com"):
        return "a post on X"

    if "linkedin.com" in host:
        return "a LinkedIn link"

    if "github.com" in host:
        return "a GitHub link"

    if "spotify.com" in host:
        return "a Spotify link"

    if "docs.google.com" in host:
        return "a Google Docs link"

    if "drive.google.com" in host:
        return "a Google Drive link"

    if "reddit.com" in host or host == "redd.it":
        return "a Reddit post"

    if "whatsapp.com" in host or host == "wa.me":
        return "a WhatsApp link"

    return "a link"


def sanitize_links(text: str) -> str:
    """Replace any raw URLs in text with concise spoken media/link descriptions."""
    if not text:
        return ""

    def _repl(match: re.Match) -> str:
        return f" {describe_url(match.group(0))} "

    out = _URL_RE.sub(_repl, str(text))
    out = _DOMAIN_LABEL_RE.sub(_repl, out)
    # Collapse repeated adjacent identical link descriptions
    out = re.sub(r"\b(a link|a YouTube Shorts|an Instagram Reel|a YouTube video)(?:\s+\1)+\b", r"\1", out, flags=re.I)
    return re.sub(r"\s+", " ", out).strip()


def _is_link_only_message(raw_text: str) -> Optional[str]:
    """If text only contains URL(s) (with minimal filler like 'check this'), return its spoken label."""
    urls = _URL_RE.findall(raw_text or "") + _DOMAIN_LABEL_RE.findall(raw_text or "")
    if not urls:
        return None
    stripped = _URL_RE.sub(" ", raw_text or "")
    stripped = _DOMAIN_LABEL_RE.sub(" ", stripped)
    stripped = re.sub(r"[\W_]+", " ", stripped).strip().lower()
    filler_words = {"check", "this", "out", "see", "watch", "look", "link", "video", "reel", "shorts", "pls", "please"}
    rem_tokens = [w for w in stripped.split() if w not in filler_words]
    if not rem_tokens:
        return describe_url(urls[0])
    return None


def _extractive_summary(text: str, max_sentences: int = 2, max_chars: int = 165) -> str:
    """Pick the highest-signal 1-2 sentences offline when messages are long."""
    cleaned = re.sub(r"\s+", " ", text).strip()
    for pat in _BOILERPLATE_PATTERNS:
        cleaned = re.sub(pat, "", cleaned, flags=re.I).strip()
    if len(cleaned) <= max_chars:
        return cleaned

    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\s*[\r\n]+\s*", cleaned) if s.strip()]
    if len(sentences) <= 1:
        cut = cleaned[:max_chars].rsplit(" ", 1)[0].strip(" ,;:-")
        return f"{cut}..." if cut else f"{cleaned[:max_chars]}..."

    signal_words = (
        "important", "urgent", "please", "need", "tomorrow", "today", "tonight",
        "meeting", "call", "deadline", "submit", "interview", "offer", "schedule",
        "at ", "pm", "am", "send", "come", "reach", "ready", "confirm", "update",
        "accepted", "shortlisted", "cancelled", "changed", "?",
    )
    low_signal_starts = ("hi ", "hello ", "hey ", "good morning", "good afternoon", "good evening", "hope you are")

    scored = []
    for idx, sent in enumerate(sentences):
        sl = sent.lower()
        score = 0
        for kw in signal_words:
            if kw in sl:
                score += 2
        if sl.startswith(low_signal_starts):
            score -= 2
        if 20 <= len(sent) <= 150:
            score += 1
        # Slight preference for earlier core sentences when scores tie
        scored.append((score, -idx, idx, sent))

    scored.sort(reverse=True)
    chosen = sorted(scored[:max_sentences], key=lambda item: item[2])
    joined = " ".join(item[3] for item in chosen).strip()
    if len(joined) > max_chars:
        cut = joined[:max_chars].rsplit(" ", 1)[0].strip(" ,;:-")
        return f"{cut}..." if cut else f"{joined[:max_chars]}..."
    return joined


def summarize_content(
    raw_text: str,
    kind: str = "message",
    max_chars: int = 165,
    use_ai: bool = True,
) -> str:
    """
    Summarize a message/email body for spoken playback:
    - Converts raw links into friendly labels ("a YouTube Shorts", "an Instagram Reel")
    - Keeps concise text intact
    - Summarizes long text to extract the important point
    """
    text = str(raw_text or "").strip()
    if not text:
        return ""

    link_only = _is_link_only_message(text)
    if link_only:
        return link_only

    sanitized = sanitize_links(text)
    for pat in _BOILERPLATE_PATTERNS:
        sanitized = re.sub(pat, "", sanitized, flags=re.I).strip()

    if not sanitized:
        return ""

    sentences = [s for s in re.split(r"(?<=[.!?])\s+", sanitized) if s.strip()]
    if len(sanitized) <= max_chars and len(sentences) <= 2:
        return sanitized

    if use_ai:
        try:
            from gemini_brain import brain as gemini_brain

            if gemini_brain.is_available():
                prompt = (
                    f"Summarize only the most important message or action item from this {kind} "
                    f"in 1 or 2 short natural sentences (under 30 words total). "
                    f"Do not spell out URLs; refer to links naturally (e.g. a YouTube Shorts or Instagram Reel).\n\n"
                    f"Content:\n{sanitized[:1800]}"
                )
                ai_sum = gemini_brain.ask_question(
                    prompt,
                    system_prompt=(
                        "You are F.R.I.D.A.Y. Extract the key important takeaway from the message briefly and clearly. "
                        "Never repeat URLs or add filler."
                    ),
                    include_memory=False,
                )
                if ai_sum:
                    clean_ai = sanitize_links(ai_sum).strip()
                    if clean_ai:
                        return clean_ai
        except Exception as e:
            _logger.debug("AI message summarization skipped: %s", e)

    return _extractive_summary(sanitized, max_sentences=2, max_chars=max_chars)


def format_sender_summary(
    sender: str,
    raw_text: str,
    use_ai: bool = True,
) -> str:
    """Format a sender + message pair naturally without reading links or rambling."""
    who = (sender or "Someone").strip()
    link_only = _is_link_only_message(raw_text or "")
    if link_only:
        return f"{who} sent {link_only}."

    summary = summarize_content(raw_text, kind="WhatsApp message", max_chars=140, use_ai=use_ai)
    if not summary:
        return f"You received a message from {who}."
    # Avoid awkward repetition if summary already mentions sender
    if summary.lower().startswith(("a youtube", "an instagram", "a facebook", "a tiktok", "a post on x", "a linkedin", "a github", "a spotify", "a link")):
        return f"{who} sent {summary}."
    return f"{who}: {summary}"
