#!/usr/bin/env python3
"""
KBrowser - Lightweight web browser for Linux Mint
Uses Python 3 + GTK3 + WebKit2GTK 4.1 via PyGObject

Features added:
1. Reopen closed tab (Ctrl+Shift+Z) - in-memory stack max 20
2. Downloads list (Ctrl+J) - persisted to downloads.json
"""

import os
import sys
import time
import json
import argparse
from pathlib import Path
from urllib.parse import urlparse, quote
from datetime import datetime
import re
import subprocess

import gi
gi.require_version('Gtk', '3.0')
gi.require_version('WebKit2', '4.1')

from gi.repository import Gtk, Gdk, GLib, Gio, WebKit2, Pango

# ============================================================================
# CONSTANTS
# ============================================================================

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/17.4 Safari/605.1.15"
)

APP_NAME = "KBrowser"
APP_ID = "io.github.kevinkieu.KBrowser"

DATA_DIR = Path.home() / ".local" / "share" / "kbrowser"

DEBUG_LOG = DATA_DIR / "debug.log"

def _debug_log(msg):
    """Append one line to debug.log (capped); never raise."""
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        if DEBUG_LOG.exists() and DEBUG_LOG.stat().st_size > 512_000:
            DEBUG_LOG.write_text("")
        with DEBUG_LOG.open("a", encoding="utf-8") as fh:
            fh.write(f"{time.strftime('%H:%M:%S')} {msg}\n")
    except OSError:
        pass
CACHE_DIR = Path.home() / ".cache" / "kbrowser"
SESSION_FILE = DATA_DIR / "tabs.json"
SETTINGS_FILE = DATA_DIR / "settings.json"
CONTENT_FILTERS_DIR = DATA_DIR / "content-filters"
BOOKMARKS_FILE = DATA_DIR / "bookmarks.json"
HISTORY_FILE = DATA_DIR / "history.json"
DOWNLOADS_FILE = DATA_DIR / "downloads.json"

DOWNLOAD_DIR = Path.home() / "Downloads"
HISTORY_MAX_ENTRIES = 500
BOOKMARKS_BAR_MAX_VISIBLE = 15
CLOSED_TABS_MAX = 20
DOWNLOADS_MAX = 100

# WebKitGTK has no API to cap disk cache bytes. We use the smallest cache model
# (DOCUMENT_BROWSER) and prune the cache directory at startup to this budget.
WEBKIT_DISK_CACHE_MAX_BYTES = 100 * 1024 * 1024


def trim_cache_directory(cache_dir: Path, max_bytes: int = WEBKIT_DISK_CACHE_MAX_BYTES) -> int:
    """Delete oldest cache files until the cache directory is <= max_bytes.
    Returns the number of bytes freed. Best-effort, never raises."""
    freed = 0
    try:
        files = []
        total = 0
        for root, _dirs, names in os.walk(cache_dir):
            for name in names:
                path = Path(root) / name
                try:
                    st = path.stat()
                except OSError:
                    continue
                if not path.is_file():
                    continue
                files.append((st.st_mtime, st.st_size, path))
                total += st.st_size
        if total <= max_bytes:
            return 0
        files.sort(key=lambda item: item[0])
        for _mtime, size, path in files:
            if total <= max_bytes:
                break
            try:
                path.unlink()
                total -= size
                freed += size
            except OSError:
                pass
    except OSError:
        pass
    return freed


# Background tab suspension: a normal tab not viewed for this many seconds
# gets its WebView destroyed while URL/title/favicon stay in tab state.
# Override for tests with env KBROWSER_SUSPEND_SECONDS (positive number).
SUSPEND_AFTER_SECONDS = 300

# User-selectable auto-suspension delays (in minutes), persisted in settings.json.
# 0 disables automatic background suspension; the manual "suspend now" button
# still works and lazy session restore still starts background tabs suspended.
SUSPEND_MINUTES_CHOICES = (0, 1, 5, 15)
DEFAULT_SUSPEND_MINUTES = 5


def parse_suspend_minutes(value, default=DEFAULT_SUSPEND_MINUTES) -> int:
    """Parse a suspend_minutes setting value, falling back on invalid input."""
    try:
        minutes = int(value)
    except (TypeError, ValueError):
        return default
    if minutes in SUSPEND_MINUTES_CHOICES:
        return minutes
    return default


def resolve_suspend_after_seconds(env_value=None) -> float:
    if env_value is None:
        env_value = os.environ.get("KBROWSER_SUSPEND_SECONDS")
    if env_value:
        try:
            value = float(env_value)
            if value > 0:
                return value
        except (TypeError, ValueError):
            pass
    return float(SUSPEND_AFTER_SECONDS)


def should_suspend_tab(suspended, is_current, is_private, is_home,
                       playing_audio, last_viewed, now, suspend_after,
                       auto_enabled=True) -> bool:
    """Pure decision for background tab suspension.

    When auto_enabled is False (auto-suspension switched off), no background
    tab is ever auto-suspended; the manual "suspend now" action is unaffected.
    """
    if not auto_enabled:
        return False
    if suspended:
        return False
    if is_current or is_private or is_home or playing_audio:
        return False
    if last_viewed is None:
        return False
    return (now - last_viewed) >= suspend_after


def is_manual_suspend_eligible(suspended, is_current, is_private,
                               is_home, playing_audio) -> bool:
    """Pure eligibility for the manual "suspend all background tabs now" action.

    Unlike auto-suspension this is independent of any timer: it still applies
    even when auto-suspension is switched off, but never touches the current
    tab, private tabs, home tabs or tabs currently playing audio.
    """
    return (not suspended and not is_current and not is_private
            and not is_home and not playing_audio)


def build_restore_plan(urls: list) -> list:
    """Lazy session restore: only the first (active) tab loads eagerly;
    every other restored tab starts suspended."""
    return [(url, i != 0) for i, url in enumerate(urls)]

# ============================================================================
# AD BLOCKING RULES
# ============================================================================

BLOCKED_DOMAINS = [
    "doubleclick.net", "googlesyndication.com", "googleadservices.com",
    "googletagmanager.com", "google-analytics.com", "analytics.google.com",
    "facebook.net", "connect.facebook.net", "scorecardresearch.com",
    "quantserve.com", "quantcount.com", "hotjar.com", "fullstory.com",
    "mixpanel.com", "segment.com", "segment.io", "amplitude.com",
    "chartbeat.com", "parsely.com", "newrelic.com", "nr-data.net",
    "clarity.ms", "mc.yandex.ru", "analytics.tiktok.com", "snap.licdn.com",
    "ads.linkedin.com", "bat.bing.com", "ct.pinterest.com", "alb.reddit.com",
    "q.quora.com", "analytics.twitter.com", "ads-api.twitter.com",
    "static.ads-twitter.com", "onesignal.com", "pushwoosh.com",
    "amazon-adsystem.com", "adnxs.com", "adsrvr.org", "criteo.com",
    "criteo.net", "taboola.com", "outbrain.com", "pubmatic.com",
    "rubiconproject.com", "openx.net", "casalemedia.com", "smartadserver.com",
    "adform.net", "bidswitch.net", "3lift.com", "sharethrough.com",
    "teads.tv", "moatads.com", "doubleverify.com", "adsafeprotected.com",
    "brandmetrics.com", "ads.yahoo.com", "adtechus.com", "advertising.com",
    "atdmt.com", "bluekai.com", "contextweb.com", "demdex.net",
    "everesttech.net", "exelator.com", "fastclick.net", "flurry.com",
    "imrworldwide.com", "krxd.net", "lijit.com", "liveintent.com",
    "media.net", "mediavine.com", "mookie1.com", "myvisualiq.net",
    "nxtck.com", "omtrdc.net", "pippio.com", "pixel.ad", "plista.com",
    "revcontent.com", "rlcdn.com", "serving-sys.com", "sitescout.com",
    "skimresources.com", "tapad.com", "tidaltv.com", "trackjs.com",
    "turn.com", "underdog.media", "zemanta.com",
]

NEVER_BLOCK_DOMAINS = [
    "youtube.com", "ytimg.com", "googlevideo.com", "google.com",
    "gstatic.com", "googleapis.com", "github.com", "githubusercontent.com",
]

YOUTUBE_AD_PATHS = [
    "/pagead/", "/ptracking", "/api/stats/ads", "/get_midroll_info",
    "/youtubei/v1/player/ad_break",
]

AD_COLLAPSE_CSS = r"""
/* Collapse blank ad containers left after network blocking */
ins.adsbygoogle,
[id^="google_ads"],
[id^="div-gpt-ad"],
[class*="ad-container"],
[class*="ads-container"],
[class*="banner-ads"],
[id*="banner_ads"],
iframe[src*="doubleclick"],
iframe[src*="googlesyndication"],
iframe[src*="googleadservices"] {
    display: none !important;
    visibility: hidden !important;
    height: 0 !important;
    width: 0 !important;
    margin: 0 !important;
    padding: 0 !important;
    border: none !important;
}
/* Collapse empty ad wrapper divs with typical ad-like dimensions */
div[id^="ad-wrapper"],
div[class^="ad-wrapper"] {
    display: none !important;
}
"""

YOUTUBE_AD_SKIP_SCRIPT = r"""
(function() {
    'use strict';
    if (window.__kbrowserYtAds) { return; }
    window.__kbrowserYtAds = true;
    
    var mutedByScript = false;
    var originalVolume = 1;
    
    var style = document.createElement('style');
    style.textContent = '\
        .ytp-ad-overlay-container { display: none !important; }\
        .ytp-ad-image-overlay { display: none !important; }\
        #masthead-ad { display: none !important; }\
        ytd-ad-slot-renderer { display: none !important; }\
        ytd-promoted-sparkles-web-renderer { display: none !important; }\
        ytd-display-ad-renderer { display: none !important; }\
        ytd-companion-slot-renderer { display: none !important; }\
        ytd-rich-item-renderer:has(ytd-ad-slot-renderer) { display: none !important; }\
        ytd-in-feed-ad-layout-renderer { display: none !important; }\
        ytd-banner-promo-renderer { display: none !important; }\
    ';
    document.head.appendChild(style);
    
    function isAdShowing() {
        var player = document.querySelector('.html5-video-player');
        return !!(player && player.classList.contains('ad-showing'));
    }
    
    function getVideoElement() {
        return document.querySelector('video.html5-main-video');
    }
    
    function clickSkipButtons() {
        var selectors = [
            '.ytp-skip-ad-button',
            '.ytp-ad-skip-button',
            '.ytp-ad-skip-button-modern'
        ];
        for (var i = 0; i < selectors.length; i++) {
            var btn = document.querySelector(selectors[i]);
            if (btn && !btn.disabled) {
                try { btn.click(); } catch (e) {}
                return true;
            }
        }
        return false;
    }
    
    function handleAd() {
        try {
            var video = getVideoElement();
            if (!video) { return; }
            
            if (!mutedByScript) {
                originalVolume = video.volume;
                mutedByScript = true;
                video.muted = true;
            }
            if (video.duration && video.duration < 120 && isFinite(video.duration)) {
                var adKey = (video.currentSrc || "") + "|" + video.duration;
                if (window.__kbrowserAdKey !== adKey) {
                    window.__kbrowserAdKey = adKey;
                    if (video.duration - video.currentTime > 2) {
                        video.currentTime = video.duration - 1.5;
                    }
                }
                video.playbackRate = (video.duration - video.currentTime > 1.6) ? 16 : 1;
            } else {
                video.playbackRate = 16;
            }
            
            clickSkipButtons();
        } catch (e) {}
    }
    
    function handleNoAd() {
        try {
            var video = getVideoElement();
            if (!video) { return; }
            
            video.playbackRate = 1;
            
            if (mutedByScript) {
                video.muted = false;
                video.volume = originalVolume;
                mutedByScript = false;
            }
        } catch (e) {}
    }
    
    setInterval(function() {
        try {
            if (isAdShowing()) {
                handleAd();
            } else {
                handleNoAd();
            }
        } catch (e) {}
    }, 500);
    
    try {
        var observer = new MutationObserver(function() {
            try {
                if (isAdShowing()) {
                    handleAd();
                } else {
                    handleNoAd();
                }
            } catch (e) {}
        });
        observer.observe(document.body, { childList: true, subtree: true });
    } catch (e) {}
})();
"""


# ============================================================================
# FILTERS.JSON LOADER
# ============================================================================

def load_filters_json() -> list | None:
    import gzip as gzip_module
    script_dir = Path(__file__).parent
    filters_json = script_dir / "filters.json"
    filters_json_gz = script_dir / "filters.json.gz"
    
    json_path = None
    is_gzip = False
    
    if filters_json.exists():
        json_path = filters_json
    elif filters_json_gz.exists():
        json_path = filters_json_gz
        is_gzip = True
    else:
        return None
    
    try:
        if is_gzip:
            with gzip_module.open(json_path, "rt", encoding="utf-8") as f:
                content = f.read()
        else:
            with open(json_path, "r", encoding="utf-8") as f:
                content = f.read()
        placeholder = json.loads(content)
        if isinstance(placeholder, dict) and "_gzip" in placeholder:
            with gzip_module.open(filters_json_gz, "rt", encoding="utf-8") as f:
                rules = json.load(f)
        else:
            rules = placeholder

        if not isinstance(rules, list):
            return None
        return rules
    except (json.JSONDecodeError, IOError, gzip_module.BadGzipFile) as e:
        print(f"Warning: Could not load filters.json: {e}", file=sys.stderr)
        return None


def _compute_filter_identifier() -> str:
    """Derive the WebKit content-filter identifier from a short SHA-256 hash of the
    filter source, so a changed filters.json recompiles the cached filter exactly
    once - no manual FILTER_VERSION bump.

    - filters.json (or .gz) loads cleanly: identifier hashes the raw file bytes.
    - missing/corrupt file (embedded fallback in use): a stable identifier derived
      from the embedded BLOCKED_DOMAINS + YOUTUBE_AD_PATHS, so that cache is stable.
    """
    import hashlib
    script_dir = Path(__file__).parent

    import gzip as gzip_module
    if load_filters_json() is not None:
        raw = b""
        try:
            if (script_dir / "filters.json.gz").exists():
                with gzip_module.open(script_dir / "filters.json.gz", "rb") as f:
                    raw = f.read()
            else:
                with open(script_dir / "filters.json", "rb") as f:
                    raw = f.read()
        except OSError:
            pass
        digest = hashlib.sha256(raw).hexdigest()[:12]
        return f"kbrowser-ads-hash-{digest}"

    embedded = json.dumps(
        {"blocked": BLOCKED_DOMAINS, "yt_paths": YOUTUBE_AD_PATHS}, sort_keys=True
    )
    digest = hashlib.sha256(embedded.encode("utf-8")).hexdigest()[:12]
    return f"kbrowser-ads-embedded-{digest}"


# WebKit content-filter identifier: derived from a short SHA-256 hash of the
# active filter source (filters.json bytes, or the embedded fallback list), so a
# changed filter file recompiles the cached WebKit filter exactly once.
FILTER_IDENTIFIER = _compute_filter_identifier()


def generate_content_blocker_rules() -> list:
    rules = load_filters_json()
    if rules is not None:
        print("Loaded rules from filters.json")
        filtered_rules = []
        for rule in rules:
            url_filter = rule.get("trigger", {}).get("url-filter", "")
            blocks_exception = False
            for domain in NEVER_BLOCK_DOMAINS:
                escaped = re.escape(domain)
                if re.search(rf'{escaped}[:/\\]', url_filter):
                    blocks_exception = True
                    break
            if not blocks_exception:
                filtered_rules.append(rule)
        return filtered_rules
    
    print("filters.json missing/corrupt, falling back to embedded list")
    rules = []
    
    for domain in BLOCKED_DOMAINS:
        escaped_domain = domain.replace(".", "\\.")
        url_filter = f"^https?://([^/]+\\.)?{escaped_domain}[:/]"
        rule = {
            "trigger": {"url-filter": url_filter},
            "action": {"type": "block"}
        }
        rules.append(rule)
    
    for path in YOUTUBE_AD_PATHS:
        escaped_path = path.replace("/", "\\/")
        url_filter = f"^https?://([^/]+\\.)?youtube\\.com{escaped_path}"
        rule = {
            "trigger": {"url-filter": url_filter},
            "action": {"type": "block"}
        }
        rules.append(rule)
    
    return rules


def validate_rules(rules: list) -> tuple:
    if not isinstance(rules, list):
        return False, "Rules must be a list"
    
    for i, rule in enumerate(rules):
        if not isinstance(rule, dict):
            return False, f"Rule {i} must be a dictionary"
        if "trigger" not in rule:
            return False, f"Rule {i} missing 'trigger'"
        if "action" not in rule:
            return False, f"Rule {i} missing 'action'"
        
        trigger = rule["trigger"]
        if not isinstance(trigger, dict):
            return False, f"Rule {i} trigger must be a dictionary"
        if "url-filter" not in trigger:
            return False, f"Rule {i} trigger missing 'url-filter'"
        
        try:
            re.compile(trigger["url-filter"])
        except re.error as e:
            return False, f"Rule {i} has invalid regex: {e}"
        
        action = rule["action"]
        if not isinstance(action, dict):
            return False, f"Rule {i} action must be a dictionary"
        if "type" not in action:
            return False, f"Rule {i} action missing 'type'"
        if action["type"] not in ("block", "ignore-hidden", "css-display-none", "ignore-previous-rules"):
            return False, f"Rule {i} action type must be 'block', 'ignore-hidden', 'css-display-none', or 'ignore-previous-rules'"
        if action["type"] == "css-display-none" and not action.get("selector"):
            return False, f"Rule {i} css-display-none requires selector in action"
    
    return True, None

# ============================================================================
# SETTINGS HELPER
# ============================================================================

def load_settings() -> dict:
    default_settings = {"ad_blocking_enabled": True,
                        "suspend_minutes": DEFAULT_SUSPEND_MINUTES}
    if not SETTINGS_FILE.exists():
        return default_settings
    try:
        with open(SETTINGS_FILE, "r") as f:
            settings = json.load(f)
        default_settings.update(settings)
        return default_settings
    except (json.JSONDecodeError, IOError) as e:
        print(f"Warning: Could not load settings: {e}", file=sys.stderr)
        return default_settings


def save_settings(settings: dict) -> bool:
    try:
        SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(SETTINGS_FILE, "w") as f:
            json.dump(settings, f, indent=2)
        return True
    except IOError as e:
        print(f"Warning: Could not save settings: {e}", file=sys.stderr)
        return False

# ============================================================================
# BOOKMARKS HELPER
# ============================================================================

def load_bookmarks() -> list:
    if not BOOKMARKS_FILE.exists():
        return []
    try:
        with open(BOOKMARKS_FILE, "r") as f:
            bookmarks = json.load(f)
        if isinstance(bookmarks, list):
            return bookmarks
        return []
    except (json.JSONDecodeError, IOError) as e:
        print(f"Warning: Could not load bookmarks: {e}", file=sys.stderr)
        return []


def save_bookmarks(bookmarks: list) -> bool:
    try:
        BOOKMARKS_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(BOOKMARKS_FILE, "w") as f:
            json.dump(bookmarks, f, indent=2, ensure_ascii=False)
        return True
    except IOError as e:
        print(f"Warning: Could not save bookmarks: {e}", file=sys.stderr)
        return False


def add_bookmark(title: str, url: str) -> dict:
    bookmarks = load_bookmarks()
    for bm in bookmarks:
        if bm.get("url") == url:
            return bm
    entry = {
        "title": title or url,
        "url": url,
        "added_at": datetime.now().isoformat()
    }
    bookmarks.append(entry)
    save_bookmarks(bookmarks)
    return entry


def remove_bookmark(url: str) -> bool:
    bookmarks = load_bookmarks()
    original_len = len(bookmarks)
    bookmarks = [bm for bm in bookmarks if bm.get("url") != url]
    if len(bookmarks) < original_len:
        save_bookmarks(bookmarks)
        return True
    return False


def is_bookmarked(url: str) -> bool:
    bookmarks = load_bookmarks()
    for bm in bookmarks:
        if bm.get("url") == url:
            return True
    return False

# ============================================================================
# HISTORY HELPER
# ============================================================================

def load_history() -> list:
    if not HISTORY_FILE.exists():
        return []
    try:
        with open(HISTORY_FILE, "r") as f:
            history = json.load(f)
        if isinstance(history, list):
            return history
        return []
    except (json.JSONDecodeError, IOError) as e:
        print(f"Warning: Could not load history: {e}", file=sys.stderr)
        return []


def save_history(history: list) -> bool:
    try:
        HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(HISTORY_FILE, "w") as f:
            json.dump(history, f, indent=2, ensure_ascii=False)
        return True
    except IOError as e:
        print(f"Warning: Could not save history: {e}", file=sys.stderr)
        return False


def add_history_entry(title: str, url: str) -> None:
    if not url or url.startswith("about:") or url.startswith("chrome:"):
        return
    
    history = load_history()
    
    if history and history[0].get("url") == url:
        history[0]["title"] = title or url
        history[0]["visited_at"] = datetime.now().isoformat()
    else:
        entry = {
            "title": title or url,
            "url": url,
            "visited_at": datetime.now().isoformat()
        }
        history.insert(0, entry)
    
    if len(history) > HISTORY_MAX_ENTRIES:
        history = history[:HISTORY_MAX_ENTRIES]
    
    save_history(history)


def clear_history() -> bool:
    try:
        HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(HISTORY_FILE, "w") as f:
            json.dump([], f)
        return True
    except IOError as e:
        print(f"Warning: Could not clear history: {e}", file=sys.stderr)
        return False


def search_history(query: str) -> list:
    history = load_history()
    if not query:
        return history
    
    query_lower = query.lower()
    results = []
    for entry in history:
        title = entry.get("title", "").lower()
        url = entry.get("url", "").lower()
        if query_lower in title or query_lower in url:
            results.append(entry)
    return results

# ============================================================================
# DOWNLOADS HELPER (NEW)
# ============================================================================

def load_downloads() -> list:
    if not DOWNLOADS_FILE.exists():
        return []
    try:
        with open(DOWNLOADS_FILE, "r") as f:
            downloads = json.load(f)
        if isinstance(downloads, list):
            return downloads
        return []
    except (json.JSONDecodeError, IOError) as e:
        print(f"Warning: Could not load downloads: {e}", file=sys.stderr)
        return []


def save_downloads(downloads: list) -> bool:
    try:
        DOWNLOADS_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(DOWNLOADS_FILE, "w") as f:
            json.dump(downloads, f, indent=2, ensure_ascii=False)
        return True
    except IOError as e:
        print(f"Warning: Could not save downloads: {e}", file=sys.stderr)
        return False


def add_download_record(filename: str, path: str, source_url: str, size_bytes: int | None, status: str) -> dict:
    """Add a download record. Cap at DOWNLOADS_MAX, newest first."""
    downloads = load_downloads()
    
    entry = {
        "filename": filename,
        "path": path,
        "source_url": source_url,
        "size_bytes": size_bytes,
        "finished_at": datetime.now().isoformat(),
        "status": status  # "done" or "failed"
    }
    
    downloads.insert(0, entry)
    
    if len(downloads) > DOWNLOADS_MAX:
        downloads = downloads[:DOWNLOADS_MAX]
    
    save_downloads(downloads)
    return entry


def clear_downloads() -> bool:
    try:
        DOWNLOADS_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(DOWNLOADS_FILE, "w") as f:
            json.dump([], f)
        return True
    except IOError as e:
        print(f"Warning: Could not clear downloads: {e}", file=sys.stderr)
        return False


def remove_download_record(path: str) -> bool:
    """Remove a download record by path."""
    downloads = load_downloads()
    original_len = len(downloads)
    downloads = [d for d in downloads if d.get("path") != path]
    if len(downloads) < original_len:
        save_downloads(downloads)
        return True
    return False


def human_readable_size(size_bytes: int | None) -> str:
    if size_bytes is None:
        return "Unknown"
    if size_bytes < 1024:
        return f"{size_bytes} B"
    if size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    if size_bytes < 1024 * 1024 * 1024:
        return f"{size_bytes / (1024 * 1024):.1f} MB"
    return f"{size_bytes / (1024 * 1024 * 1024):.1f} GB"


# ============================================================================
# BROWSER CLASS
# ============================================================================

class KBrowser(Gtk.Window):
    def __init__(self, application=None, urls=None, no_restore=False):
        super().__init__(application=application, title=APP_NAME)
        self.set_default_size(1200, 800)
        self.set_icon_name("kbrowser")

        self._setup_data_manager()

        # State
        self.tabs = []
        self.current_tab_idx = -1
        self.find_bar = None
        self.status_label = None
        self.progress_bar = None
        self.urls_to_restore = urls or []
        self.no_restore = no_restore

        # Ad blocking state
        self.settings = load_settings()
        self.ad_blocking_enabled = self.settings.get("ad_blocking_enabled", True)
        self.content_filter_store = None
        self.compiled_filter = None
        self.filter_compile_error = None
        self.youtube_script = None
        self.ad_collapse_style = None

        # Bookmarks state
        self.bookmarks = []
        self.bookmarks_bar = None
        self.bookmarks_overflow_menu = None

        # History completion
        self.completion_store = None
        self.completion = None

        # Star button guard
        self._updating_star_state = False

        # Closed tabs stack (NEW)
        self._closed_tabs = []  # Stack of {"url": str, "title": str}

        # Background tab suspension state
        self.suspend_minutes = parse_suspend_minutes(self.settings.get("suspend_minutes"))
        self.suspend_enabled = self.suspend_minutes > 0
        self.suspend_after_seconds = self.suspend_minutes * 60.0
        # Env override wins for tests (only ever enables suspension, never off).
        env_value = os.environ.get("KBROWSER_SUSPEND_SECONDS")
        if env_value:
            self.suspend_after_seconds = resolve_suspend_after_seconds(env_value)
            self.suspend_enabled = True
        self._suspend_timer_id = None
        self._destroyed = False
        self._resuming_tab_idx = None
        self._closing_tab = False

        # Build UI
        self._build_ui()

        # Connect window events
        self.connect("destroy", self._on_destroy)
        self.connect("delete-event", self._on_delete_event)

        # Setup keyboard shortcuts
        self._setup_accelerators()

        # Initialize ad blocking
        self._init_ad_blocking()

        # Restore or open initial tabs
        GLib.idle_add(self._restore_or_open_tabs)

    def _setup_data_manager(self):
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        trim_cache_directory(CACHE_DIR)

        self.data_manager = WebKit2.WebsiteDataManager(
            base_data_directory=str(DATA_DIR),
            base_cache_directory=str(CACHE_DIR),
        )

        cookie_manager = self.data_manager.get_cookie_manager()
        cookie_manager.set_persistent_storage(
            str(DATA_DIR / "cookies.sqlite"),
            WebKit2.CookiePersistentStorage.SQLITE,
        )
        cookie_manager.set_accept_policy(WebKit2.CookieAcceptPolicy.NO_THIRD_PARTY)

        self.web_context = WebKit2.WebContext.new_with_website_data_manager(self.data_manager)
        self.web_context.set_preferred_languages(["vi-VN", "vi", "en-US", "en"])
        # WebKitGTK exposes a cache model (DOCUMENT_BROWSER is the smallest
        # disk-cache mode) and a cache directory, but no API to cap disk cache
        # bytes; the base cache directory is set above on WebsiteDataManager.
        self.web_context.set_cache_model(WebKit2.CacheModel.DOCUMENT_BROWSER)

    def _init_ad_blocking(self):
        try:
            CONTENT_FILTERS_DIR.mkdir(parents=True, exist_ok=True)
            self.content_filter_store = WebKit2.UserContentFilterStore.new(str(CONTENT_FILTERS_DIR))
            
            try:
                self.youtube_script = WebKit2.UserScript.new(
                    YOUTUBE_AD_SKIP_SCRIPT,
                    WebKit2.UserScriptInjectionTime.END,
                    WebKit2.UserContentInjectedFrames.TOP_FRAME,
                    None,
                    None
                )
            except Exception as e:
                self.youtube_script = None
                print(f"Could not create YouTube script: {e}", file=sys.stderr)
            
            try:
                self.ad_collapse_style = WebKit2.UserStyleSheet.new(
                    AD_COLLAPSE_CSS,
                    WebKit2.UserContentInjectedFrames.TOP_FRAME,
                    WebKit2.UserStyleLevel.USER,
                    None,
                    ["*://*.youtube.com/*", "*://*.github.com/*",
                     "*://*.google.com/*"]
                )
            except Exception as e:
                self.ad_collapse_style = None
                print(f"Could not create ad collapse style: {e}", file=sys.stderr)
            
            self._load_compiled_filter()
            
            if self.ad_blocking_enabled and self.compiled_filter is None and self.filter_compile_error is None:
                self._compile_filter_sync()
        except Exception as e:
            self.filter_compile_error = f"Could not initialize content filter store: {e}"
            print(f"Ad blocking initialization error: {e}", file=sys.stderr)
        
        if self.ad_blocking_enabled:
            if self.compiled_filter:
                # The identifier prefix reveals which source produced the compiled
                # filter ("kbrowser-ads-hash-" vs "kbrowser-ads-embedded-"), without
                # re-reading filters.json here.
                if self.compiled_filter.get_identifier().startswith("kbrowser-ads-hash-"):
                    self.status_label.set_text("Chặn quảng cáo: đã tải filters.json")
                else:
                    self.status_label.set_text("Chặn quảng cáo: dùng danh sách nhúng (fallback)")

    def _load_compiled_filter(self):
        if self.content_filter_store is None:
            return
        
        def on_loaded(store, result, user_data):
            try:
                filter_obj = store.load_finish(result)
                self.compiled_filter = filter_obj
                print(f"Loaded compiled filter: {filter_obj.get_identifier()}")
            except Exception as e:
                self.compiled_filter = None
                print(f"Could not load existing filter, will compile: {e}", file=sys.stderr)
            finally:
                if self.ad_blocking_enabled and self.compiled_filter:
                    self._apply_filter_to_all_tabs()
        
        self._load_complete = False
        def _on_loaded_wait(store, result, user_data):
            try:
                on_loaded(store, result, user_data)
            finally:
                self._load_complete = True
        self.content_filter_store.load(FILTER_IDENTIFIER, None, _on_loaded_wait, None)
        
        ctx = GLib.MainContext.default()
        timeout = GLib.get_monotonic_time() + 5 * GLib.TIME_SPAN_SECOND
        while not self._load_complete and GLib.get_monotonic_time() < timeout:
            ctx.iteration(True)

    def _compile_filter_sync(self):
        if self.content_filter_store is None:
            return
        
        rules = generate_content_blocker_rules()
        is_valid, error = validate_rules(rules)
        if not is_valid:
            self.filter_compile_error = f"Invalid rules: {error}"
            print(f"Ad blocking rules validation failed: {error}", file=sys.stderr)
            return
        
        rules_file = CONTENT_FILTERS_DIR / "rules.json"
        try:
            with open(rules_file, "w") as f:
                json.dump(rules, f, indent=2)
        except IOError as e:
            self.filter_compile_error = f"Could not write rules file: {e}"
            print(f"Ad blocking rules write failed: {e}", file=sys.stderr)
            return
        
        gio_file = Gio.File.new_for_path(str(rules_file))
        self._compile_complete = False
        
        def on_saved(store, result, user_data):
            try:
                filter_obj = store.save_from_file_finish(result)
                self.compiled_filter = filter_obj
                print(f"Compiled filter: {filter_obj.get_identifier()}")
                self.filter_compile_error = None
                
                if self.ad_blocking_enabled:
                    self._apply_filter_to_all_tabs()
            except Exception as e:
                self.filter_compile_error = f"Filter compilation failed: {e}"
                print(f"Ad blocking compilation failed: {e}", file=sys.stderr)
            finally:
                self._compile_complete = True
        
        self.content_filter_store.save_from_file(FILTER_IDENTIFIER, gio_file, None, on_saved, None)
        
        ctx = GLib.MainContext.default()
        timeout = GLib.get_monotonic_time() + 5 * GLib.TIME_SPAN_SECOND
        while not self._compile_complete and GLib.get_monotonic_time() < timeout:
            ctx.iteration(True)
        
        if not self._compile_complete:
            self.filter_compile_error = "Filter compilation timed out"
            print("Ad blocking compilation timed out", file=sys.stderr)

    def _compile_filter(self):
        if self.content_filter_store is None:
            return
        
        rules = generate_content_blocker_rules()
        is_valid, error = validate_rules(rules)
        if not is_valid:
            self.filter_compile_error = f"Invalid rules: {error}"
            print(f"Ad blocking rules validation failed: {error}", file=sys.stderr)
            return
        
        rules_file = CONTENT_FILTERS_DIR / "rules.json"
        try:
            with open(rules_file, "w") as f:
                json.dump(rules, f, indent=2)
        except IOError as e:
            self.filter_compile_error = f"Could not write rules file: {e}"
            print(f"Ad blocking rules write failed: {e}", file=sys.stderr)
            return
        
        gio_file = Gio.File.new_for_path(str(rules_file))
        
        def on_saved(store, result, user_data):
            try:
                filter_obj = store.save_from_file_finish(result)
                self.compiled_filter = filter_obj
                print(f"Compiled filter: {filter_obj.get_identifier()}")
                self.filter_compile_error = None
                
                if self.ad_blocking_enabled:
                    self._apply_filter_to_all_tabs()
            except Exception as e:
                self.filter_compile_error = f"Filter compilation failed: {e}"
                print(f"Ad blocking compilation failed: {e}", file=sys.stderr)
        
        self.content_filter_store.save_from_file(FILTER_IDENTIFIER, gio_file, None, on_saved, None)

    def _apply_filter_to_all_tabs(self):
        if self.compiled_filter is None:
            return
        for webview, _, _, _, _, _, _ in self.tabs:
            if webview is None:
                continue
            self._add_filter_to_webview(webview)
            self._add_ad_collapse_style_to_webview(webview)

    def _add_filter_to_webview(self, webview):
        if self.compiled_filter is None:
            return
        user_content_manager = webview.get_user_content_manager()
        if user_content_manager is None:
            user_content_manager = WebKit2.UserContentManager.new()
            webview.set_user_content_manager(user_content_manager)
        try:
            user_content_manager.add_filter(self.compiled_filter)
        except Exception as e:
            print(f"Could not add filter to webview: {e}", file=sys.stderr)

    def _remove_filter_from_webview(self, webview):
        if self.compiled_filter is None:
            return
        user_content_manager = webview.get_user_content_manager()
        if user_content_manager is None:
            return
        try:
            user_content_manager.remove_filter_by_id(FILTER_IDENTIFIER)
        except Exception as e:
            print(f"Could not remove filter from webview: {e}", file=sys.stderr)
    
    def _add_youtube_script_to_webview(self, webview):
        if self.youtube_script is None:
            return
        user_content_manager = webview.get_user_content_manager()
        if user_content_manager is None:
            return
        try:
            user_content_manager.add_script(self.youtube_script)
        except Exception as e:
            print(f"Could not add YouTube script to webview: {e}", file=sys.stderr)
    
    def _remove_youtube_script_from_webview(self, webview):
        if self.youtube_script is None:
            return
        user_content_manager = webview.get_user_content_manager()
        if user_content_manager is None:
            return
        try:
            user_content_manager.remove_script(self.youtube_script)
        except Exception as e:
            print(f"Could not remove YouTube script from webview: {e}", file=sys.stderr)
    
    def _add_ad_collapse_style_to_webview(self, webview):
        if self.ad_collapse_style is None:
            return
        user_content_manager = webview.get_user_content_manager()
        if user_content_manager is None:
            user_content_manager = WebKit2.UserContentManager.new()
            webview.set_user_content_manager(user_content_manager)
        try:
            user_content_manager.add_style_sheet(self.ad_collapse_style)
        except Exception as e:
            print(f"Could not add ad collapse style to webview: {e}", file=sys.stderr)
    
    def _remove_ad_collapse_style_from_webview(self, webview):
        if self.ad_collapse_style is None:
            return
        user_content_manager = webview.get_user_content_manager()
        if user_content_manager is None:
            return
        try:
            user_content_manager.remove_style_sheet(self.ad_collapse_style)
        except Exception as e:
            print(f"Could not remove ad collapse style from webview: {e}", file=sys.stderr)

    def _toggle_ad_blocking(self):
        self.ad_blocking_enabled = not self.ad_blocking_enabled
        self.settings["ad_blocking_enabled"] = self.ad_blocking_enabled
        save_settings(self.settings)
        
        if self.ad_blocking_enabled:
            if self.compiled_filter:
                self._apply_filter_to_all_tabs()
            if self.youtube_script:
                for webview, _, _, _, _, _, _ in self.tabs:
                    if webview is not None:
                        self._add_youtube_script_to_webview(webview)
            if self.ad_collapse_style:
                for webview, _, _, _, _, _, _ in self.tabs:
                    if webview is not None:
                        self._add_ad_collapse_style_to_webview(webview)
            self.status_label.set_text("Đã bật chặn quảng cáo")
            if not self.compiled_filter:
                self._compile_filter()
                self.status_label.set_text("Đang biên dịch bộ lọc chặn quảng cáo...")
        else:
            for webview, _, _, _, _, _, _ in self.tabs:
                if webview is None:
                    continue
                self._remove_filter_from_webview(webview)
                self._remove_youtube_script_from_webview(webview)
                self._remove_ad_collapse_style_from_webview(webview)
            self.status_label.set_text("Đã tắt chặn quảng cáo")
        
        if hasattr(self, 'ad_block_toggle_btn'):
            self.ad_block_toggle_btn.set_active(self.ad_blocking_enabled)

    def _build_ui(self):
        main_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.add(main_box)

        self._build_toolbar(main_box)
        self._build_bookmarks_bar(main_box)
        self._build_tab_bar(main_box)
        self._build_progress_bar(main_box)
        self._build_status_bar(main_box)

        main_box.show_all()

    def _build_toolbar(self, parent):
        toolbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        toolbar.get_style_context().add_class("toolbar")
        toolbar.set_margin_start(8)
        toolbar.set_margin_end(8)
        toolbar.set_margin_top(6)
        toolbar.set_margin_bottom(6)
        parent.pack_start(toolbar, False, False, 0)

        self.back_btn = Gtk.Button.new_from_icon_name("go-previous-symbolic", Gtk.IconSize.BUTTON)
        self.back_btn.set_tooltip_text("Quay lại (Alt+Left)")
        self.back_btn.connect("clicked", self._on_back)
        self.back_btn.set_sensitive(False)
        toolbar.pack_start(self.back_btn, False, False, 0)

        self.forward_btn = Gtk.Button.new_from_icon_name("go-next-symbolic", Gtk.IconSize.BUTTON)
        self.forward_btn.set_tooltip_text("Tới (Alt+Right)")
        self.forward_btn.connect("clicked", self._on_forward)
        self.forward_btn.set_sensitive(False)
        toolbar.pack_start(self.forward_btn, False, False, 0)

        self.reload_btn = Gtk.Button.new_from_icon_name("view-refresh-symbolic", Gtk.IconSize.BUTTON)
        self.reload_btn.set_tooltip_text("Tải lại (Ctrl+R)")
        self.reload_btn.connect("clicked", self._on_reload)
        toolbar.pack_start(self.reload_btn, False, False, 0)

        self.stop_btn = Gtk.Button.new_from_icon_name("process-stop-symbolic", Gtk.IconSize.BUTTON)
        self.stop_btn.set_tooltip_text("Dừng (Esc)")
        self.stop_btn.connect("clicked", self._on_stop)
        toolbar.pack_start(self.stop_btn, False, False, 0)

        sep = Gtk.Separator(orientation=Gtk.Orientation.VERTICAL)
        toolbar.pack_start(sep, False, False, 4)

        self.address_entry = Gtk.Entry()
        self.address_entry.set_placeholder_text("Nhập địa chỉ hoặc tìm kiếm...")
        self.address_entry.connect("activate", self._on_address_activate)
        self.address_entry.connect("focus-in-event", self._on_address_focus)
        self.address_entry.connect("changed", self._on_address_changed)
        toolbar.pack_start(self.address_entry, True, True, 0)

        self._setup_completion()

        new_tab_btn = Gtk.Button.new_from_icon_name("tab-new-symbolic", Gtk.IconSize.BUTTON)
        new_tab_btn.set_tooltip_text("Tab mới (Ctrl+T)")
        new_tab_btn.connect("clicked", self._on_new_tab)
        toolbar.pack_start(new_tab_btn, False, False, 0)

        self.private_tab_btn = Gtk.Button.new_from_icon_name("folder-secret-symbolic", Gtk.IconSize.BUTTON)
        self.private_tab_btn.set_tooltip_text("Tab riêng (Ctrl+Shift+T)")
        self.private_tab_btn.connect("clicked", self._on_private_tab)
        toolbar.pack_start(self.private_tab_btn, False, False, 0)

        # Reopen closed tab button (NEW)
        self.reopen_tab_btn = Gtk.Button.new_from_icon_name("edit-undo-symbolic", Gtk.IconSize.BUTTON)
        self.reopen_tab_btn.set_tooltip_text("Khôi phục tab đã đóng (Ctrl+Shift+Z)")
        self.reopen_tab_btn.connect("clicked", self._on_reopen_closed_tab)
        toolbar.pack_start(self.reopen_tab_btn, False, False, 0)

        self.bookmark_star_btn = Gtk.ToggleButton()
        icon = Gtk.Image.new_from_icon_name("starred-symbolic", Gtk.IconSize.BUTTON)
        self.bookmark_star_btn.add(icon)
        self.bookmark_star_btn.set_tooltip_text("Dấu trang (Ctrl+D)")
        self.bookmark_star_btn.connect("toggled", self._on_bookmark_star_toggled)
        toolbar.pack_start(self.bookmark_star_btn, False, False, 0)

        self.ad_block_toggle_btn = Gtk.ToggleButton.new_with_label("Chặn quảng cáo")
        self.ad_block_toggle_btn.set_active(self.ad_blocking_enabled)
        self.ad_block_toggle_btn.set_tooltip_text("Bật/tắt chặn quảng cáo")
        self.ad_block_toggle_btn.connect("toggled", self._on_ad_block_toggle)
        toolbar.pack_start(self.ad_block_toggle_btn, False, False, 0)

        self._build_settings_menu(toolbar)

        find_btn = Gtk.Button.new_from_icon_name("edit-find-symbolic", Gtk.IconSize.BUTTON)
        find_btn.set_tooltip_text("Tìm trong trang (Ctrl+F)")
        find_btn.connect("clicked", self._on_find)
        toolbar.pack_start(find_btn, False, False, 0)

    def _build_settings_menu(self, toolbar):
        """⚙ settings menu: auto-suspension delay radio choices + suspend-now."""
        self._updating_suspend_radio = True
        self._suspend_radio = {}
        try:
            menu = Gtk.Menu()
            group = []
            for minutes, label in [(0, "Tắt ngủ đông"),
                                   (1, "1 phút"),
                                   (5, "5 phút"),
                                   (15, "15 phút")]:
                item = Gtk.RadioMenuItem.new_with_label(group, label)
                group.append(item)
                item.set_active(minutes == self.suspend_minutes)
                menu.append(item)
                self._suspend_radio[minutes] = item
            menu.append(Gtk.SeparatorMenuItem())
            self.suspend_now_item = Gtk.MenuItem.new_with_label("Cho tab nền ngủ ngay")
            self.suspend_now_item.set_tooltip_text(
                "Ngủ ngay mọi tab nền đủ điều kiện (không chạm tab đang xem, "
                "tab riêng, tab trang chủ, tab đang phát âm thanh)")
            self.suspend_now_item.connect("activate", self._on_suspend_all_now)
            menu.append(self.suspend_now_item)
            menu.show_all()
        finally:
            self._updating_suspend_radio = False

        self.settings_menu_btn = Gtk.MenuButton.new()
        icon = Gtk.Image.new_from_icon_name("preferences-system-symbolic", Gtk.IconSize.BUTTON)
        self.settings_menu_btn.add(icon)
        self.settings_menu_btn.set_tooltip_text("Cài đặt (ngủ đông tab nền)")
        self.settings_menu_btn.set_popup(menu)
        toolbar.pack_start(self.settings_menu_btn, False, False, 0)

        for minutes, item in self._suspend_radio.items():
            item.connect("toggled", self._on_suspend_radio_toggled, minutes)

    def _setup_completion(self):
        self.completion_store = Gtk.ListStore(str, str, bool)
        
        self.completion = Gtk.EntryCompletion()
        self.completion.set_model(self.completion_store)
        self.completion.set_text_column(0)
        self.completion.set_minimum_key_length(1)
        self.completion.set_popup_completion(True)
        self.completion.set_popup_set_width(True)
        
        self.completion.set_match_func(self._completion_match_func, None)
        
        renderer = Gtk.CellRendererText()
        self.completion.pack_start(renderer, True)
        self.completion.set_cell_data_func(renderer, self._completion_cell_data, None)
        
        self.completion.connect("match-selected", self._on_completion_match_selected)
        
        self.address_entry.set_completion(self.completion)

    def _completion_match_func(self, completion, key, iter, user_data):
        model = completion.get_model()
        title = model.get_value(iter, 0).lower()
        url = model.get_value(iter, 1).lower()
        key_lower = key.lower()
        return key_lower in title or key_lower in url

    def _completion_cell_data(self, completion, renderer, model, iter, user_data):
        is_bookmark = model.get_value(iter, 2)
        title = model.get_value(iter, 0)
        url = model.get_value(iter, 1)
        label = f"{title}  —  {url}" if title and title != url else url
        renderer.set_property("text", f"⭐ {label}" if is_bookmark else label)

    def _on_completion_match_selected(self, completion, model, iter):
        url = model.get_value(iter, 1)
        if url:
            self._navigate_current_tab(url)
        return True

    def _on_ad_block_toggle(self, btn):
        self._toggle_ad_blocking()

    def _build_bookmarks_bar(self, parent):
        self.bookmarks_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        self.bookmarks_bar.get_style_context().add_class("bookmarks-bar")
        self.bookmarks_bar.set_margin_start(8)
        self.bookmarks_bar.set_margin_end(8)
        self.bookmarks_bar.set_margin_top(4)
        self.bookmarks_bar.set_margin_bottom(4)
        parent.pack_start(self.bookmarks_bar, False, False, 0)
        
        self.bookmarks_overflow_btn = Gtk.Button.new_with_label("»")
        self.bookmarks_overflow_btn.set_no_show_all(True)
        self.bookmarks_overflow_btn.set_tooltip_text("Thêm dấu trang")
        self.bookmarks_overflow_btn.connect("clicked", self._on_bookmarks_overflow)
        self.bookmarks_bar.pack_end(self.bookmarks_overflow_btn, False, False, 0)
        
        self._refresh_bookmarks_bar()

    def _build_tab_bar(self, parent):
        self.notebook = Gtk.Notebook()
        self.notebook.set_scrollable(True)
        self.notebook.set_tab_pos(Gtk.PositionType.TOP)
        self.notebook.connect("switch-page", self._on_tab_switch)
        self.notebook.connect("page-added", self._on_page_added)
        parent.pack_start(self.notebook, True, True, 0)

    def _build_progress_bar(self, parent):
        self.progress_bar = Gtk.ProgressBar()
        self.progress_bar.set_margin_start(8)
        self.progress_bar.set_margin_end(8)
        parent.pack_start(self.progress_bar, False, False, 0)

    def _build_status_bar(self, parent):
        status_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        status_bar.get_style_context().add_class("statusbar")
        status_bar.set_margin_start(8)
        status_bar.set_margin_end(8)
        status_bar.set_margin_top(4)
        status_bar.set_margin_bottom(4)
        parent.pack_start(status_bar, False, False, 0)

        self.status_label = Gtk.Label(label="Sẵn sàng")
        self.status_label.set_xalign(0)
        status_bar.pack_start(self.status_label, True, True, 0)

    def _setup_accelerators(self):
        accel_group = Gtk.AccelGroup()
        self.add_accel_group(accel_group)

        key, mod = Gtk.accelerator_parse("<Ctrl>t")
        accel_group.connect(key, mod, Gtk.AccelFlags.VISIBLE, self._accel_new_tab)

        key, mod = Gtk.accelerator_parse("<Ctrl><Shift>t")
        accel_group.connect(key, mod, Gtk.AccelFlags.VISIBLE, self._accel_private_tab)

        key, mod = Gtk.accelerator_parse("<Ctrl>w")
        accel_group.connect(key, mod, Gtk.AccelFlags.VISIBLE, self._accel_close_tab)

        key, mod = Gtk.accelerator_parse("<Ctrl><Shift>Tab")
        accel_group.connect(key, mod, Gtk.AccelFlags.VISIBLE, self._accel_prev_tab)

        key, mod = Gtk.accelerator_parse("<Ctrl>Tab")
        accel_group.connect(key, mod, Gtk.AccelFlags.VISIBLE, self._accel_next_tab)

        key, mod = Gtk.accelerator_parse("<Ctrl>l")
        accel_group.connect(key, mod, Gtk.AccelFlags.VISIBLE, self._accel_focus_address)

        key, mod = Gtk.accelerator_parse("<Ctrl>r")
        accel_group.connect(key, mod, Gtk.AccelFlags.VISIBLE, self._accel_reload)

        key, mod = Gtk.accelerator_parse("F5")
        accel_group.connect(key, mod, Gtk.AccelFlags.VISIBLE, self._accel_reload)

        key, mod = Gtk.accelerator_parse("<Alt>Left")
        accel_group.connect(key, mod, Gtk.AccelFlags.VISIBLE, self._accel_back)

        key, mod = Gtk.accelerator_parse("<Alt>Right")
        accel_group.connect(key, mod, Gtk.AccelFlags.VISIBLE, self._accel_forward)

        key, mod = Gtk.accelerator_parse("<Ctrl>plus")
        accel_group.connect(key, mod, Gtk.AccelFlags.VISIBLE, self._accel_zoom_in)

        key, mod = Gtk.accelerator_parse("<Ctrl>minus")
        accel_group.connect(key, mod, Gtk.AccelFlags.VISIBLE, self._accel_zoom_out)

        key, mod = Gtk.accelerator_parse("<Ctrl>0")
        accel_group.connect(key, mod, Gtk.AccelFlags.VISIBLE, self._accel_zoom_reset)

        key, mod = Gtk.accelerator_parse("<Ctrl>f")
        accel_group.connect(key, mod, Gtk.AccelFlags.VISIBLE, self._accel_find)

        key, mod = Gtk.accelerator_parse("<Ctrl>d")
        accel_group.connect(key, mod, Gtk.AccelFlags.VISIBLE, self._accel_bookmark)

        key, mod = Gtk.accelerator_parse("<Ctrl>h")
        accel_group.connect(key, mod, Gtk.AccelFlags.VISIBLE, self._accel_history)

        # Downloads list (NEW)
        key, mod = Gtk.accelerator_parse("<Ctrl>j")
        accel_group.connect(key, mod, Gtk.AccelFlags.VISIBLE, self._accel_downloads)

        # Reopen closed tab (NEW)
        key, mod = Gtk.accelerator_parse("<Ctrl><Shift>z")
        accel_group.connect(key, mod, Gtk.AccelFlags.VISIBLE, self._accel_reopen_closed_tab)

        key, mod = Gtk.accelerator_parse("Escape")
        accel_group.connect(key, mod, Gtk.AccelFlags.VISIBLE, self._accel_escape)

    # -------------------------------------------------------------------------
    # TAB MANAGEMENT
    # -------------------------------------------------------------------------

    def _wire_webview(self, webview, load_changed_cb):
        """Apply RAM/UX settings and connect signals common to all WebViews."""
        settings = webview.get_settings()
        settings.set_user_agent(USER_AGENT)
        # Page cache keeps full page snapshots in RAM; off everywhere.
        settings.set_enable_page_cache(False)
        # Block background autoplay: media playback needs a user gesture.
        settings.set_media_playback_requires_user_gesture(True)

        webview.connect("notify::title", self._on_title_changed)
        webview.connect("notify::favicon", self._on_favicon_changed)
        webview.connect("load-changed", load_changed_cb)
        webview.connect("web-process-terminated", self._on_web_process_terminated)
        webview.connect("notify::uri", self._on_uri_changed)
        webview.connect("decide-policy", self._on_decide_policy)
        webview.connect("create", self._on_webview_create)
        webview.connect("authenticate", self._on_authenticate)
        webview.connect("insecure-content-detected", self._on_insecure_content)
        webview.connect("load-failed", self._on_load_failed)
        webview.connect("notify::estimated-load-progress", self._on_load_progress)
        webview.connect("notify::can-go-back", self._on_can_go_back)
        webview.connect("notify::can-go-forward", self._on_can_go_forward)
        webview.connect("permission-request", self._on_permission_request)
        webview.connect("load-failed-with-tls-errors", self._on_tls_error)

    def _build_tab_label(self, initial_title="Tab mới", icon_name="text-html"):
        label_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        label_box.set_margin_start(4)
        label_box.set_margin_end(4)

        favicon_img = Gtk.Image()
        favicon_img.set_from_icon_name(icon_name, Gtk.IconSize.MENU)
        label_box.pack_start(favicon_img, False, False, 0)

        title_label = Gtk.Label(label=initial_title)
        title_label.set_max_width_chars(20)
        label_box.set_size_request(170, -1)
        title_label.set_ellipsize(Pango.EllipsizeMode.END)
        label_box.pack_start(title_label, True, True, 0)

        close_btn = Gtk.Button.new_from_icon_name("window-close-symbolic", Gtk.IconSize.MENU)
        close_btn.set_relief(Gtk.ReliefStyle.NONE)
        close_btn.connect("clicked", self._on_close_tab_clicked, len(self.tabs))
        label_box.pack_start(close_btn, False, False, 0)

        label_box.show_all()
        return label_box, close_btn, favicon_img, title_label

    def _apply_ad_components(self, webview):
        if self.ad_blocking_enabled and self.compiled_filter:
            self._add_filter_to_webview(webview)
        if self.ad_blocking_enabled and self.youtube_script:
            self._add_youtube_script_to_webview(webview)
        if self.ad_blocking_enabled and self.ad_collapse_style:
            self._add_ad_collapse_style_to_webview(webview)

    def _new_tab_state(self, url=None, is_home=False, title=None):
        return {
            "url": url or "",
            "title": title or ("Trang chủ KBrowser" if is_home else (url or "Tab mới")),
            "favicon": None,
            "suspended": False,
            "last_viewed": GLib.get_monotonic_time() / 1_000_000.0,
            "placeholder": None,
            "is_home": is_home,
        }

    def create_tab(self, url=None, focus=True, background=False, suspended=False):
        if suspended:
            return self.create_suspended_tab(url, focus=focus)

        webview = WebKit2.WebView.new_with_context(self.web_context)
        self._wire_webview(webview, self._on_load_changed)

        label_box, close_btn, favicon_img, title_label = self._build_tab_label()

        tab_idx = self.notebook.append_page(webview, label_box)
        webview.show()

        state = self._new_tab_state(url=url, is_home=(url is None))
        self.tabs.append((webview, label_box, close_btn, favicon_img, title_label, None, state))

        self._apply_ad_components(webview)

        if url:
            webview.load_uri(url)
        else:
            self._load_home_page(webview)

        if focus and not background:
            self.notebook.set_current_page(tab_idx)

        return tab_idx

    def create_suspended_tab(self, url, title=None, favicon=None, focus=False):
        """Create a tab that starts suspended (placeholder page, no WebView)."""
        display_title = title or url
        label_box, close_btn, favicon_img, title_label = self._build_tab_label(
            initial_title=display_title
        )
        if favicon is not None:
            favicon_img.set_from_pixbuf(favicon)

        placeholder = self._build_suspended_placeholder(display_title, url)
        tab_idx = self.notebook.append_page(placeholder, label_box)
        placeholder.show_all()

        state = self._new_tab_state(url=url, is_home=False, title=display_title)
        state["suspended"] = True
        state["favicon"] = favicon
        state["placeholder"] = placeholder
        self._set_tab_label_visual(label_box, title_label, display_title, suspended=True)

        self.tabs.append((None, label_box, close_btn, favicon_img, title_label, None, state))

        if focus:
            self.notebook.set_current_page(tab_idx)
        return tab_idx

    def _build_suspended_placeholder(self, title, url):
        event_box = Gtk.EventBox()
        event_box.set_visible_window(False)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.set_valign(Gtk.Align.CENTER)
        box.set_halign(Gtk.Align.CENTER)
        heading = Gtk.Label()
        heading.set_markup("<b>💤 Tab đang treo để tiết kiệm RAM</b>")
        url_label = Gtk.Label(label=url)
        url_label.set_line_wrap(True)
        url_label.set_max_width_chars(80)
        url_label.set_opacity(0.7)
        hint = Gtk.Label(label="Bấm vào đây hoặc chuyển tới tab này để tải lại trang.")
        hint.set_opacity(0.7)
        box.pack_start(heading, False, False, 0)
        box.pack_start(url_label, False, False, 0)
        box.pack_start(hint, False, False, 0)
        event_box.add(box)
        event_box.connect("button-press-event", self._on_placeholder_clicked)
        event_box.show_all()
        return event_box

    def _on_placeholder_clicked(self, widget, event):
        idx = self.notebook.get_current_page()
        if 0 <= idx < len(self.tabs):
            self._resume_tab(idx)
        return False

    def _set_tab_label_visual(self, label_box, title_label, title, suspended):
        if suspended:
            title_label.set_text(f"💤 {title or 'Tab'}")
            attrs = Pango.AttrList()
            attrs.insert(Pango.attr_style_new(Pango.Style.ITALIC))
            title_label.set_attributes(attrs)
            title_label.set_opacity(0.6)
            label_box.set_tooltip_text(f"Tab đang treo: {title or ''}")
        else:
            title_label.set_text(title or "Tab mới")
            title_label.set_attributes(None)
            title_label.set_opacity(1.0)
            label_box.set_tooltip_text(None)

    def _load_home_page(self, webview):
        webview.load_html(self._get_home_page_html(), "about:blank")

    def _get_home_page_html(self) -> str:
        bookmarks = load_bookmarks()
        shortcut_items = ""
        for bm in bookmarks[:9]:
            title = bm.get("title", "Bookmark")
            url = bm.get("url", "#")
            title_escaped = title.replace('"', '&quot;')
            url_escaped = url.replace('"', '&quot;')
            shortcut_items += f'''
        <a class="shortcut" href="{url_escaped}" title="{title_escaped}">
            <span class="shortcut-icon">⭐</span>
            <span class="shortcut-label">{title_escaped}</span>
        </a>'''
        
        return f"""
<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Trang chủ KBrowser</title>
<style>
* {{ margin: 0; padding: 0; box-sizing: border-box; }}
body {{
    font-family: system-ui, -apple-system, sans-serif;
    background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
    min-height: 100vh;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    padding: 20px;
}}
.container {{
    background: white;
    border-radius: 16px;
    padding: 40px;
    box-shadow: 0 10px 40px rgba(0,0,0,0.2);
    text-align: center;
    max-width: 600px;
    width: 100%;
}}
h1 {{ font-size: 2.5rem; color: #333; margin-bottom: 8px; }}
.subtitle {{ color: #666; margin-bottom: 30px; font-size: 1rem; }}
.search-box {{ display: flex; gap: 10px; margin-bottom: 30px; }}
.search-box input {{
    flex: 1; padding: 12px 16px; border: 2px solid #e0e0e0;
    border-radius: 8px; font-size: 1rem; outline: none;
    transition: border-color 0.2s;
}}
.search-box input:focus {{ border-color: #667eea; }}
.search-box button {{
    padding: 12px 24px; background: #667eea; color: white;
    border: none; border-radius: 8px; font-size: 1rem;
    cursor: pointer; transition: background 0.2s;
}}
.search-box button:hover {{ background: #5a6fd6; }}
.shortcuts {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 15px; }}
.shortcut {{
    display: flex; flex-direction: column; align-items: center;
    padding: 15px; border-radius: 8px; background: #f5f5f5;
    text-decoration: none; color: #333; transition: background 0.2s;
}}
.shortcut:hover {{ background: #e8e8e8; }}
.shortcut-icon {{ font-size: 1.5rem; margin-bottom: 5px; }}
.shortcut-label {{ font-size: 0.85rem; }}
</style>
</head>
<body>
<div class="container">
    <h1>KBrowser</h1>
    <p class="subtitle">Trình duyệt web nhẹ cho Linux Mint</p>
    <form class="search-box" onsubmit="return doSearch(event)">
        <input type="text" id="searchInput" placeholder="Tìm kiếm trên Google..." autofocus>
        <button type="submit">Tìm</button>
    </form>
    <div class="shortcuts">
        {shortcut_items}
        <a class="shortcut" href="https://www.google.com">
            <span class="shortcut-icon">🔍</span>
            <span class="shortcut-label">Google</span>
        </a>
        <a class="shortcut" href="https://www.youtube.com">
            <span class="shortcut-icon">▶️</span>
            <span class="shortcut-label">YouTube</span>
        </a>
        <a class="shortcut" href="https://github.com">
            <span class="shortcut-icon">📦</span>
            <span class="shortcut-label">GitHub</span>
        </a>
    </div>
</div>
<script>
function doSearch(e) {{
    e.preventDefault();
    var q = document.getElementById('searchInput').value.trim();
    if (q) {{
        window.location.href = 'https://www.google.com/search?q=' + encodeURIComponent(q);
    }}
    return false;
}}
</script>
</body>
</html>
"""

    def _on_private_tab(self, btn):
        self._create_private_tab()

    def _create_private_tab(self):
        dialog = Gtk.Dialog(
            title="Tab riêng - Chọn thời gian chờ",
            transient_for=self,
            flags=Gtk.DialogFlags.MODAL
        )
        dialog.set_default_size(350, 180)
        
        content = dialog.get_content_area()
        content.set_margin_start(16)
        content.set_margin_end(16)
        content.set_margin_top(16)
        content.set_margin_bottom(16)
        
        label = Gtk.Label(label="Chọn thời gian không hoạt động để tự động đóng tab:")
        label.set_margin_bottom(12)
        content.pack_start(label, False, False, 0)
        
        timeout_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.timeout_radio = {}
        radio_group = []
        for minutes in [5, 15, 30, 60]:
            radio = Gtk.RadioButton.new_with_label_from_widget(
                radio_group[0] if radio_group else None, f"{minutes} phút")
            if not radio_group:
                radio_group.append(radio)
            if minutes == 15:
                radio.set_active(True)
            self.timeout_radio[minutes] = radio
            timeout_box.pack_start(radio, False, False, 0)
        content.pack_start(timeout_box, False, False, 0)
        
        button_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        button_box.set_margin_top(16)
        cancel_btn = Gtk.Button(label="Huỷ")
        cancel_btn.connect("clicked", lambda b: dialog.destroy())
        create_btn = Gtk.Button(label="Tạo tab")
        create_btn.connect("clicked", lambda b: self._on_private_tab_create(dialog))
        button_box.pack_end(create_btn, False, False, 0)
        button_box.pack_end(cancel_btn, False, False, 0)
        content.pack_end(button_box, False, False, 0)
        
        dialog.show_all()

    def _on_private_tab_create(self, dialog):
        timeout_minutes = 15
        for minutes, radio in self.timeout_radio.items():
            if radio.get_active():
                timeout_minutes = minutes
                break
        
        dialog.destroy()
        
        ephemeral_data_manager = WebKit2.WebsiteDataManager.new_ephemeral()
        ephemeral_context = WebKit2.WebContext.new_with_website_data_manager(ephemeral_data_manager)
        ephemeral_context.set_preferred_languages(["vi-VN", "vi", "en-US", "en"])
        ephemeral_context.set_cache_model(WebKit2.CacheModel.DOCUMENT_BROWSER)

        webview = WebKit2.WebView.new_with_context(ephemeral_context)
        self._wire_webview(webview, self._on_load_changed_private)

        label_box, close_btn, favicon_img, title_label = self._build_tab_label(
            initial_title="🔒 Tab riêng", icon_name="folder-secret-symbolic"
        )

        tab_idx = self.notebook.append_page(webview, label_box)
        webview.show()

        now = GLib.get_monotonic_time() / 1_000_000.0
        private_metadata = {
            "timeout_minutes": timeout_minutes,
            "last_interaction": now,
            "timer_id": None,
            "data_manager": ephemeral_data_manager
        }
        state = self._new_tab_state(url=None, is_home=True, title="🔒 Tab riêng")

        self.tabs.append((webview, label_box, close_btn, favicon_img, title_label, private_metadata, state))

        self._apply_ad_components(webview)

        self._load_home_page(webview)
        self._start_idle_timer(tab_idx)
        self.notebook.set_current_page(tab_idx)
        
        self.status_label.set_text(f"Tab riêng sẽ tự đóng sau {timeout_minutes} phút không dùng")

    def _start_idle_timer(self, tab_idx):
        if tab_idx < 0 or tab_idx >= len(self.tabs):
            return
        
        webview, _, _, _, _, private_metadata, _ = self.tabs[tab_idx]
        if private_metadata is None:
            return
        
        if private_metadata["timer_id"] is not None:
            GLib.source_remove(private_metadata["timer_id"])
        
        timer_id = GLib.timeout_add_seconds(1, self._check_idle_timeout, webview)
        private_metadata["timer_id"] = timer_id
        
        self._update_private_tab_tooltip(tab_idx)

    def _check_idle_timeout(self, webview_ref):
        tab_idx = next((i for i, t in enumerate(self.tabs) if t[0] is webview_ref), -1)
        if tab_idx < 0:
            return False
        
        webview, _, _, _, _, private_metadata, _ = self.tabs[tab_idx]
        if private_metadata is None:
            return False
        
        now = GLib.get_monotonic_time() / 1_000_000.0
        elapsed = now - private_metadata["last_interaction"]
        timeout_seconds = private_metadata["timeout_minutes"] * 60
        
        if elapsed >= timeout_seconds:
            self._close_private_tab(tab_idx)
            return False
        
        self._update_private_tab_tooltip(tab_idx)
        return True

    def _update_private_tab_tooltip(self, tab_idx):
        if tab_idx < 0 or tab_idx >= len(self.tabs):
            return
        
        webview, label_box, _, _, _, private_metadata, _ = self.tabs[tab_idx]
        if private_metadata is None:
            return
        
        now = GLib.get_monotonic_time() / 1_000_000.0
        elapsed = now - private_metadata["last_interaction"]
        remaining = private_metadata["timeout_minutes"] * 60 - elapsed
        remaining_minutes = int(remaining / 60)
        remaining_secs = int(remaining % 60)
        
        tooltip = f"Tab riêng - Còn {remaining_minutes}:{remaining_secs:02d} trước khi tự đóng"
        label_box.set_tooltip_text(tooltip)

    def _close_private_tab(self, tab_idx):
        if tab_idx < 0 or tab_idx >= len(self.tabs):
            return
        
        webview, label_box, close_btn, favicon_img, title_label, private_metadata, _ = self.tabs[tab_idx]
        if private_metadata is None:
            return
        
        if private_metadata["timer_id"] is not None:
            GLib.source_remove(private_metadata["timer_id"])
        
        self.status_label.set_text(f"Đã đóng tab riêng sau {private_metadata['timeout_minutes']} phút không dùng")
        
        self.notebook.remove_page(tab_idx)
        self.tabs.pop(tab_idx)
        
        for i, (_, _, cb, _, _, _, _) in enumerate(self.tabs):
            cb.disconnect_by_func(self._on_close_tab_clicked)
            cb.connect("clicked", self._on_close_tab_clicked, i)
        
        if len(self.tabs) == 0:
            self.create_tab(focus=True)
        else:
            self.current_tab_idx = min(tab_idx, len(self.tabs) - 1)
            self.notebook.set_current_page(self.current_tab_idx)
            self._activate_current_tab()

    def _reset_idle_timer(self, tab_idx):
        if tab_idx < 0 or tab_idx >= len(self.tabs):
            return
        
        webview, _, _, _, _, private_metadata, _ = self.tabs[tab_idx]
        if private_metadata is None:
            return
        
        private_metadata["last_interaction"] = GLib.get_monotonic_time() / 1_000_000.0
        self._start_idle_timer(tab_idx)

    def close_tab(self, idx):
        if idx < 0 or idx >= len(self.tabs):
            return

        webview, label_box, close_btn, favicon_img, title_label, private_metadata, state = self.tabs[idx]

        if private_metadata is not None:
            self._close_private_tab(idx)
            return

        # Record closed tab (NEW) - normal tabs only, not home page.
        # Suspended tabs keep url/title in state (no WebView alive).
        if webview is not None:
            uri = webview.get_uri()
            title = webview.get_title() or uri
        else:
            uri = state.get("url")
            title = state.get("title") or uri
        if uri and not uri.startswith("about:") and uri != "about:blank":
            self._push_closed_tab(uri, title)

        self._save_session()

        self._closing_tab = True
        try:
            self.notebook.remove_page(idx)
            self.tabs.pop(idx)
        finally:
            self._closing_tab = False

        for i, (_, _, cb, _, _, _, _) in enumerate(self.tabs):
            cb.disconnect_by_func(self._on_close_tab_clicked)
            cb.connect("clicked", self._on_close_tab_clicked, i)

        if len(self.tabs) == 0:
            self.create_tab(focus=True)
        else:
            self.current_tab_idx = min(idx, len(self.tabs) - 1)
            self.notebook.set_current_page(self.current_tab_idx)
            self._activate_current_tab()

    # -------------------------------------------------------------------------
    # BACKGROUND TAB SUSPENSION
    # -------------------------------------------------------------------------

    def _start_suspend_timer(self):
        if self._suspend_timer_id is not None or self._destroyed:
            return
        if self.suspend_enabled:
            interval = max(1, int(min(15, self.suspend_after_seconds)))
        else:
            # Auto-suspension switched off: keep the timer alive but idle so a
            # later choice change can restart it, without waking up every second.
            interval = 15
        self._suspend_timer_id = GLib.timeout_add_seconds(
            interval, self._check_suspend_tabs
        )

    def _restart_suspend_timer(self):
        if self._suspend_timer_id is not None:
            GLib.source_remove(self._suspend_timer_id)
            self._suspend_timer_id = None
        self._start_suspend_timer()

    def _on_suspend_radio_toggled(self, item, minutes):
        if self._updating_suspend_radio:
            return
        if not item.get_active():
            return
        self._set_suspend_minutes(minutes)

    def _set_suspend_minutes(self, minutes):
        """Apply a new auto-suspension delay, persist it, restart the timer."""
        if minutes == self.suspend_minutes:
            return
        self.suspend_minutes = minutes
        self.suspend_after_seconds = minutes * 60.0
        self.suspend_enabled = minutes > 0
        self.settings["suspend_minutes"] = minutes
        save_settings(self.settings)
        self._restart_suspend_timer()
        if minutes == 0:
            self.status_label.set_text("Đã tắt ngủ đông tab nền")
        else:
            self.status_label.set_text(f"Ngủ đông tab nền sau {minutes} phút")

    def _on_suspend_all_now(self, item):
        self._suspend_all_background_tabs()

    def _suspend_all_background_tabs(self):
        """Manually suspend every eligible background tab right now."""
        now = GLib.get_monotonic_time() / 1_000_000.0
        count = 0
        for idx in list(range(len(self.tabs))):
            if self._maybe_suspend_tab(idx, now, force=True):
                count += 1
        if count:
            self.status_label.set_text(f"Đã cho {count} tab nền ngủ ngay")
        else:
            self.status_label.set_text("Không có tab nền nào đủ điều kiện để ngủ")

    def _check_suspend_tabs(self):
        if self._destroyed:
            self._suspend_timer_id = None
            return False
        now = GLib.get_monotonic_time() / 1_000_000.0
        for idx in list(range(len(self.tabs))):
            self._maybe_suspend_tab(idx, now)
        return True

    def _maybe_suspend_tab(self, idx, now=None, force=False):
        if idx < 0 or idx >= len(self.tabs):
            return False
        if self._resuming_tab_idx == idx:
            return False
        webview, label_box, close_btn, favicon_img, title_label, private_metadata, state = self.tabs[idx]
        is_current = (idx == self.current_tab_idx) or (self.notebook.get_current_page() == idx)
        playing_audio = False
        if webview is not None:
            try:
                playing_audio = webview.is_playing_audio()
            except Exception:
                playing_audio = False
        if now is None:
            now = GLib.get_monotonic_time() / 1_000_000.0
        if force:
            eligible = is_manual_suspend_eligible(
                suspended=state.get("suspended", False),
                is_current=is_current,
                is_private=private_metadata is not None,
                is_home=state.get("is_home", False),
                playing_audio=playing_audio,
            )
        else:
            if not self.suspend_enabled:
                return False
            eligible = should_suspend_tab(
                suspended=state.get("suspended", False),
                is_current=is_current,
                is_private=private_metadata is not None,
                is_home=state.get("is_home", False),
                playing_audio=playing_audio,
                last_viewed=state.get("last_viewed"),
                now=now,
                suspend_after=self.suspend_after_seconds,
            )
        if not eligible:
            return False
        return self._suspend_tab(idx)

    def _suspend_tab(self, idx):
        webview, label_box, close_btn, favicon_img, title_label, private_metadata, state = self.tabs[idx]
        if webview is None or private_metadata is not None:
            return False
        # Never suspend the active tab, a home tab, or a tab playing audio.
        if idx == self.current_tab_idx or self.notebook.get_current_page() == idx:
            return False
        if state.get("is_home"):
            return False
        try:
            if webview.is_playing_audio():
                return False
        except Exception:
            pass

        uri = webview.get_uri()
        if not uri or uri.startswith("about:"):
            return False
        title = webview.get_title() or state.get("title") or uri
        favicon = None
        try:
            favicon = webview.get_favicon()
        except Exception:
            favicon = None

        state["url"] = uri
        state["title"] = title
        state["last_viewed"] = GLib.get_monotonic_time() / 1_000_000.0
        if favicon is not None:
            state["favicon"] = favicon
            favicon_img.set_from_pixbuf(favicon)

        placeholder = self._build_suspended_placeholder(title, uri)
        self._resuming_tab_idx = idx
        try:
            try:
                webview.stop_loading()
            except Exception:
                pass
            # Remove and re-insert at the same index (non-current page):
            # tab label widget and tab order stay intact.
            self.notebook.remove_page(idx)
            self.notebook.insert_page(placeholder, label_box, idx)
            placeholder.show_all()
            self._set_tab_label_visual(label_box, title_label, title, suspended=True)
            self._collapse_webview(webview)
            self.tabs[idx] = (None, label_box, close_btn, favicon_img, title_label, None, state)
            state["suspended"] = True
            state["placeholder"] = placeholder
            state["last_viewed"] = GLib.get_monotonic_time() / 1_000_000.0
        finally:
            self._resuming_tab_idx = None
            current = self.notebook.get_current_page()
            if 0 <= current < len(self.tabs):
                self.current_tab_idx = current
        self.status_label.set_text(f"Đã treo tab để tiết kiệm RAM: {title}")
        return True

    def _collapse_webview(self, webview):
        """Destroy the WebView and drop references so WebKit can free memory."""
        try:
            webview.destroy()
        except Exception:
            pass

    def _resume_tab(self, idx):
        if idx < 0 or idx >= len(self.tabs):
            return False
        webview, label_box, close_btn, favicon_img, title_label, private_metadata, state = self.tabs[idx]
        if not state.get("suspended"):
            return False
        if self._resuming_tab_idx == idx:
            return False

        url = state.get("url") or ""
        title = state.get("title") or url or "Tab mới"
        self._resuming_tab_idx = idx
        try:
            new_webview = WebKit2.WebView.new_with_context(self.web_context)
            self._wire_webview(new_webview, self._on_load_changed)
            self._apply_ad_components(new_webview)

            was_current = (idx == self.current_tab_idx)
            self.notebook.remove_page(idx)
            self.notebook.insert_page(new_webview, label_box, idx)
            self.tabs[idx] = (new_webview, label_box, close_btn, favicon_img, title_label, None, state)
            state["suspended"] = False
            state["placeholder"] = None
            state["last_viewed"] = GLib.get_monotonic_time() / 1_000_000.0
            new_webview.show()
            self._set_tab_label_visual(label_box, title_label, title, suspended=False)

            if was_current:
                self.notebook.set_current_page(idx)
                self.current_tab_idx = idx
            self._update_current_tab_after_resume(idx)

            if url and not url.startswith("about:"):
                new_webview.load_uri(url)
            else:
                self._load_home_page(new_webview)
        finally:
            self._resuming_tab_idx = None
        return True

    def _update_current_tab_after_resume(self, idx):
        if idx == self.current_tab_idx:
            self._update_current_tab()
            self._reset_idle_timer(idx)

    def _schedule_resume_current(self, idx):
        if self._resuming_tab_idx is not None:
            return

        def _do_resume():
            if self._destroyed or idx < 0 or idx >= len(self.tabs):
                return False
            if self.notebook.get_current_page() != idx:
                return False
            state = self.tabs[idx][6]
            if state.get("suspended"):
                self._resume_tab(idx)
            return False

        GLib.idle_add(_do_resume)

    def _activate_current_tab(self):
        """Bring current page's tab to a usable state (resume if suspended)."""
        idx = self.current_tab_idx
        if idx < 0 or idx >= len(self.tabs):
            return
        self._update_current_tab()
        state = self.tabs[idx][6]
        if state.get("suspended"):
            self._schedule_resume_current(idx)

    # -------------------------------------------------------------------------
    # CLOSED TAB STACK (NEW)
    # -------------------------------------------------------------------------

    def _push_closed_tab(self, url: str, title: str) -> None:
        """Push a closed tab onto the stack. Cap at CLOSED_TABS_MAX."""
        self._closed_tabs.append({"url": url, "title": title})
        if len(self._closed_tabs) > CLOSED_TABS_MAX:
            self._closed_tabs.pop(0)  # Remove oldest

    def _pop_closed_tab(self) -> dict | None:
        """Pop the most recently closed tab."""
        if not self._closed_tabs:
            return None
        return self._closed_tabs.pop()

    def _reopen_closed_tab(self) -> None:
        """Reopen the most recently closed tab."""
        closed = self._pop_closed_tab()
        if closed is None:
            self.status_label.set_text("Không có tab nào để khôi phục")
            return
        
        self.create_tab(url=closed["url"], focus=True)
        self.status_label.set_text(f"Đã khôi phục: {closed['title']}")

    def _on_reopen_closed_tab(self, btn) -> None:
        """Toolbar button handler."""
        self._reopen_closed_tab()

    def _accel_reopen_closed_tab(self, *args) -> bool:
        """Keyboard shortcut handler."""
        self._reopen_closed_tab()
        return True

    def _update_current_tab(self):
        if self.current_tab_idx < 0 or self.current_tab_idx >= len(self.tabs):
            return

        webview, _, _, _, _, _, state = self.tabs[self.current_tab_idx]

        if webview is not None:
            uri = webview.get_uri() or state.get("url")
            can_back = webview.can_go_back()
            can_forward = webview.can_go_forward()
        else:
            uri = state.get("url")
            can_back = False
            can_forward = False

        # Suspended tab selected: show stored URL before reload starts.
        if uri and not uri.startswith("about:"):
            self.address_entry.set_text(uri)

        self.back_btn.set_sensitive(can_back)
        self.forward_btn.set_sensitive(can_forward)

        self._update_bookmark_star_state(uri)

    def _navigate_current_tab(self, url):
        idx = self.notebook.get_current_page()
        if 0 <= idx < len(self.tabs):
            self.current_tab_idx = idx
            state = self.tabs[idx][6]
            if self.tabs[idx][0] is None:
                state["url"] = url
                self._resume_tab(idx)
            else:
                self.tabs[idx][0].load_uri(url)
        else:
            self.create_tab(url=url, focus=True)

    def _on_address_activate(self, entry):
        text = entry.get_text().strip()
        if text:
            url = normalize_url(text)
            if url:
                self._navigate_current_tab(url)
                self._reset_idle_timer(self.current_tab_idx)

    def _on_address_focus(self, entry, event):
        entry.select_region(0, -1)

    def _on_address_changed(self, entry):
        text = entry.get_text()
        self._update_completion_suggestions(text)

    def _update_completion_suggestions(self, query: str):
        if not self.completion_store:
            return
        
        self.completion_store.clear()
        
        if not query:
            return
        
        results = []
        query_lower = query.lower()
        
        bookmarks = load_bookmarks()
        for bm in bookmarks:
            title = bm.get("title", "")
            url = bm.get("url", "")
            if query_lower in title.lower() or query_lower in url.lower():
                results.append((title, url, True))
        
        history = load_history()
        for entry in history:
            title = entry.get("title", "")
            url = entry.get("url", "")
            if query_lower in title.lower() or query_lower in url.lower():
                if not any(url == r[1] for r in results):
                    results.append((title, url, False))
        
        results = results[:8]
        
        for title, url, is_bookmark in results:
            self.completion_store.append([title, url, is_bookmark])

    def _on_new_tab(self, btn):
        self.create_tab(focus=True)

    def _on_back(self, btn):
        if self.current_tab_idx >= 0 and self.current_tab_idx < len(self.tabs):
            self.tabs[self.current_tab_idx][0].go_back()

    def _on_forward(self, btn):
        if self.current_tab_idx >= 0 and self.current_tab_idx < len(self.tabs):
            self.tabs[self.current_tab_idx][0].go_forward()

    def _on_reload(self, btn):
        if self.current_tab_idx >= 0 and self.current_tab_idx < len(self.tabs):
            self.tabs[self.current_tab_idx][0].reload()

    def _on_stop(self, btn):
        if self.current_tab_idx >= 0 and self.current_tab_idx < len(self.tabs):
            self.tabs[self.current_tab_idx][0].stop_loading()

    def _on_find(self, btn):
        self._show_find_bar()

    def _on_tab_switch(self, notebook, page, page_num):
        if self._closing_tab or self._resuming_tab_idx is not None:
            return
        now = GLib.get_monotonic_time() / 1_000_000.0
        # Mark previous tab as no longer viewed at this moment.
        if 0 <= self.current_tab_idx < len(self.tabs):
            self.tabs[self.current_tab_idx][6]["last_viewed"] = now
        self.current_tab_idx = page_num
        if 0 <= page_num < len(self.tabs):
            self.tabs[page_num][6]["last_viewed"] = now
        self._update_current_tab()
        self._reset_idle_timer(page_num)
        if 0 <= page_num < len(self.tabs) and self.tabs[page_num][6].get("suspended"):
            self._schedule_resume_current(page_num)

    def _on_page_added(self, notebook, child, page_num):
        pass

    def _on_close_tab_clicked(self, btn, idx):
        self.close_tab(idx)

    # -------------------------------------------------------------------------
    # BOOKMARK HANDLERS
    # -------------------------------------------------------------------------

    def _on_bookmark_star_toggled(self, btn):
        if self._updating_star_state:
            return
        
        if self.current_tab_idx < 0 or self.current_tab_idx >= len(self.tabs):
            return
        
        webview, _, _, _, _, _, _ = self.tabs[self.current_tab_idx]
        uri = webview.get_uri()
        title = webview.get_title() or uri
        
        if not uri or uri.startswith("about:"):
            btn.set_active(False)
            return
        
        if btn.get_active():
            add_bookmark(title, uri)
            self.status_label.set_text("Đã thêm dấu trang")
        else:
            remove_bookmark(uri)
            self.status_label.set_text("Đã bỏ dấu trang")
        
        self._refresh_bookmarks_bar()

    def _update_bookmark_star_state(self, url):
        self._updating_star_state = True
        try:
            if not url or url.startswith("about:"):
                self.bookmark_star_btn.set_active(False)
            else:
                self.bookmark_star_btn.set_active(is_bookmarked(url))
        finally:
            self._updating_star_state = False

    def _refresh_bookmarks_bar(self):
        for child in self.bookmarks_bar.get_children():
            if child != self.bookmarks_overflow_btn:
                self.bookmarks_bar.remove(child)
        
        bookmarks = load_bookmarks()
        
        if not bookmarks:
            self.bookmarks_bar.hide()
            return
        
        self.bookmarks_bar.show()
        
        visible_count = min(len(bookmarks), BOOKMARKS_BAR_MAX_VISIBLE - 1)
        
        for i, bm in enumerate(bookmarks[:visible_count]):
            title = bm.get("title", "Bookmark")
            url = bm.get("url", "#")
            
            btn = Gtk.Button()
            btn.set_tooltip_text(title)
            
            label = Gtk.Label(label=title[:20] + "..." if len(title) > 20 else title)
            label.set_ellipsize(Pango.EllipsizeMode.END)
            label.set_xalign(0)
            btn.add(label)
            
            btn.connect("clicked", lambda b, u=url: self._navigate_current_tab(u))
            btn.connect("button-press-event", self._on_bookmark_btn_press, url)
            btn.connect("button-press-event", self._on_bookmark_btn_right_click, url, title)
            
            self.bookmarks_bar.pack_start(btn, False, False, 0)
        
        self.bookmarks_bar.show_all()
        if len(bookmarks) > visible_count:
            self.bookmarks_overflow_btn.show()
        else:
            self.bookmarks_overflow_btn.hide()

    def _on_bookmark_btn_press(self, btn, event, url):
        if event.button == 2 or (event.button == 1 and event.state & Gdk.ModifierType.CONTROL_MASK):
            self.create_tab(url=url, focus=True)
            return True
        return False

    def _on_bookmark_btn_right_click(self, btn, event, url, title):
        if event.button != 3:
            return False
        
        menu = Gtk.Menu()
        
        new_tab_item = Gtk.MenuItem(label="Mở trong tab mới")
        new_tab_item.connect("activate", lambda i: self.create_tab(url=url, focus=True))
        menu.append(new_tab_item)
        
        remove_item = Gtk.MenuItem(label="Xoá dấu trang")
        remove_item.connect("activate", lambda i: (remove_bookmark(url), self._refresh_bookmarks_bar()))
        menu.append(remove_item)
        
        menu.show_all()
        menu.popup_at_widget(btn, Gdk.Gravity.NORTH_WEST, Gdk.Gravity.SOUTH_WEST, None)
        return True

    def _on_bookmarks_overflow(self, btn):
        bookmarks = load_bookmarks()
        visible_count = min(len(bookmarks), BOOKMARKS_BAR_MAX_VISIBLE - 1)
        hidden_bookmarks = bookmarks[visible_count:]
        
        if not hidden_bookmarks:
            return
        
        menu = Gtk.Menu()
        for bm in hidden_bookmarks:
            title = bm.get("title", "Bookmark")
            url = bm.get("url", "#")
            
            item = Gtk.MenuItem(label=title[:40] + "..." if len(title) > 40 else title)
            item.set_tooltip_text(url)
            item.connect("activate", lambda i, u=url: self._navigate_current_tab(u))
            menu.append(item)
        
        menu.show_all()
        menu.popup_at_widget(btn, Gdk.Gravity.NORTH_WEST, Gdk.Gravity.SOUTH_WEST, None)

    def _accel_bookmark(self, *args):
        if self.current_tab_idx < 0 or self.current_tab_idx >= len(self.tabs):
            return False
        
        webview, _, _, _, _, _, _ = self.tabs[self.current_tab_idx]
        uri = webview.get_uri()
        title = webview.get_title() or uri
        
        if not uri or uri.startswith("about:"):
            return False
        
        if is_bookmarked(uri):
            remove_bookmark(uri)
            self.bookmark_star_btn.set_active(False)
            self.status_label.set_text("Đã bỏ dấu trang")
        else:
            add_bookmark(title, uri)
            self.bookmark_star_btn.set_active(True)
            self.status_label.set_text("Đã thêm dấu trang")
        
        self._refresh_bookmarks_bar()
        return True

    # -------------------------------------------------------------------------
    # HISTORY HANDLERS
    # -------------------------------------------------------------------------

    def _accel_history(self, *args):
        self._show_history_dialog()
        return True

    def _show_history_dialog(self):
        dialog = Gtk.Dialog(
            title="Lịch sử duyệt web",
            transient_for=self,
            flags=Gtk.DialogFlags.MODAL
        )
        dialog.set_default_size(600, 400)
        
        search_entry = Gtk.Entry()
        search_entry.set_placeholder_text("Tìm kiếm lịch sử...")
        search_entry.set_margin_start(8)
        search_entry.set_margin_end(8)
        search_entry.set_margin_top(8)
        search_entry.set_margin_bottom(4)
        
        list_store = Gtk.ListStore(str, str, str)
        
        tree_view = Gtk.TreeView(model=list_store)
        tree_view.set_headers_visible(True)
        
        title_renderer = Gtk.CellRendererText()
        title_column = Gtk.TreeViewColumn("Tiêu đề", title_renderer, text=0)
        title_column.set_expand(True)
        title_column.set_resizable(True)
        tree_view.append_column(title_column)
        
        url_renderer = Gtk.CellRendererText()
        url_column = Gtk.TreeViewColumn("Địa chỉ", url_renderer, text=1)
        url_column.set_expand(True)
        url_column.set_resizable(True)
        tree_view.append_column(url_column)
        
        time_renderer = Gtk.CellRendererText()
        time_column = Gtk.TreeViewColumn("Thời gian", time_renderer, text=2)
        time_column.set_resizable(True)
        tree_view.append_column(time_column)
        
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scroll.add(tree_view)
        
        button_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        button_box.set_margin_start(8)
        button_box.set_margin_end(8)
        button_box.set_margin_top(4)
        button_box.set_margin_bottom(8)
        
        new_tab_btn = Gtk.Button(label="Mở tab mới")
        new_tab_btn.connect("clicked", lambda b: self._history_open_new_tab(tree_view))
        button_box.pack_start(new_tab_btn, False, False, 0)
        
        delete_btn = Gtk.Button(label="Xoá mục đã chọn")
        delete_btn.connect("clicked", lambda b: self._history_delete_selected(tree_view, list_store))
        button_box.pack_start(delete_btn, False, False, 0)
        
        clear_btn = Gtk.Button(label="Xoá toàn bộ lịch sử")
        clear_btn.connect("clicked", lambda b: self._history_clear_all(dialog))
        button_box.pack_end(clear_btn, False, False, 0)
        
        close_btn = Gtk.Button(label="Đóng")
        close_btn.connect("clicked", lambda b: dialog.destroy())
        button_box.pack_end(close_btn, False, False, 0)
        
        content = dialog.get_content_area()
        content.pack_start(search_entry, False, False, 0)
        content.pack_start(scroll, True, True, 0)
        content.pack_start(button_box, False, False, 0)
        
        tree_view.connect("row-activated", lambda v, path, col: self._history_open_current(tree_view, list_store))
        tree_view.connect("key-press-event", self._on_history_key_press, tree_view, list_store)
        search_entry.connect("changed", self._on_history_search_changed, list_store)
        
        self._populate_history_list(list_store)
        
        dialog.show_all()
        search_entry.grab_focus()

    def _populate_history_list(self, list_store):
        list_store.clear()
        history = load_history()
        for entry in history:
            title = entry.get("title", "")
            url = entry.get("url", "")
            visited_at = entry.get("visited_at", "")
            try:
                dt = datetime.fromisoformat(visited_at)
                time_str = dt.strftime("%Y-%m-%d %H:%M")
            except:
                time_str = visited_at
            list_store.append([title, url, time_str])

    def _on_history_key_press(self, widget, event, tree_view, list_store):
        if event.keyval == Gdk.KEY_Return or event.keyval == Gdk.KEY_KP_Enter:
            self._history_open_current(tree_view, list_store)
            return True
        if event.keyval == Gdk.KEY_Escape:
            widget.get_toplevel().destroy()
            return True
        return False

    def _on_history_search_changed(self, entry, list_store):
        query = entry.get_text()
        self._populate_history_list(list_store)
        if query:
            query_lower = query.lower()
            iter = list_store.get_iter_first()
            while iter:
                title = list_store.get_value(iter, 0).lower()
                url = list_store.get_value(iter, 1).lower()
                if query_lower not in title and query_lower not in url:
                    list_store.remove(iter)
                    iter = list_store.get_iter_first()
                else:
                    iter = list_store.iter_next(iter)

    def _history_open_current(self, tree_view, list_store):
        selection = tree_view.get_selection()
        model, iter = selection.get_selected()
        if iter:
            url = model.get_value(iter, 1)
            self._navigate_current_tab(url)
            tree_view.get_toplevel().destroy()

    def _history_open_new_tab(self, tree_view):
        selection = tree_view.get_selection()
        model, iter = selection.get_selected()
        if iter:
            url = model.get_value(iter, 1)
            self.create_tab(url=url, focus=True)

    def _history_delete_selected(self, tree_view, list_store):
        selection = tree_view.get_selection()
        model, iter = selection.get_selected()
        if iter:
            url = model.get_value(iter, 1)
            history = load_history()
            history = [h for h in history if h.get("url") != url]
            save_history(history)
            list_store.remove(iter)

    def _history_clear_all(self, dialog):
        confirm = Gtk.MessageDialog(
            transient_for=dialog,
            flags=Gtk.DialogFlags.MODAL,
            message_type=Gtk.MessageType.QUESTION,
            buttons=Gtk.ButtonsType.YES_NO,
            text="Xoá toàn bộ lịch sử?"
        )
        confirm.format_secondary_text("Hành động này không thể hoàn tác.")
        response = confirm.run()
        confirm.destroy()
        
        if response == Gtk.ResponseType.YES:
            clear_history()
            dialog.destroy()

    # -------------------------------------------------------------------------
    # WEBVIEW EVENT HANDLERS
    # -------------------------------------------------------------------------

    def _on_title_changed(self, webview, param):
        title = webview.get_title()
        for i, (wv, _, _, _, title_label, _, state) in enumerate(self.tabs):
            if wv == webview:
                title_label.set_text(title or "Tab mới")
                if title:
                    state["title"] = title
                break

    def _on_favicon_changed(self, webview, favicon):
        for i, (wv, label_box, _, favicon_img, _, _, state) in enumerate(self.tabs):
            if wv == webview:
                if favicon:
                    favicon_img.set_from_pixbuf(favicon)
                    state["favicon"] = favicon
                else:
                    favicon_img.set_from_icon_name("text-html", Gtk.IconSize.MENU)
                break

    def _on_load_changed(self, webview, event):
        if event == WebKit2.LoadEvent.FINISHED:
            self.progress_bar.set_fraction(1.0)
            self.progress_bar.hide()
            self._update_current_tab()
            self._save_session()
            
            uri = webview.get_uri()
            title = webview.get_title() or uri
            add_history_entry(title, uri)
        elif event == WebKit2.LoadEvent.STARTED:
            self.progress_bar.show()
            self.progress_bar.set_fraction(0.0)

    def _on_load_changed_private(self, webview, event):
        if event == WebKit2.LoadEvent.FINISHED:
            self.progress_bar.set_fraction(1.0)
            self.progress_bar.hide()
            self._update_current_tab()
            tab_idx = self.notebook.page_num(webview)
            self._reset_idle_timer(tab_idx)
        elif event == WebKit2.LoadEvent.STARTED:
            self.progress_bar.show()
            self.progress_bar.set_fraction(0.0)

    def _on_uri_changed(self, webview, param):
        uri = webview.get_uri()
        # YouTube may autoplay (owner listens to music there); other sites
        # still need a user gesture so background tabs stay quiet.
        host = urlparse(uri).hostname or "" if uri else ""
        webview.get_settings().set_media_playback_requires_user_gesture(
            not (host == "youtube.com" or host.endswith(".youtube.com"))
        )
        tab_idx = next((i for i, t in enumerate(self.tabs) if t[0] is webview), -1)
        if tab_idx >= 0 and uri:
            state = self.tabs[tab_idx][6]
            if not uri.startswith("about:"):
                state["url"] = uri
                state["is_home"] = False
        if self.current_tab_idx >= 0:
            wv, _, _, _, _, _, _ = self.tabs[self.current_tab_idx]
            if wv == webview:
                if uri and not uri.startswith("about:"):
                    self.address_entry.set_text(uri)
                self._update_bookmark_star_state(uri)
                self._save_session()

    def _on_load_progress(self, webview, param):
        progress = webview.get_estimated_load_progress()
        self.progress_bar.set_fraction(progress)
        if progress < 1.0:
            self.progress_bar.show()

    def _on_can_go_back(self, webview, param):
        if self.current_tab_idx >= 0:
            wv, _, _, _, _, _, _ = self.tabs[self.current_tab_idx]
            if wv == webview:
                self.back_btn.set_sensitive(webview.can_go_back())

    def _on_can_go_forward(self, webview, param):
        if self.current_tab_idx >= 0:
            wv, _, _, _, _, _, _ = self.tabs[self.current_tab_idx]
            if wv == webview:
                self.forward_btn.set_sensitive(webview.can_go_forward())

    def _on_load_failed(self, webview, event, uri, error):
        self.status_label.set_text(f"Lỗi: {error.message}")
        error_html = f"""
        <html><body style="font-family:sans-serif;padding:40px;text-align:center;">
        <h2>Không thể tải trang</h2>
        <p>{error.message}</p>
        <p>URL: {uri}</p>
        <button onclick="location.reload()">Thử lại</button>
        </body></html>
        """
        webview.load_html(error_html, uri)

    def _on_tls_error(self, webview, uri, certificate, errors):
        error_str = ", ".join(str(e) for e in errors)
        dialog = Gtk.MessageDialog(
            transient_for=self,
            flags=Gtk.DialogFlags.MODAL,
            message_type=Gtk.MessageType.WARNING,
            buttons=Gtk.ButtonsType.NONE,
            text="Cảnh báo bảo mật"
        )
        dialog.format_secondary_text(
            f"Chứng chỉ TLS không hợp lệ cho:\n{uri}\n\n"
            f"Lỗi: {error_str}\n\n"
            f"Bạn có muốn tiếp tục không?"
        )
        dialog.add_button("Dừng", Gtk.ResponseType.NO)
        dialog.add_button("Tiếp tục", Gtk.ResponseType.YES)

        response = dialog.run()
        dialog.destroy()

        if response == Gtk.ResponseType.YES:
            webview.load_uri(uri)
        else:
            self.status_label.set_text("Đã dừng do lỗi chứng chỉ")

    def _on_authenticate(self, webview, auth):
        return False

    def _on_insecure_content(self, webview, event):
        if event == WebKit2.InsecureContentEvent.MIXED_CONTENT:
            self.status_label.set_text("Trang này có nội dung không an toàn")
        elif event == WebKit2.InsecureContentEvent.MIXED_CONTENT_FORMS:
            self.status_label.set_text("Biểu mẫu không an toàn được phát hiện")

    def _on_web_process_terminated(self, webview, reason):
        _debug_log(f"web-process-terminated reason={reason} uri={webview.get_uri()}")

    def _on_decide_policy(self, webview, decision, decision_type):
        if decision_type == WebKit2.PolicyDecisionType.NAVIGATION_ACTION:
            # Set autoplay policy before the page loads (uri-changed is too late).
            uri = decision.get_request().get_uri()
            _debug_log(f"nav type={decision.get_navigation_type()} uri={uri}")
            host = urlparse(uri).hostname or "" if uri else ""
            webview.get_settings().set_media_playback_requires_user_gesture(
                not (host == "youtube.com" or host.endswith(".youtube.com"))
            )
            tab_idx = self.notebook.page_num(webview)
            self._reset_idle_timer(tab_idx)
        elif decision_type == WebKit2.PolicyDecisionType.NEW_WINDOW_ACTION:
            nav_decision = decision
            uri = nav_decision.get_request().get_uri()
            if uri:
                self.create_tab(url=uri, focus=True)
            decision.ignore()
            return True
        return False

    def _on_webview_create(self, webview, nav_action):
        uri = nav_action.get_request().get_uri()
        new_idx = self.create_tab(url=uri, focus=True)
        return self.tabs[new_idx][0]

    def _on_permission_request(self, webview, permission):
        permission.deny()
        perm_type = type(permission).__name__
        self.status_label.set_text(f"Đã từ chối yêu cầu: {perm_type}")
        return True

    # -------------------------------------------------------------------------
    # DOWNLOADS (NEW)
    # -------------------------------------------------------------------------

    def _setup_downloads(self):
        DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
        self.web_context.connect("download-started", self._on_download_started)

    def _on_download_started(self, context, download):
        download.connect("response", self._on_download_response)
        download.connect("failed", self._on_download_failed)
        download.connect("finished", self._on_download_finished)

        suggested = download.get_suggested_filename() or "download"
        dest_path = self._get_unique_download_path(suggested)
        download.set_destination(dest_path.as_uri())

        self.status_label.set_text(f"Đang tải xuống: {suggested}")
        
        # Store source URL for record
        self._current_download_source = download.get_request().get_uri() if download.get_request() else None

    def _get_unique_download_path(self, filename: str) -> Path:
        dest = DOWNLOAD_DIR / filename
        if not dest.exists():
            return dest

        name = dest.stem
        suffix = dest.suffix
        counter = 1
        while True:
            new_dest = DOWNLOAD_DIR / f"{name}_{counter}{suffix}"
            if not new_dest.exists():
                return new_dest
            counter += 1

    def _on_download_response(self, download, response):
        pass

    def _on_download_failed(self, download, error):
        self.status_label.set_text(f"Tải xuống thất bại: {error.message}")
        dialog = Gtk.MessageDialog(
            transient_for=self,
            flags=Gtk.DialogFlags.MODAL,
            message_type=Gtk.MessageType.ERROR,
            buttons=Gtk.ButtonsType.OK,
            text="Tải xuống thất bại"
        )
        dialog.format_secondary_text(error.message)
        dialog.run()
        dialog.destroy()
        
        # Record failure (NEW)
        dest = download.get_destination()
        filename = Path(dest).name
        source_url = getattr(self, '_current_download_source', None)
        add_download_record(filename, str(dest), source_url, None, "failed")

    def _on_download_finished(self, download):
        dest = download.get_destination()
        filename = Path(dest).name
        self.status_label.set_text(f"Đã tải xuống: {filename}")
        
        # Record success (NEW)
        source_url = getattr(self, '_current_download_source', None)
        size_bytes = None
        try:
            size_bytes = Path(dest).stat().st_size
        except:
            pass
        add_download_record(filename, str(dest), source_url, size_bytes, "done")

    def _show_downloads_dialog(self):
        """Show downloads list dialog (Ctrl+J)."""
        dialog = Gtk.Dialog(
            title="Danh sách tải xuống",
            transient_for=self,
            flags=Gtk.DialogFlags.MODAL
        )
        dialog.set_default_size(700, 400)
        
        list_store = Gtk.ListStore(str, str, str, str)  # filename, size, time, status
        
        tree_view = Gtk.TreeView(model=list_store)
        tree_view.set_headers_visible(True)
        
        filename_renderer = Gtk.CellRendererText()
        filename_column = Gtk.TreeViewColumn("File", filename_renderer, text=0)
        filename_column.set_expand(True)
        filename_column.set_resizable(True)
        tree_view.append_column(filename_column)
        
        size_renderer = Gtk.CellRendererText()
        size_column = Gtk.TreeViewColumn("Kích thước", size_renderer, text=1)
        size_column.set_resizable(True)
        tree_view.append_column(size_column)
        
        time_renderer = Gtk.CellRendererText()
        time_column = Gtk.TreeViewColumn("Thời gian", time_renderer, text=2)
        time_column.set_resizable(True)
        tree_view.append_column(time_column)
        
        status_renderer = Gtk.CellRendererText()
        status_column = Gtk.TreeViewColumn("Trạng thái", status_renderer, text=3)
        status_column.set_resizable(True)
        tree_view.append_column(status_column)
        
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scroll.add(tree_view)
        
        button_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        button_box.set_margin_start(8)
        button_box.set_margin_end(8)
        button_box.set_margin_top(4)
        button_box.set_margin_bottom(8)
        
        open_btn = Gtk.Button(label="Mở file")
        open_btn.connect("clicked", lambda b: self._downloads_open_file(tree_view, list_store))
        button_box.pack_start(open_btn, False, False, 0)
        
        folder_btn = Gtk.Button(label="Mở thư mục")
        folder_btn.connect("clicked", lambda b: self._downloads_open_folder(tree_view, list_store))
        button_box.pack_start(folder_btn, False, False, 0)
        
        remove_btn = Gtk.Button(label="Xoá mục đã chọn")
        remove_btn.connect("clicked", lambda b: self._downloads_remove_selected(tree_view, list_store))
        button_box.pack_start(remove_btn, False, False, 0)
        
        clear_btn = Gtk.Button(label="Xoá tất cả")
        clear_btn.connect("clicked", lambda b: self._downloads_clear_all(dialog))
        button_box.pack_end(clear_btn, False, False, 0)
        
        close_btn = Gtk.Button(label="Đóng")
        close_btn.connect("clicked", lambda b: dialog.destroy())
        button_box.pack_end(close_btn, False, False, 0)
        
        content = dialog.get_content_area()
        content.pack_start(scroll, True, True, 0)
        content.pack_start(button_box, False, False, 0)
        
        tree_view.connect("row-activated", lambda v, path, col: self._downloads_open_file(tree_view, list_store))
        
        self._populate_downloads_list(list_store)
        
        dialog.show_all()

    def _populate_downloads_list(self, list_store):
        list_store.clear()
        downloads = load_downloads()
        for entry in downloads:
            filename = entry.get("filename", "")
            size_bytes = entry.get("size_bytes")
            finished_at = entry.get("finished_at", "")
            status = entry.get("status", "")
            
            size_str = human_readable_size(size_bytes)
            
            try:
                dt = datetime.fromisoformat(finished_at)
                time_str = dt.strftime("%Y-%m-%d %H:%M")
            except:
                time_str = finished_at
            
            status_label = "Hoàn tất" if status == "done" else "Thất bại"
            
            list_store.append([filename, size_str, time_str, status_label])

    def _downloads_open_file(self, tree_view, list_store):
        selection = tree_view.get_selection()
        model, iter = selection.get_selected()
        if iter:
            downloads = load_downloads()
            idx = list_store.get_path(iter)[0]
            if 0 <= idx < len(downloads):
                path = downloads[idx].get("path")
                if path and os.path.exists(path):
                    subprocess.Popen(["xdg-open", path])

    def _downloads_open_folder(self, tree_view, list_store):
        selection = tree_view.get_selection()
        model, iter = selection.get_selected()
        if iter:
            downloads = load_downloads()
            idx = list_store.get_path(iter)[0]
            if 0 <= idx < len(downloads):
                path = downloads[idx].get("path")
                if path:
                    folder = str(Path(path).parent)
                    subprocess.Popen(["xdg-open", folder])

    def _downloads_remove_selected(self, tree_view, list_store):
        selection = tree_view.get_selection()
        model, iter = selection.get_selected()
        if iter:
            downloads = load_downloads()
            idx = list_store.get_path(iter)[0]
            if 0 <= idx < len(downloads):
                path = downloads[idx].get("path")
                remove_download_record(path)
                list_store.remove(iter)

    def _downloads_clear_all(self, dialog):
        confirm = Gtk.MessageDialog(
            transient_for=dialog,
            flags=Gtk.DialogFlags.MODAL,
            message_type=Gtk.MessageType.QUESTION,
            buttons=Gtk.ButtonsType.YES_NO,
            text="Xoá tất cả lịch sử tải xuống?"
        )
        confirm.format_secondary_text("Hành động này chỉ xoá danh sách, không xoá file.")
        response = confirm.run()
        confirm.destroy()
        
        if response == Gtk.ResponseType.YES:
            clear_downloads()
            dialog.destroy()

    def _accel_downloads(self, *args):
        self._show_downloads_dialog()
        return True

    # -------------------------------------------------------------------------
    # FIND IN PAGE
    # -------------------------------------------------------------------------

    def _show_find_bar(self):
        if self.find_bar:
            self.find_bar.show()
            self.find_bar.entry.grab_focus()
            return

        if self.current_tab_idx < 0:
            return

        webview = self.tabs[self.current_tab_idx][0]
        find_controller = webview.get_find_controller()

        find_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        find_bar.get_style_context().add_class("find-bar")
        find_bar.set_margin_start(8)
        find_bar.set_margin_end(8)
        find_bar.set_margin_top(4)
        find_bar.set_margin_bottom(4)

        entry = Gtk.Entry()
        entry.set_placeholder_text("Tìm...")
        entry.set_width_chars(30)
        find_bar.pack_start(entry, False, False, 0)

        prev_btn = Gtk.Button.new_from_icon_name("go-up-symbolic", Gtk.IconSize.BUTTON)
        prev_btn.set_tooltip_text("Tìm trước đó")
        prev_btn.connect("clicked", lambda b: find_controller.search_previous())
        find_bar.pack_start(prev_btn, False, False, 0)

        next_btn = Gtk.Button.new_from_icon_name("go-down-symbolic", Gtk.IconSize.BUTTON)
        next_btn.set_tooltip_text("Tìm tiếp theo")
        next_btn.connect("clicked", lambda b: find_controller.search_next())
        find_bar.pack_start(next_btn, False, False, 0)

        close_btn = Gtk.Button.new_from_icon_name("window-close-symbolic", Gtk.IconSize.BUTTON)
        close_btn.connect("clicked", lambda b: self._hide_find_bar())
        find_bar.pack_end(close_btn, False, False, 0)

        main_box = self.get_child()
        main_box.pack_start(find_bar, False, False, 0)
        main_box.reorder_child(find_bar, len(main_box.get_children()) - 2)

        find_bar.show_all()
        entry.grab_focus()

        def on_find_activate(e):
            text = e.get_text()
            if text:
                find_controller.search(text, WebKit2.FindOptions.CASE_INSENSITIVE, 10)
        entry.connect("activate", on_find_activate)

        self.find_bar = find_bar
        self.find_bar.entry = entry

    def _hide_find_bar(self):
        if self.find_bar:
            self.find_bar.hide()
            self.find_bar = None

    def _accel_find(self, *args):
        self._show_find_bar()
        return True

    def _accel_escape(self, *args):
        if self.find_bar:
            self._hide_find_bar()
            return True
        if self.current_tab_idx >= 0:
            self.tabs[self.current_tab_idx][0].stop_loading()
        return True

    # -------------------------------------------------------------------------
    # KEYBOARD SHORTCUTS
    # -------------------------------------------------------------------------

    def _accel_new_tab(self, *args):
        self.create_tab(focus=True)
        return True

    def _accel_private_tab(self, *args):
        self._create_private_tab()
        return True

    def _accel_close_tab(self, *args):
        if self.current_tab_idx >= 0:
            self.close_tab(self.current_tab_idx)
        return True

    def _accel_next_tab(self, *args):
        if len(self.tabs) > 1:
            new_idx = (self.current_tab_idx + 1) % len(self.tabs)
            self.notebook.set_current_page(new_idx)
        return True

    def _accel_prev_tab(self, *args):
        if len(self.tabs) > 1:
            new_idx = (self.current_tab_idx - 1) % len(self.tabs)
            self.notebook.set_current_page(new_idx)
        return True

    def _accel_focus_address(self, *args):
        self.address_entry.grab_focus()
        self.address_entry.select_region(0, -1)
        return True

    def _accel_reload(self, *args):
        if self.current_tab_idx >= 0:
            self.tabs[self.current_tab_idx][0].reload()
        return True

    def _accel_back(self, *args):
        if self.current_tab_idx >= 0:
            self.tabs[self.current_tab_idx][0].go_back()
        return True

    def _accel_forward(self, *args):
        if self.current_tab_idx >= 0:
            self.tabs[self.current_tab_idx][0].go_forward()
        return True

    def _accel_zoom_in(self, *args):
        if self.current_tab_idx >= 0:
            webview = self.tabs[self.current_tab_idx][0]
            zoom = webview.get_zoom_level()
            webview.set_zoom_level(min(zoom + 0.1, 3.0))
        return True

    def _accel_zoom_out(self, *args):
        if self.current_tab_idx >= 0:
            webview = self.tabs[self.current_tab_idx][0]
            zoom = webview.get_zoom_level()
            webview.set_zoom_level(max(zoom - 0.1, 0.25))
        return True

    def _accel_zoom_reset(self, *args):
        if self.current_tab_idx >= 0:
            self.tabs[self.current_tab_idx][0].set_zoom_level(1.0)
        return True

    # -------------------------------------------------------------------------
    # SESSION RESTORE
    # -------------------------------------------------------------------------

    def _save_session(self):
        urls = []
        for webview, _, _, _, _, private_metadata, state in self.tabs:
            if private_metadata is not None:
                continue
            if webview is not None:
                uri = webview.get_uri()
            else:
                uri = state.get("url")
            if uri and not uri.startswith("about:"):
                urls.append(uri)

        if urls:
            SESSION_FILE.parent.mkdir(parents=True, exist_ok=True)
            with open(SESSION_FILE, "w") as f:
                json.dump(urls, f)

    def _restore_or_open_tabs(self):
        self._setup_downloads()

        # Explicit CLI URLs: load all of them (used for direct launches/tests).
        if self.urls_to_restore:
            for url in self.urls_to_restore:
                self.create_tab(url=url, focus=False)
            if self.tabs:
                self.notebook.set_current_page(0)
            self._start_suspend_timer()
            return

        # Lazy session restore: only the first tab loads now; the rest start
        # suspended as lightweight placeholders.
        if not self.no_restore and SESSION_FILE.exists():
            try:
                with open(SESSION_FILE, "r") as f:
                    urls = json.load(f)
                if isinstance(urls, list) and urls:
                    for url, suspended in build_restore_plan(urls):
                        if suspended:
                            self.create_suspended_tab(url, focus=False)
                        else:
                            self.create_tab(url=url, focus=False)
                    self.notebook.set_current_page(0)
                    self._start_suspend_timer()
                    return
            except (json.JSONDecodeError, IOError):
                pass

        self.create_tab(focus=True)
        self._start_suspend_timer()

    def _on_destroy(self, widget):
        self._destroyed = True
        if self._suspend_timer_id is not None:
            GLib.source_remove(self._suspend_timer_id)
            self._suspend_timer_id = None
        self._save_session()
        if self.get_application() is not None:
            self.get_application().quit()
        else:
            Gtk.main_quit()

    def _present_window(self):
        """Bring the existing window to front and focus it (single-instance relaunch)."""
        self.show()
        self.present()
        self.get_window().raise_()

    def _on_delete_event(self, widget, event):
        self._save_session()
        return False


# ============================================================================
# URL NORMALIZATION
# ============================================================================

def normalize_url(text: str) -> str:
    text = text.strip()
    if not text:
        return None
    
    _host = text.split("/")[0].split(":")[0].lower()
    if _host == "localhost":
        return f"http://{text}"
    parsed = urlparse(text)
    if parsed.scheme in ("http", "https", "file", "about"):
        return text
    
    if ' ' in text and '.' not in text:
        return f"https://www.google.com/search?q={quote(text)}"
    
    host = text.split("/")[0].split(":")[0].lower()
    if host == "localhost" or all(part.isdigit() for part in host.split(".")):
        return f"http://{text}"
    
    if '.' in text and ' ' not in text:
        return f"https://{text}"
    
    return f"https://www.google.com/search?q={quote(text)}"


# ============================================================================
# MAIN ENTRY POINT
# ============================================================================

def print_versions():
    print(f"Python: {sys.version.split()[0]}")
    print(f"PyGObject: {gi.__version__}")
    print(f"GTK: {Gtk.MAJOR_VERSION}.{Gtk.MINOR_VERSION}.{Gtk.MICRO_VERSION}")
    print(f"WebKit2: {WebKit2.MAJOR_VERSION}.{WebKit2.MINOR_VERSION}.{WebKit2.MICRO_VERSION}")


class KBrowserApplication(Gtk.Application):
    """Single-instance app: relaunches focus the existing window and open any
    passed URLs as new tabs instead of starting a second process."""

    def __init__(self, urls, no_restore):
        super().__init__(
            application_id=APP_ID,
            flags=Gio.ApplicationFlags.HANDLES_OPEN,
        )
        self.urls = list(urls)
        self.no_restore = no_restore
        self.browser = None

    def do_startup(self):
        Gtk.Application.do_startup(self)

    def do_activate(self):
        # First activation: build the whole UI (session restore, CLI URLs, home tab).
        if self.browser is None:
            self.browser = KBrowser(application=self, urls=self.urls, no_restore=self.no_restore)
            self.browser.show()
        else:
            # Relaunch with no URLs: just present/focus the existing window.
            self.browser._present_window()

    def do_open(self, files, hint):
        if self.browser is None:
            self.browser = KBrowser(
                application=self,
                urls=[f.get_uri() for f in files],
                no_restore=self.no_restore,
            )
            self.browser.show()
        else:
            for f in files:
                self.browser.create_tab(url=f.get_uri(), focus=False)
            self.browser._present_window()


def main():
    parser = argparse.ArgumentParser(description="KBrowser - Lightweight web browser")
    parser.add_argument("urls", nargs="*", help="URLs to open")
    parser.add_argument("--version", action="store_true", help="Print version and exit")
    parser.add_argument("--check", action="store_true", help="Check environment and exit")
    parser.add_argument("--no-restore", action="store_true", help="Do not restore previous session")

    args = parser.parse_args()

    if args.version or args.check:
        print_versions()
        sys.exit(0)

    app = KBrowserApplication(urls=args.urls, no_restore=args.no_restore)
    app.run(None)


if __name__ == "__main__":
    main()
