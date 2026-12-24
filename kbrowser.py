#!/usr/bin/env python3
"""
KBrowser - Lightweight web browser for Linux Mint
Uses Python 3 + GTK3 + WebKit2GTK 4.1 via PyGObject
"""

import os
import sys
import json
import argparse
from pathlib import Path
from urllib.parse import urlparse, quote
from datetime import datetime
import re

import gi
gi.require_version('Gtk', '3.0')
gi.require_version('WebKit2', '4.1')

from gi.repository import Gtk, Gdk, GLib, Gio, WebKit2, Pango

# ============================================================================
# CONSTANTS
# ============================================================================

# Safari-like user agent: WebKit engine, and YouTube serves playable formats for it.
# A Chrome UA made YouTube send Chrome formats that broke playback after ~30-60s (verified 2026-12-23).
# Change this string if needed to match a specific Chrome version
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/17.4 Safari/605.1.15"
)

APP_NAME = "KBrowser"
APP_ID = "io.github.kbrowser"

# Data directories for persistent sessions
DATA_DIR = Path.home() / ".local" / "share" / "kbrowser"
CACHE_DIR = Path.home() / ".cache" / "kbrowser"
SESSION_FILE = DATA_DIR / "tabs.json"
SETTINGS_FILE = DATA_DIR / "settings.json"
CONTENT_FILTERS_DIR = DATA_DIR / "content-filters"
FILTER_VERSION = "v4-easylist"
FILTER_IDENTIFIER = f"kbrowser-ads-{FILTER_VERSION}"
BOOKMARKS_FILE = DATA_DIR / "bookmarks.json"
HISTORY_FILE = DATA_DIR / "history.json"

# Download directory
DOWNLOAD_DIR = Path.home() / "Downloads"

# History cap
HISTORY_MAX_ENTRIES = 500

# Bookmarks bar max visible buttons before overflow
BOOKMARKS_BAR_MAX_VISIBLE = 15

# ============================================================================
# AD BLOCKING RULES
# ============================================================================

# Domains to block (ad/tracker domains)
BLOCKED_DOMAINS = [
    # Google ads
    "doubleclick.net",
    "googlesyndication.com",
    "googleadservices.com",
    "googletagmanager.com",
    "google-analytics.com",
    "analytics.google.com",
    # Facebook/Meta
    "facebook.net",
    "connect.facebook.net",
    # Analytics/tracking
    "scorecardresearch.com",
    "quantserve.com",
    "quantcount.com",
    "hotjar.com",
    "fullstory.com",
    "mixpanel.com",
    "segment.com",
    "segment.io",
    "amplitude.com",
    "chartbeat.com",
    "parsely.com",
    "newrelic.com",
    "nr-data.net",
    "clarity.ms",
    "mc.yandex.ru",
    # TikTok
    "analytics.tiktok.com",
    # LinkedIn
    "snap.licdn.com",
    "ads.linkedin.com",
    # Bing/Microsoft
    "bat.bing.com",
    # Pinterest
    "ct.pinterest.com",
    # Reddit
    "alb.reddit.com",
    # Quora
    "q.quora.com",
    # Twitter/X
    "analytics.twitter.com",
    "ads-api.twitter.com",
    "static.ads-twitter.com",
    # Push notifications
    "onesignal.com",
    "pushwoosh.com",
    # Ad networks
    "amazon-adsystem.com",
    "adnxs.com",
    "adsrvr.org",
    "criteo.com",
    "criteo.net",
    "taboola.com",
    "outbrain.com",
    "pubmatic.com",
    "rubiconproject.com",
    "openx.net",
    "casalemedia.com",
    "smartadserver.com",
    "adform.net",
    "bidswitch.net",
    "3lift.com",
    "sharethrough.com",
    "teads.tv",
    "moatads.com",
    "doubleverify.com",
    "adsafeprotected.com",
    "brandmetrics.com",
    # Additional ad/tracker domains
    "ads.yahoo.com",
    "adtechus.com",
    "advertising.com",
    "atdmt.com",
    "bluekai.com",
    "contextweb.com",
    "demdex.net",
    "everesttech.net",
    "exelator.com",
    "fastclick.net",
    "flurry.com",
    "imrworldwide.com",
    "krxd.net",
    "lijit.com",
    "liveintent.com",
    "media.net",
    "mediavine.com",
    "mookie1.com",
    "myvisualiq.net",
    "nxtck.com",
    "omtrdc.net",
    "pippio.com",
    "pixel.ad",
    "plista.com",
    "revcontent.com",
    "rlcdn.com",
    "serving-sys.com",
    "sitescout.com",
    "skimresources.com",
    "tapad.com",
    "tidaltv.com",
    "trackjs.com",
    "turn.com",
    "underdog.media",
    "zemanta.com",
    # DO NOT block: sentry.io (error reporting), intercom.io (support), drift.com (support), zendesk.com (support)
]

# Domains to NEVER block (exceptions)
NEVER_BLOCK_DOMAINS = [
    "youtube.com",
    "ytimg.com",
    "googlevideo.com",
    "google.com",
    "gstatic.com",
    "googleapis.com",
    "github.com",
    "githubusercontent.com",
]

# YouTube ad/tracking URL paths to block (Layer A)
# These are anchored to youtube.com hosts and block ad-related endpoints
YOUTUBE_AD_PATHS = [
    "/pagead/",
    "/ptracking",
    "/api/stats/ads",
    "/get_midroll_info",
    "/youtubei/v1/player/ad_break",
]

# Layer B: YouTube ad-skipping user script (injected at document end, top frame only)
# Defensive, quiet, tracks mute state to avoid fighting user's volume choices
YOUTUBE_AD_SKIP_SCRIPT = r"""
(function() {
    'use strict';
    // Guard against running twice
    if (window.__kbrowserYtAds) { return; }
    window.__kbrowserYtAds = true;
    
    var mutedByScript = false;
    var originalVolume = 1;
    
    // Hide overlay/banner ad containers
    var style = document.createElement('style');
    style.textContent = '\
        .ytp-ad-overlay-container { display: none !important; }\
        .ytp-ad-image-overlay { display: none !important; }\
        #masthead-ad { display: none !important; }\
        ytd-ad-slot-renderer { display: none !important; }\
        ytd-promoted-sparkles-web-renderer { display: none !important; }\
        ytd-display-ad-renderer { display: none !important; }\
        ytd-companion-slot-renderer { display: none !important; }\
    ';
    document.head.appendChild(style);
    
    function isAdShowing() {
        var player = document.querySelector('.html5-video-player');
        // Only the ad-showing class is reliable: .ytp-ad-module exists
        // in the DOM even when no ad is playing.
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
            
            // Mute and fast-forward
            if (!mutedByScript) {
                originalVolume = video.volume;
                mutedByScript = true;
                video.muted = true;
            }
            // Seek ONCE per ad, to 1.5s before the end, then let it
            // finish at normal speed so the player fires its end event.
            // Repeated seeking to duration-0.1 wedged the player black
            // at the ad end (owner test 2026-12-23).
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
            
            // Click skip button if present
            clickSkipButtons();
        } catch (e) {}
    }
    
    function handleNoAd() {
        try {
            var video = getVideoElement();
            if (!video) { return; }
            
            // Restore playback rate
            video.playbackRate = 1;
            
            // Unmute only if script muted it
            if (mutedByScript) {
                video.muted = false;
                video.volume = originalVolume;
                mutedByScript = false;
            }
        } catch (e) {}
    }
    
    // Poll every 500ms
    setInterval(function() {
        try {
            if (isAdShowing()) {
                handleAd();
            } else {
                handleNoAd();
            }
        } catch (e) {}
    }, 500);
    
    // Also observe DOM mutations for ad state changes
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


def load_filters_json() -> list | None:
    """
    Load filters.json shipped beside kbrowser.py.
    Returns list of WebKit content-blocker rules, or None if missing/corrupt.
    Supports .gz compressed files.
    """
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
                rules = json.load(f)
        else:
            with open(json_path, "r", encoding="utf-8") as f:
                content = f.read()
                # Check if it's a gzip placeholder
                placeholder = json.loads(content)
                if isinstance(placeholder, dict) and "_gzip" in placeholder:
                    # Need to load .gz instead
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


def generate_content_blocker_rules() -> list:
    """
    Generate Safari content-blocker format rules.
    Loads from filters.json if available, otherwise falls back to embedded list.
    Includes Layer A: YouTube ad/tracking path rules.
    """
    # Try to load filters.json first
    rules = load_filters_json()
    if rules is not None:
        print("Loaded rules from filters.json")
        # Filter out any rules that would block never-block domains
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
    
    # Fallback to embedded hand-written list
    print("filters.json missing/corrupt, falling back to embedded list")
    rules = []
    
    # Blocked domain rules
    for domain in BLOCKED_DOMAINS:
        # Escape dots for regex
        escaped_domain = domain.replace(".", "\\.")
        # Match domain as host (with optional subdomains)
        url_filter = f"^https?://([^/]+\\.)?{escaped_domain}[:/]"
        rule = {
            "trigger": {
                "url-filter": url_filter
            },
            "action": {
                "type": "block"
            }
        }
        rules.append(rule)
    
    # Layer A: YouTube ad path rules (anchored to youtube.com hosts)
    # Block specific ad/tracking paths while allowing main player calls
    for path in YOUTUBE_AD_PATHS:
        # Escape path for regex
        escaped_path = path.replace("/", "\\/")
        # Match youtube.com or www.youtube.com or any *.youtube.com
        url_filter = f"^https?://([^/]+\\.)?youtube\\.com{escaped_path}"
        rule = {
            "trigger": {
                "url-filter": url_filter
            },
            "action": {
                "type": "block"
            }
        }
        rules.append(rule)
    
    return rules


def validate_rules(rules: list) -> tuple:
    """
    Validate content blocker rules.
    Returns (is_valid, error_message).
    """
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
        
        # Validate regex
        try:
            import re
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
    
    return True, None


# ============================================================================
# SETTINGS HELPER
# ============================================================================

def load_settings() -> dict:
    """Load settings from JSON file."""
    default_settings = {
        "ad_blocking_enabled": True,
    }
    
    if not SETTINGS_FILE.exists():
        return default_settings
    
    try:
        with open(SETTINGS_FILE, "r") as f:
            settings = json.load(f)
        # Merge with defaults
        default_settings.update(settings)
        return default_settings
    except (json.JSONDecodeError, IOError) as e:
        print(f"Warning: Could not load settings: {e}", file=sys.stderr)
        return default_settings


def save_settings(settings: dict) -> bool:
    """Save settings to JSON file."""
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
    """Load bookmarks from JSON file. Returns empty list if missing/corrupt."""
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
    """Save bookmarks to JSON file."""
    try:
        BOOKMARKS_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(BOOKMARKS_FILE, "w") as f:
            json.dump(bookmarks, f, indent=2, ensure_ascii=False)
        return True
    except IOError as e:
        print(f"Warning: Could not save bookmarks: {e}", file=sys.stderr)
        return False


def add_bookmark(title: str, url: str) -> dict:
    """Add a bookmark. Returns the bookmark entry."""
    bookmarks = load_bookmarks()
    # Check if URL already exists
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
    """Remove a bookmark by URL. Returns True if removed."""
    bookmarks = load_bookmarks()
    original_len = len(bookmarks)
    bookmarks = [bm for bm in bookmarks if bm.get("url") != url]
    if len(bookmarks) < original_len:
        save_bookmarks(bookmarks)
        return True
    return False


def is_bookmarked(url: str) -> bool:
    """Check if URL is bookmarked."""
    bookmarks = load_bookmarks()
    for bm in bookmarks:
        if bm.get("url") == url:
            return True
    return False


# ============================================================================
# HISTORY HELPER
# ============================================================================

def load_history() -> list:
    """Load history from JSON file. Returns empty list if missing/corrupt."""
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
    """Save history to JSON file."""
    try:
        HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(HISTORY_FILE, "w") as f:
            json.dump(history, f, indent=2, ensure_ascii=False)
        return True
    except IOError as e:
        print(f"Warning: Could not save history: {e}", file=sys.stderr)
        return False


def add_history_entry(title: str, url: str) -> None:
    """Add a history entry. Caps at HISTORY_MAX_ENTRIES, collapses consecutive duplicates."""
    # Skip internal pages
    if not url or url.startswith("about:") or url.startswith("chrome:"):
        return
    
    history = load_history()
    
    # Check if last entry is same URL (consecutive duplicate)
    if history and history[0].get("url") == url:
        # Update existing entry
        history[0]["title"] = title or url
        history[0]["visited_at"] = datetime.now().isoformat()
    else:
        # Add new entry at front
        entry = {
            "title": title or url,
            "url": url,
            "visited_at": datetime.now().isoformat()
        }
        history.insert(0, entry)
    
    # Cap entries
    if len(history) > HISTORY_MAX_ENTRIES:
        history = history[:HISTORY_MAX_ENTRIES]
    
    save_history(history)


def clear_history() -> bool:
    """Clear all history."""
    try:
        HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(HISTORY_FILE, "w") as f:
            json.dump([], f)
        return True
    except IOError as e:
        print(f"Warning: Could not clear history: {e}", file=sys.stderr)
        return False


def search_history(query: str) -> list:
    """Search history by title or URL. Returns matching entries."""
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
# BROWSER CLASS
# ============================================================================

class KBrowser(Gtk.Window):
    def __init__(self, urls=None, no_restore=False):
        super().__init__(title=APP_NAME)
        self.set_default_size(1200, 800)
        self.set_icon_name("kbrowser")

        # Create data manager for persistent sessions
        self._setup_data_manager()

        # State
        # tabs: List of (webview, label_box, close_btn, favicon_img, title_label, private_metadata)
        # private_metadata: None for normal tabs, or dict for private tabs:
        #   {"timeout_minutes": int, "last_interaction": float, "timer_id": int, "data_manager": WebKit2.WebsiteDataManager}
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
        
        # Layer B: YouTube user script state
        self.youtube_script = None

        # Bookmarks state
        self.bookmarks = []
        self.bookmarks_bar = None
        self.bookmarks_overflow_menu = None

        # History completion
        self.completion_store = None
        self.completion = None

        # Star button guard: block handler during programmatic updates
        self._updating_star_state = False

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
        """Setup persistent data manager for cookies, localStorage, etc."""
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        CACHE_DIR.mkdir(parents=True, exist_ok=True)

        # Create website data manager with persistent storage
        self.data_manager = WebKit2.WebsiteDataManager(
            base_data_directory=str(DATA_DIR),
            base_cache_directory=str(CACHE_DIR),
        )

        # Configure cookie persistence
        cookie_manager = self.data_manager.get_cookie_manager()
        cookie_manager.set_persistent_storage(
            str(DATA_DIR / "cookies.sqlite"),
            WebKit2.CookiePersistentStorage.SQLITE,
        )
        cookie_manager.set_accept_policy(WebKit2.CookieAcceptPolicy.NO_THIRD_PARTY)

        # Create web context with the data manager
        self.web_context = WebKit2.WebContext.new_with_website_data_manager(self.data_manager)

        # Set user agent
        self.web_context.set_preferred_languages(["vi-VN", "vi", "en-US", "en"])

    def _init_ad_blocking(self):
        """Initialize ad blocking content filter store and YouTube script."""
        try:
            # Create content filter store
            CONTENT_FILTERS_DIR.mkdir(parents=True, exist_ok=True)
            self.content_filter_store = WebKit2.UserContentFilterStore.new(str(CONTENT_FILTERS_DIR))
            
            # Create YouTube ad-skip script (Layer B)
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
            
            # Try to load existing compiled filter
            self._load_compiled_filter()
            
            # If no compiled filter exists and ad blocking is enabled, compile now
            if self.ad_blocking_enabled and self.compiled_filter is None and self.filter_compile_error is None:
                self._compile_filter_sync()
        except Exception as e:
            self.filter_compile_error = f"Could not initialize content filter store: {e}"
            print(f"Ad blocking initialization error: {e}", file=sys.stderr)
        
        # Show status about filter source
        if self.ad_blocking_enabled:
            filters_loaded = load_filters_json() is not None
            if filters_loaded:
                self.status_label.set_text("Chặn quảng cáo: đã tải filters.json")
            elif self.compiled_filter:
                self.status_label.set_text("Chặn quảng cáo: dùng danh sách nhúng (fallback)")

    def _load_compiled_filter(self):
        """Load compiled filter from store if it exists."""
        if self.content_filter_store is None:
            return
        
        def on_loaded(store, result, user_data):
            try:
                filter_obj = store.load_finish(result)
                self.compiled_filter = filter_obj
                print(f"Loaded compiled filter: {filter_obj.get_identifier()}")
            except Exception as e:
                # Filter doesn't exist or load failed, will compile
                self.compiled_filter = None
                print(f"Could not load existing filter, will compile: {e}", file=sys.stderr)
            finally:
                # Apply filter to existing tabs if enabled
                if self.ad_blocking_enabled and self.compiled_filter:
                    self._apply_filter_to_all_tabs()
        
        self._load_complete = False
        _orig_on_loaded = on_loaded
        def _on_loaded_wait(store, result, user_data):
            try:
                _orig_on_loaded(store, result, user_data)
            finally:
                self._load_complete = True
        self.content_filter_store.load(FILTER_IDENTIFIER, None, _on_loaded_wait, None)
        # Wait for the async load so _init_ad_blocking does not recompile
        # when a cached compiled filter already exists.
        ctx = GLib.MainContext.default()
        timeout = GLib.get_monotonic_time() + 5 * GLib.TIME_SPAN_SECOND
        while not self._load_complete and GLib.get_monotonic_time() < timeout:
            ctx.iteration(True)

    def _compile_filter_sync(self):
        """Compile content blocker rules synchronously (before main loop)."""
        if self.content_filter_store is None:
            return
        
        # Generate rules
        rules = generate_content_blocker_rules()
        
        # Validate rules
        is_valid, error = validate_rules(rules)
        if not is_valid:
            self.filter_compile_error = f"Invalid rules: {error}"
            print(f"Ad blocking rules validation failed: {error}", file=sys.stderr)
            return
        
        # Write rules to temp file
        rules_file = CONTENT_FILTERS_DIR / "rules.json"
        try:
            with open(rules_file, "w") as f:
                json.dump(rules, f, indent=2)
        except IOError as e:
            self.filter_compile_error = f"Could not write rules file: {e}"
            print(f"Ad blocking rules write failed: {e}", file=sys.stderr)
            return
        
        # Compile asynchronously but wait for completion
        gio_file = Gio.File.new_for_path(str(rules_file))
        self._compile_complete = False
        
        def on_saved(store, result, user_data):
            try:
                filter_obj = store.save_from_file_finish(result)
                self.compiled_filter = filter_obj
                print(f"Compiled filter: {filter_obj.get_identifier()}")
                self.filter_compile_error = None
                
                # Apply to existing tabs if enabled
                if self.ad_blocking_enabled:
                    self._apply_filter_to_all_tabs()
            except Exception as e:
                self.filter_compile_error = f"Filter compilation failed: {e}"
                print(f"Ad blocking compilation failed: {e}", file=sys.stderr)
            finally:
                self._compile_complete = True
        
        self.content_filter_store.save_from_file(FILTER_IDENTIFIER, gio_file, None, on_saved, None)
        
        # Process events until compilation completes
        ctx = GLib.MainContext.default()
        timeout = GLib.get_monotonic_time() + 5 * GLib.TIME_SPAN_SECOND  # 5 second timeout
        while not self._compile_complete and GLib.get_monotonic_time() < timeout:
            ctx.iteration(True)
        
        if not self._compile_complete:
            self.filter_compile_error = "Filter compilation timed out"
            print("Ad blocking compilation timed out", file=sys.stderr)

    def _compile_filter(self):
        """Compile content blocker rules asynchronously."""
        if self.content_filter_store is None:
            return
        
        # Generate rules
        rules = generate_content_blocker_rules()
        
        # Validate rules
        is_valid, error = validate_rules(rules)
        if not is_valid:
            self.filter_compile_error = f"Invalid rules: {error}"
            print(f"Ad blocking rules validation failed: {error}", file=sys.stderr)
            return
        
        # Write rules to temp file
        rules_file = CONTENT_FILTERS_DIR / "rules.json"
        try:
            with open(rules_file, "w") as f:
                json.dump(rules, f, indent=2)
        except IOError as e:
            self.filter_compile_error = f"Could not write rules file: {e}"
            print(f"Ad blocking rules write failed: {e}", file=sys.stderr)
            return
        
        # Compile
        gio_file = Gio.File.new_for_path(str(rules_file))
        
        def on_saved(store, result, user_data):
            try:
                filter_obj = store.save_from_file_finish(result)
                self.compiled_filter = filter_obj
                print(f"Compiled filter: {filter_obj.get_identifier()}")
                self.filter_compile_error = None
                
                # Apply to existing tabs if enabled
                if self.ad_blocking_enabled:
                    self._apply_filter_to_all_tabs()
            except Exception as e:
                self.filter_compile_error = f"Filter compilation failed: {e}"
                print(f"Ad blocking compilation failed: {e}", file=sys.stderr)
        
        self.content_filter_store.save_from_file(FILTER_IDENTIFIER, gio_file, None, on_saved, None)

    def _apply_filter_to_all_tabs(self):
        """Apply the compiled filter to all open tabs."""
        if self.compiled_filter is None:
            return
        
        for webview, _, _, _, _, _ in self.tabs:
            self._add_filter_to_webview(webview)

    def _add_filter_to_webview(self, webview):
        """Add content filter to a WebView's UserContentManager."""
        if self.compiled_filter is None:
            return
        
        user_content_manager = webview.get_user_content_manager()
        if user_content_manager is None:
            # Create user content manager if not exists
            user_content_manager = WebKit2.UserContentManager.new()
            webview.set_user_content_manager(user_content_manager)
        
        try:
            user_content_manager.add_filter(self.compiled_filter)
        except Exception as e:
            print(f"Could not add filter to webview: {e}", file=sys.stderr)

    def _remove_filter_from_webview(self, webview):
        """Remove content filter from a WebView's UserContentManager."""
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
        """Add YouTube ad-skip script to a WebView's UserContentManager."""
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
        """Remove YouTube ad-skip script from a WebView's UserContentManager."""
        if self.youtube_script is None:
            return
        
        user_content_manager = webview.get_user_content_manager()
        if user_content_manager is None:
            return
        
        try:
            user_content_manager.remove_script(self.youtube_script)
        except Exception as e:
            print(f"Could not remove YouTube script from webview: {e}", file=sys.stderr)

    def _toggle_ad_blocking(self):
        """Toggle ad blocking on/off (Layer A + Layer B)."""
        self.ad_blocking_enabled = not self.ad_blocking_enabled
        self.settings["ad_blocking_enabled"] = self.ad_blocking_enabled
        save_settings(self.settings)
        
        if self.ad_blocking_enabled:
            # Apply filter to all tabs
            if self.compiled_filter:
                self._apply_filter_to_all_tabs()
            # Add YouTube script to all tabs
            if self.youtube_script:
                for webview, _, _, _, _, _ in self.tabs:
                    self._add_youtube_script_to_webview(webview)
            self.status_label.set_text("Đã bật chặn quảng cáo")
            if not self.compiled_filter:
                # Need to compile first
                self._compile_filter()
                self.status_label.set_text("Đang biên dịch bộ lọc chặn quảng cáo...")
        else:
            # Remove filter and YouTube script from all tabs
            for webview, _, _, _, _, _ in self.tabs:
                self._remove_filter_from_webview(webview)
                self._remove_youtube_script_from_webview(webview)
            self.status_label.set_text("Đã tắt chặn quảng cáo")
        
        # Update toggle button state
        if hasattr(self, 'ad_block_toggle_btn'):
            self.ad_block_toggle_btn.set_active(self.ad_blocking_enabled)

    def _build_ui(self):
        """Build the main window UI."""
        main_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.add(main_box)

        # Toolbar
        self._build_toolbar(main_box)

        # Bookmarks bar
        self._build_bookmarks_bar(main_box)

        # Tab bar
        self._build_tab_bar(main_box)

        # Progress bar (hidden by default)
        self._build_progress_bar(main_box)

        # Status bar
        self._build_status_bar(main_box)

        main_box.show_all()

    def _build_toolbar(self, parent):
        """Build navigation toolbar."""
        toolbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        toolbar.get_style_context().add_class("toolbar")
        toolbar.set_margin_start(8)
        toolbar.set_margin_end(8)
        toolbar.set_margin_top(6)
        toolbar.set_margin_bottom(6)
        parent.pack_start(toolbar, False, False, 0)

        # Navigation buttons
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

        # Separator
        sep = Gtk.Separator(orientation=Gtk.Orientation.VERTICAL)
        toolbar.pack_start(sep, False, False, 4)

        # Address bar with completion
        self.address_entry = Gtk.Entry()
        self.address_entry.set_placeholder_text("Nhập địa chỉ hoặc tìm kiếm...")
        self.address_entry.connect("activate", self._on_address_activate)
        self.address_entry.connect("focus-in-event", self._on_address_focus)
        self.address_entry.connect("changed", self._on_address_changed)
        toolbar.pack_start(self.address_entry, True, True, 0)

        # Setup EntryCompletion
        self._setup_completion()

        # New tab button
        new_tab_btn = Gtk.Button.new_from_icon_name("tab-new-symbolic", Gtk.IconSize.BUTTON)
        new_tab_btn.set_tooltip_text("Tab mới (Ctrl+T)")
        new_tab_btn.connect("clicked", self._on_new_tab)
        toolbar.pack_start(new_tab_btn, False, False, 0)

        # Private tab button
        self.private_tab_btn = Gtk.Button.new_from_icon_name("folder-secret-symbolic", Gtk.IconSize.BUTTON)
        self.private_tab_btn.set_tooltip_text("Tab riêng (Ctrl+Shift+T)")
        self.private_tab_btn.connect("clicked", self._on_private_tab)
        toolbar.pack_start(self.private_tab_btn, False, False, 0)

        # Bookmark star button
        self.bookmark_star_btn = Gtk.ToggleButton()
        icon = Gtk.Image.new_from_icon_name("starred-symbolic", Gtk.IconSize.BUTTON)
        self.bookmark_star_btn.add(icon)
        self.bookmark_star_btn.set_tooltip_text("Dấu trang (Ctrl+D)")
        self.bookmark_star_btn.connect("toggled", self._on_bookmark_star_toggled)
        toolbar.pack_start(self.bookmark_star_btn, False, False, 0)

        # Ad block toggle button
        self.ad_block_toggle_btn = Gtk.ToggleButton.new_with_label("Chặn quảng cáo")
        self.ad_block_toggle_btn.set_active(self.ad_blocking_enabled)
        self.ad_block_toggle_btn.set_tooltip_text("Bật/tắt chặn quảng cáo")
        self.ad_block_toggle_btn.connect("toggled", self._on_ad_block_toggle)
        toolbar.pack_start(self.ad_block_toggle_btn, False, False, 0)

        # Find button
        find_btn = Gtk.Button.new_from_icon_name("edit-find-symbolic", Gtk.IconSize.BUTTON)
        find_btn.set_tooltip_text("Tìm trong trang (Ctrl+F)")
        find_btn.connect("clicked", self._on_find)
        toolbar.pack_start(find_btn, False, False, 0)

    def _setup_completion(self):
        """Setup EntryCompletion for address bar."""
        # ListStore: title (str), url (str), is_bookmark (bool)
        self.completion_store = Gtk.ListStore(str, str, bool)
        
        self.completion = Gtk.EntryCompletion()
        self.completion.set_model(self.completion_store)
        self.completion.set_text_column(0)  # Show title in dropdown
        self.completion.set_minimum_key_length(1)
        self.completion.set_popup_completion(True)
        self.completion.set_popup_set_width(True)
        
        # Use title column for matching
        self.completion.set_match_func(self._completion_match_func, None)
        
        # Render with star for bookmarks
        renderer = Gtk.CellRendererText()
        self.completion.pack_start(renderer, True)
        self.completion.set_cell_data_func(renderer, self._completion_cell_data, None)
        
        # Handle selection
        self.completion.connect("match-selected", self._on_completion_match_selected)
        
        self.address_entry.set_completion(self.completion)

    def _completion_match_func(self, completion, key, iter, user_data):
        """Custom match function: substring match on title and URL, case-insensitive."""
        model = completion.get_model()
        title = model.get_value(iter, 0).lower()
        url = model.get_value(iter, 1).lower()
        key_lower = key.lower()
        return key_lower in title or key_lower in url

    def _completion_cell_data(self, completion, renderer, model, iter, user_data):
        """Add star prefix for bookmark entries."""
        is_bookmark = model.get_value(iter, 2)
        title = model.get_value(iter, 0)
        url = model.get_value(iter, 1)
        label = f"{title}  —  {url}" if title and title != url else url
        renderer.set_property("text", f"⭐ {label}" if is_bookmark else label)

    def _on_completion_match_selected(self, completion, model, iter):
        """Handle completion selection (Enter or click)."""
        url = model.get_value(iter, 1)
        if url:
            self._navigate_current_tab(url)
        return True

    def _on_ad_block_toggle(self, btn):
        """Handle ad block toggle button."""
        self._toggle_ad_blocking()

    def _build_bookmarks_bar(self, parent):
        """Build bookmarks bar under toolbar."""
        self.bookmarks_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        self.bookmarks_bar.get_style_context().add_class("bookmarks-bar")
        self.bookmarks_bar.set_margin_start(8)
        self.bookmarks_bar.set_margin_end(8)
        self.bookmarks_bar.set_margin_top(4)
        self.bookmarks_bar.set_margin_bottom(4)
        parent.pack_start(self.bookmarks_bar, False, False, 0)
        
        # Overflow menu button
        self.bookmarks_overflow_btn = Gtk.Button.new_with_label("»")
        self.bookmarks_overflow_btn.set_tooltip_text("Thêm dấu trang")
        self.bookmarks_overflow_btn.connect("clicked", self._on_bookmarks_overflow)
        self.bookmarks_bar.pack_end(self.bookmarks_overflow_btn, False, False, 0)
        
        self._refresh_bookmarks_bar()

    def _build_tab_bar(self, parent):
        """Build tab bar using Gtk.Notebook."""
        self.notebook = Gtk.Notebook()
        self.notebook.set_scrollable(True)
        self.notebook.set_tab_pos(Gtk.PositionType.TOP)
        self.notebook.connect("switch-page", self._on_tab_switch)
        self.notebook.connect("page-added", self._on_page_added)
        parent.pack_start(self.notebook, True, True, 0)

    def _build_progress_bar(self, parent):
        """Build progress bar."""
        self.progress_bar = Gtk.ProgressBar()
        self.progress_bar.set_margin_start(8)
        self.progress_bar.set_margin_end(8)
        parent.pack_start(self.progress_bar, False, False, 0)

    def _build_status_bar(self, parent):
        """Build status bar."""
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
        """Setup keyboard shortcuts."""
        accel_group = Gtk.AccelGroup()
        self.add_accel_group(accel_group)

        # Ctrl+T: new tab
        key, mod = Gtk.accelerator_parse("<Ctrl>t")
        accel_group.connect(key, mod, Gtk.AccelFlags.VISIBLE, self._accel_new_tab)

        # Ctrl+Shift+T: private tab
        key, mod = Gtk.accelerator_parse("<Ctrl><Shift>t")
        accel_group.connect(key, mod, Gtk.AccelFlags.VISIBLE, self._accel_private_tab)

        # Ctrl+W: close tab
        key, mod = Gtk.accelerator_parse("<Ctrl>w")
        accel_group.connect(key, mod, Gtk.AccelFlags.VISIBLE, self._accel_close_tab)

        # Ctrl+Tab: next tab
        key, mod = Gtk.accelerator_parse("<Ctrl><Shift>Tab")
        accel_group.connect(key, mod, Gtk.AccelFlags.VISIBLE, self._accel_prev_tab)

        key, mod = Gtk.accelerator_parse("<Ctrl>Tab")
        accel_group.connect(key, mod, Gtk.AccelFlags.VISIBLE, self._accel_next_tab)

        # Ctrl+L: focus address bar
        key, mod = Gtk.accelerator_parse("<Ctrl>l")
        accel_group.connect(key, mod, Gtk.AccelFlags.VISIBLE, self._accel_focus_address)

        # Ctrl+R / F5: reload
        key, mod = Gtk.accelerator_parse("<Ctrl>r")
        accel_group.connect(key, mod, Gtk.AccelFlags.VISIBLE, self._accel_reload)

        key, mod = Gtk.accelerator_parse("F5")
        accel_group.connect(key, mod, Gtk.AccelFlags.VISIBLE, self._accel_reload)

        # Alt+Left / Alt+Right: back/forward
        key, mod = Gtk.accelerator_parse("<Alt>Left")
        accel_group.connect(key, mod, Gtk.AccelFlags.VISIBLE, self._accel_back)

        key, mod = Gtk.accelerator_parse("<Alt>Right")
        accel_group.connect(key, mod, Gtk.AccelFlags.VISIBLE, self._accel_forward)

        # Ctrl+plus / Ctrl+minus / Ctrl+0: zoom
        key, mod = Gtk.accelerator_parse("<Ctrl>plus")
        accel_group.connect(key, mod, Gtk.AccelFlags.VISIBLE, self._accel_zoom_in)

        key, mod = Gtk.accelerator_parse("<Ctrl>minus")
        accel_group.connect(key, mod, Gtk.AccelFlags.VISIBLE, self._accel_zoom_out)

        key, mod = Gtk.accelerator_parse("<Ctrl>0")
        accel_group.connect(key, mod, Gtk.AccelFlags.VISIBLE, self._accel_zoom_reset)

        # Ctrl+F: find
        key, mod = Gtk.accelerator_parse("<Ctrl>f")
        accel_group.connect(key, mod, Gtk.AccelFlags.VISIBLE, self._accel_find)

        # Ctrl+D: bookmark
        key, mod = Gtk.accelerator_parse("<Ctrl>d")
        accel_group.connect(key, mod, Gtk.AccelFlags.VISIBLE, self._accel_bookmark)

        # Ctrl+H: history
        key, mod = Gtk.accelerator_parse("<Ctrl>h")
        accel_group.connect(key, mod, Gtk.AccelFlags.VISIBLE, self._accel_history)

        # Esc: close find bar / stop loading
        key, mod = Gtk.accelerator_parse("Escape")
        accel_group.connect(key, mod, Gtk.AccelFlags.VISIBLE, self._accel_escape)

    # -------------------------------------------------------------------------
    # TAB MANAGEMENT
    # -------------------------------------------------------------------------

    def create_tab(self, url=None, focus=True, background=False):
        """Create a new tab with a WebView."""
        # Create WebView with persistent context
        webview = WebKit2.WebView.new_with_context(self.web_context)
        webview.get_settings().set_user_agent(USER_AGENT)

        # Enable page cache
        settings = webview.get_settings()
        settings.set_enable_page_cache(True)

        # Setup WebView signals (WebKit2 4.1 uses notify:: for property changes)
        webview.connect("notify::title", self._on_title_changed)
        webview.connect("notify::favicon", self._on_favicon_changed)
        webview.connect("load-changed", self._on_load_changed)
        webview.connect("notify::uri", self._on_uri_changed)
        webview.connect("decide-policy", self._on_decide_policy)
        webview.connect("create", self._on_webview_create)
        webview.connect("authenticate", self._on_authenticate)
        webview.connect("insecure-content-detected", self._on_insecure_content)
        webview.connect("load-failed", self._on_load_failed)
        webview.connect("notify::estimated-load-progress", self._on_load_progress)
        webview.connect("notify::can-go-back", self._on_can_go_back)
        webview.connect("notify::can-go-forward", self._on_can_go_forward)

        # Permission requests
        webview.connect("permission-request", self._on_permission_request)

        # TLS certificate errors
        webview.connect("load-failed-with-tls-errors", self._on_tls_error)

        # Create tab label with favicon, title, close button
        label_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        label_box.set_margin_start(4)
        label_box.set_margin_end(4)

        favicon_img = Gtk.Image()
        favicon_img.set_from_icon_name("text-html", Gtk.IconSize.MENU)
        label_box.pack_start(favicon_img, False, False, 0)

        title_label = Gtk.Label(label="Tab mới")
        title_label.set_max_width_chars(20)
        label_box.set_size_request(170, -1)
        title_label.set_ellipsize(Pango.EllipsizeMode.END)
        label_box.pack_start(title_label, True, True, 0)

        close_btn = Gtk.Button.new_from_icon_name("window-close-symbolic", Gtk.IconSize.MENU)
        close_btn.set_relief(Gtk.ReliefStyle.NONE)
        close_btn.connect("clicked", self._on_close_tab_clicked, len(self.tabs))
        label_box.pack_start(close_btn, False, False, 0)

        label_box.show_all()

        # Add to notebook
        tab_idx = self.notebook.append_page(webview, label_box)
        webview.show()
        # tabs: (webview, label_box, close_btn, favicon_img, title_label, private_metadata)
        self.tabs.append((webview, label_box, close_btn, favicon_img, title_label, None))

        # Apply ad blocking filter if enabled
        if self.ad_blocking_enabled and self.compiled_filter:
            self._add_filter_to_webview(webview)
        
        # Apply YouTube script if enabled
        if self.ad_blocking_enabled and self.youtube_script:
            self._add_youtube_script_to_webview(webview)

        # Navigate to URL or home page
        if url:
            webview.load_uri(url)
        else:
            self._load_home_page(webview)

        if focus and not background:
            self.notebook.set_current_page(tab_idx)

        return tab_idx

    def _load_home_page(self, webview):
        """Load the built-in home page."""
        webview.load_html(self._get_home_page_html(), "about:blank")

    def _get_home_page_html(self) -> str:
        """Generate home page HTML with bookmarks as shortcuts."""
        bookmarks = load_bookmarks()
        shortcut_items = ""
        for bm in bookmarks[:9]:  # Show up to 9 bookmarks
            title = bm.get("title", "Bookmark")
            url = bm.get("url", "#")
            # Escape for HTML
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
h1 {{
    font-size: 2.5rem;
    color: #333;
    margin-bottom: 8px;
}}
.subtitle {{
    color: #666;
    margin-bottom: 30px;
    font-size: 1rem;
}}
.search-box {{
    display: flex;
    gap: 10px;
    margin-bottom: 30px;
}}
.search-box input {{
    flex: 1;
    padding: 12px 16px;
    border: 2px solid #e0e0e0;
    border-radius: 8px;
    font-size: 1rem;
    outline: none;
    transition: border-color 0.2s;
}}
.search-box input:focus {{
    border-color: #667eea;
}}
.search-box button {{
    padding: 12px 24px;
    background: #667eea;
    color: white;
    border: none;
    border-radius: 8px;
    font-size: 1rem;
    cursor: pointer;
    transition: background 0.2s;
}}
.search-box button:hover {{
    background: #5a6fd6;
}}
.shortcuts {{
    display: grid;
    grid-template-columns: repeat(3, 1fr);
    gap: 15px;
}}
.shortcut {{
    display: flex;
    flex-direction: column;
    align-items: center;
    padding: 15px;
    border-radius: 8px;
    background: #f5f5f5;
    text-decoration: none;
    color: #333;
    transition: background 0.2s;
}}
.shortcut:hover {{
    background: #e8e8e8;
}}
.shortcut-icon {{
    font-size: 1.5rem;
    margin-bottom: 5px;
}}
.shortcut-label {{
    font-size: 0.85rem;
}}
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
        """Private tab button clicked."""
        self._create_private_tab()

    def _create_private_tab(self):
        """Create a private tab with idle timeout dialog."""
        # Show timeout selection dialog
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
        
        # Timeout options
        timeout_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.timeout_radio = {}
        for minutes in [5, 15, 30, 60]:
            radio = Gtk.RadioButton.new_with_label(None, f"{minutes} phút")
            if minutes == 15:
                radio.set_active(True)
            self.timeout_radio[minutes] = radio
            timeout_box.pack_start(radio, False, False, 0)
        content.pack_start(timeout_box, False, False, 0)
        
        # Buttons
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
        """Create private tab after timeout selection."""
        # Get selected timeout
        timeout_minutes = 15
        for minutes, radio in self.timeout_radio.items():
            if radio.get_active():
                timeout_minutes = minutes
                break
        
        dialog.destroy()
        
        # Create ephemeral data manager
        ephemeral_data_manager = WebKit2.WebsiteDataManager.new_ephemeral()
        
        # Create web context for ephemeral session
        ephemeral_context = WebKit2.WebContext.new_with_website_data_manager(ephemeral_data_manager)
        ephemeral_context.set_preferred_languages(["vi-VN", "vi", "en-US", "en"])
        
        # Create WebView with ephemeral context
        webview = WebKit2.WebView.new_with_context(ephemeral_context)
        webview.get_settings().set_user_agent(USER_AGENT)
        settings = webview.get_settings()
        settings.set_enable_page_cache(True)
        
        # Setup signals
        webview.connect("notify::title", self._on_title_changed)
        webview.connect("notify::favicon", self._on_favicon_changed)
        webview.connect("load-changed", self._on_load_changed_private)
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
        
        # Create tab label with 🔒 prefix
        label_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        label_box.set_margin_start(4)
        label_box.set_margin_end(4)
        
        favicon_img = Gtk.Image()
        favicon_img.set_from_icon_name("folder-secret-symbolic", Gtk.IconSize.MENU)
        label_box.pack_start(favicon_img, False, False, 0)
        
        title_label = Gtk.Label(label="🔒 Tab riêng")
        title_label.set_max_width_chars(20)
        label_box.set_size_request(170, -1)
        title_label.set_ellipsize(Pango.EllipsizeMode.END)
        label_box.pack_start(title_label, True, True, 0)
        
        close_btn = Gtk.Button.new_from_icon_name("window-close-symbolic", Gtk.IconSize.MENU)
        close_btn.set_relief(Gtk.ReliefStyle.NONE)
        close_btn.connect("clicked", self._on_close_tab_clicked, len(self.tabs))
        label_box.pack_start(close_btn, False, False, 0)
        
        label_box.show_all()
        
        # Add to notebook
        tab_idx = self.notebook.append_page(webview, label_box)
        webview.show()
        
        # Private metadata
        now = GLib.get_monotonic_time() / 1_000_000.0
        private_metadata = {
            "timeout_minutes": timeout_minutes,
            "last_interaction": now,
            "timer_id": None,
            "data_manager": ephemeral_data_manager
        }
        
        # tabs: (webview, label_box, close_btn, favicon_img, title_label, private_metadata)
        self.tabs.append((webview, label_box, close_btn, favicon_img, title_label, private_metadata))
        
        # Apply ad blocking filter if enabled
        if self.ad_blocking_enabled and self.compiled_filter:
            self._add_filter_to_webview(webview)
        
        # Apply YouTube script if enabled
        if self.ad_blocking_enabled and self.youtube_script:
            self._add_youtube_script_to_webview(webview)
        
        # Load home page
        self._load_home_page(webview)
        
        # Start idle timer
        self._start_idle_timer(tab_idx)
        
        # Focus the tab
        self.notebook.set_current_page(tab_idx)
        
        self.status_label.set_text(f"Tab riêng sẽ tự đóng sau {timeout_minutes} phút không dùng")

    def _start_idle_timer(self, tab_idx):
        """Start the idle timer for a private tab."""
        if tab_idx < 0 or tab_idx >= len(self.tabs):
            return
        
        webview, _, _, _, _, private_metadata = self.tabs[tab_idx]
        if private_metadata is None:
            return
        
        # Cancel existing timer
        if private_metadata["timer_id"] is not None:
            GLib.source_remove(private_metadata["timer_id"])
        
        # Schedule next check
        timer_id = GLib.timeout_add_seconds(1, self._check_idle_timeout, webview)
        private_metadata["timer_id"] = timer_id
        
        # Update tooltip with remaining time
        self._update_private_tab_tooltip(tab_idx)

    def _check_idle_timeout(self, webview_ref):
        """Check if private tab has exceeded idle timeout.

        Looks the tab up by its WebView identity, not by index: closing an
        earlier tab shifts indices, and an index-based timer would then
        watch (or close) the wrong tab.
        """
        tab_idx = next((i for i, t in enumerate(self.tabs) if t[0] is webview_ref), -1)
        if tab_idx < 0:
            return False
        
        webview, _, _, _, _, private_metadata = self.tabs[tab_idx]
        if private_metadata is None:
            return False
        
        now = GLib.get_monotonic_time() / 1_000_000.0
        elapsed = now - private_metadata["last_interaction"]
        timeout_seconds = private_metadata["timeout_minutes"] * 60
        
        if elapsed >= timeout_seconds:
            # Timeout reached - close tab
            self._close_private_tab(tab_idx)
            return False
        
        # Update tooltip
        self._update_private_tab_tooltip(tab_idx)
        
        return True  # Continue timer

    def _update_private_tab_tooltip(self, tab_idx):
        """Update tooltip with remaining idle time."""
        if tab_idx < 0 or tab_idx >= len(self.tabs):
            return
        
        webview, label_box, _, _, _, private_metadata = self.tabs[tab_idx]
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
        """Close a private tab and clean up."""
        if tab_idx < 0 or tab_idx >= len(self.tabs):
            return
        
        webview, label_box, close_btn, favicon_img, title_label, private_metadata = self.tabs[tab_idx]
        if private_metadata is None:
            return
        
        # Cancel timer
        if private_metadata["timer_id"] is not None:
            GLib.source_remove(private_metadata["timer_id"])
        
        # Show status message
        self.status_label.set_text(f"Đã đóng tab riêng sau {private_metadata['timeout_minutes']} phút không dùng")
        
        # Remove from notebook
        self.notebook.remove_page(tab_idx)
        self.tabs.pop(tab_idx)
        
        # Update close button indices
        for i, (_, _, cb, _, _, _) in enumerate(self.tabs):
            cb.disconnect_by_func(self._on_close_tab_clicked)
            cb.connect("clicked", self._on_close_tab_clicked, i)
        
        # If no tabs left, open home tab
        if len(self.tabs) == 0:
            self.create_tab(focus=True)
        else:
            self.current_tab_idx = min(tab_idx, len(self.tabs) - 1)
            self._update_current_tab()

    def _reset_idle_timer(self, tab_idx):
        """Reset idle timer for a private tab."""
        if tab_idx < 0 or tab_idx >= len(self.tabs):
            return
        
        webview, _, _, _, _, private_metadata = self.tabs[tab_idx]
        if private_metadata is None:
            return
        
        private_metadata["last_interaction"] = GLib.get_monotonic_time() / 1_000_000.0
        
        # Restart timer
        self._start_idle_timer(tab_idx)

    def close_tab(self, idx):
        """Close a tab by index."""
        if idx < 0 or idx >= len(self.tabs):
            return

        webview, label_box, close_btn, favicon_img, title_label, private_metadata = self.tabs[idx]

        # For private tabs, cancel timer and clean up
        if private_metadata is not None:
            self._close_private_tab(idx)
            return

        # Save session before closing
        self._save_session()

        # Remove from notebook
        self.notebook.remove_page(idx)
        self.tabs.pop(idx)

        # Update close button indices
        for i, (_, _, cb, _, _, _) in enumerate(self.tabs):
            cb.disconnect_by_func(self._on_close_tab_clicked)
            cb.connect("clicked", self._on_close_tab_clicked, i)

        # If no tabs left, open home tab or close window
        if len(self.tabs) == 0:
            self.create_tab(focus=True)
        else:
            self.current_tab_idx = min(idx, len(self.tabs) - 1)
            self._update_current_tab()

    def _update_current_tab(self):
        """Update UI for current tab."""
        if self.current_tab_idx < 0 or self.current_tab_idx >= len(self.tabs):
            return

        webview, _, _, _, _, _ = self.tabs[self.current_tab_idx]

        # Update address bar
        uri = webview.get_uri()
        if uri and not uri.startswith("about:"):
            self.address_entry.set_text(uri)

        # Update navigation buttons
        self.back_btn.set_sensitive(webview.can_go_back())
        self.forward_btn.set_sensitive(webview.can_go_forward())

        # Update bookmark star state
        self._update_bookmark_star_state(uri)

    # -------------------------------------------------------------------------
    # EVENT HANDLERS - UI
    # -------------------------------------------------------------------------

    def _navigate_current_tab(self, url):
        idx = self.notebook.get_current_page()
        if 0 <= idx < len(self.tabs):
            self.current_tab_idx = idx
            self.tabs[idx][0].load_uri(url)
        else:
            self.create_tab(url=url, focus=True)

    def _on_address_activate(self, entry):
        """Handle Enter in address bar."""
        # If a completion is selected, it was already handled by match-selected
        # Otherwise, treat as search/navigation
        text = entry.get_text().strip()
        if text:
            url = normalize_url(text)
            if url:
                self._navigate_current_tab(url)
                # Reset idle timer for active private tab
                self._reset_idle_timer(self.current_tab_idx)

    def _on_address_focus(self, entry, event):
        """Select all text when address bar is focused."""
        entry.select_region(0, -1)

    def _on_address_changed(self, entry):
        """Handle address bar text change for completion."""
        text = entry.get_text()
        self._update_completion_suggestions(text)

    def _update_completion_suggestions(self, query: str):
        """Update completion store with matching history and bookmarks."""
        if not self.completion_store:
            return
        
        self.completion_store.clear()
        
        if not query:
            return
        
        results = []
        query_lower = query.lower()
        
        # Bookmarks first (marked with star)
        bookmarks = load_bookmarks()
        for bm in bookmarks:
            title = bm.get("title", "")
            url = bm.get("url", "")
            if query_lower in title.lower() or query_lower in url.lower():
                results.append((title, url, True))  # True = bookmark
        
        # Then history
        history = load_history()
        for entry in history:
            title = entry.get("title", "")
            url = entry.get("url", "")
            if query_lower in title.lower() or query_lower in url.lower():
                # Avoid duplicates if bookmark already added
                if not any(url == r[1] for r in results):
                    results.append((title, url, False))
        
        # Cap at 8 rows
        results = results[:8]
        
        for title, url, is_bookmark in results:
            self.completion_store.append([title, url, is_bookmark])

    def _on_new_tab(self, btn):
        """New tab button clicked."""
        self.create_tab(focus=True)

    def _on_back(self, btn):
        """Back button clicked."""
        if self.current_tab_idx >= 0 and self.current_tab_idx < len(self.tabs):
            self.tabs[self.current_tab_idx][0].go_back()

    def _on_forward(self, btn):
        """Forward button clicked."""
        if self.current_tab_idx >= 0 and self.current_tab_idx < len(self.tabs):
            self.tabs[self.current_tab_idx][0].go_forward()

    def _on_reload(self, btn):
        """Reload button clicked."""
        if self.current_tab_idx >= 0 and self.current_tab_idx < len(self.tabs):
            self.tabs[self.current_tab_idx][0].reload()

    def _on_stop(self, btn):
        """Stop button clicked."""
        if self.current_tab_idx >= 0 and self.current_tab_idx < len(self.tabs):
            self.tabs[self.current_tab_idx][0].stop_loading()

    def _on_find(self, btn):
        """Find button clicked."""
        self._show_find_bar()

    def _on_tab_switch(self, notebook, page, page_num):
        """Tab switched."""
        self.current_tab_idx = page_num
        self._update_current_tab()
        # Reset idle timer for newly active private tab
        self._reset_idle_timer(page_num)

    def _on_page_added(self, notebook, child, page_num):
        """Page added to notebook."""
        pass

    def _on_close_tab_clicked(self, btn, idx):
        """Close tab button clicked."""
        self.close_tab(idx)

    # -------------------------------------------------------------------------
    # BOOKMARK HANDLERS
    # -------------------------------------------------------------------------

    def _on_bookmark_star_toggled(self, btn):
        """Handle bookmark star button toggle."""
        # Ignore if we're updating state programmatically
        if self._updating_star_state:
            return
        
        if self.current_tab_idx < 0 or self.current_tab_idx >= len(self.tabs):
            return
        
        webview, _, _, _, _, _ = self.tabs[self.current_tab_idx]
        uri = webview.get_uri()
        title = webview.get_title() or uri
        
        if not uri or uri.startswith("about:"):
            btn.set_active(False)
            return
        
        if btn.get_active():
            # Add bookmark
            add_bookmark(title, uri)
            self.status_label.set_text("Đã thêm dấu trang")
        else:
            # Remove bookmark
            remove_bookmark(uri)
            self.status_label.set_text("Đã bỏ dấu trang")
        
        self._refresh_bookmarks_bar()

    def _update_bookmark_star_state(self, url):
        """Update star button state based on current URL."""
        self._updating_star_state = True
        try:
            if not url or url.startswith("about:"):
                self.bookmark_star_btn.set_active(False)
            else:
                self.bookmark_star_btn.set_active(is_bookmarked(url))
        finally:
            self._updating_star_state = False

    def _refresh_bookmarks_bar(self):
        """Refresh bookmarks bar with current bookmarks."""
        # Clear existing buttons (keep overflow)
        for child in self.bookmarks_bar.get_children():
            if child != self.bookmarks_overflow_btn:
                self.bookmarks_bar.remove(child)
        
        bookmarks = load_bookmarks()
        
        if not bookmarks:
            self.bookmarks_bar.hide()
            return
        
        self.bookmarks_bar.show()
        
        # Show up to BOOKMARKS_BAR_MAX_VISIBLE - 1 buttons (reserve space for overflow)
        visible_count = min(len(bookmarks), BOOKMARKS_BAR_MAX_VISIBLE - 1)
        
        for i, bm in enumerate(bookmarks[:visible_count]):
            title = bm.get("title", "Bookmark")
            url = bm.get("url", "#")
            
            btn = Gtk.Button()
            btn.set_tooltip_text(title)
            
            # Try to show title, truncated
            label = Gtk.Label(label=title[:20] + "..." if len(title) > 20 else title)
            label.set_ellipsize(Pango.EllipsizeMode.END)
            label.set_xalign(0)
            btn.add(label)
            
            # Left-click: open in current tab
            btn.connect("clicked", lambda b, u=url: self._navigate_current_tab(u))
            
            # Middle-click / Ctrl+click: open in new tab
            btn.connect("button-press-event", self._on_bookmark_btn_press, url)
            
            # Right-click menu
            btn.connect("button-press-event", self._on_bookmark_btn_right_click, url, title)
            
            self.bookmarks_bar.pack_start(btn, False, False, 0)
        
        # Show overflow if more bookmarks
        if len(bookmarks) > visible_count:
            self.bookmarks_overflow_btn.show()
        else:
            self.bookmarks_overflow_btn.hide()
        
        self.bookmarks_bar.show_all()

    def _on_bookmark_btn_press(self, btn, event, url):
        """Handle middle-click and Ctrl+click on bookmark button."""
        # Middle-click (button 2) or Ctrl+click (button 1 with Ctrl)
        if event.button == 2 or (event.button == 1 and event.state & Gdk.ModifierType.CONTROL_MASK):
            self.create_tab(url=url, focus=True)
            return True
        return False

    def _on_bookmark_btn_right_click(self, btn, event, url, title):
        """Handle right-click on bookmark button."""
        if event.button != 3:  # Right-click
            return False
        
        menu = Gtk.Menu()
        
        # Open in new tab
        new_tab_item = Gtk.MenuItem(label="Mở trong tab mới")
        new_tab_item.connect("activate", lambda i: self.create_tab(url=url, focus=True))
        menu.append(new_tab_item)
        
        # Remove bookmark
        remove_item = Gtk.MenuItem(label="Xoá dấu trang")
        remove_item.connect("activate", lambda i: (remove_bookmark(url), self._refresh_bookmarks_bar()))
        menu.append(remove_item)
        
        menu.show_all()
        menu.popup_at_widget(btn, Gdk.Gravity.NORTH_WEST, Gdk.Gravity.SOUTH_WEST, None)
        return True

    def _on_bookmarks_overflow(self, btn):
        """Handle overflow menu button."""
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
        """Ctrl+D: toggle bookmark."""
        if self.current_tab_idx < 0 or self.current_tab_idx >= len(self.tabs):
            return False
        
        webview, _, _, _, _, _ = self.tabs[self.current_tab_idx]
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
        """Ctrl+H: open history dialog."""
        self._show_history_dialog()
        return True

    def _show_history_dialog(self):
        """Show history dialog."""
        dialog = Gtk.Dialog(
            title="Lịch sử duyệt web",
            transient_for=self,
            flags=Gtk.DialogFlags.MODAL,
            buttons=None
        )
        dialog.set_default_size(600, 400)
        
        # Search entry
        search_entry = Gtk.Entry()
        search_entry.set_placeholder_text("Tìm kiếm lịch sử...")
        search_entry.set_margin_start(8)
        search_entry.set_margin_end(8)
        search_entry.set_margin_top(8)
        search_entry.set_margin_bottom(4)
        
        # List store
        list_store = Gtk.ListStore(str, str, str)  # title, url, time
        
        # Tree view
        tree_view = Gtk.TreeView(model=list_store)
        tree_view.set_headers_visible(True)
        
        # Title column
        title_renderer = Gtk.CellRendererText()
        title_column = Gtk.TreeViewColumn("Tiêu đề", title_renderer, text=0)
        title_column.set_expand(True)
        title_column.set_resizable(True)
        tree_view.append_column(title_column)
        
        # URL column
        url_renderer = Gtk.CellRendererText()
        url_column = Gtk.TreeViewColumn("Địa chỉ", url_renderer, text=1)
        url_column.set_expand(True)
        url_column.set_resizable(True)
        tree_view.append_column(url_column)
        
        # Time column
        time_renderer = Gtk.CellRendererText()
        time_column = Gtk.TreeViewColumn("Thời gian", time_renderer, text=2)
        time_column.set_resizable(True)
        tree_view.append_column(time_column)
        
        # Scroll window
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scroll.add(tree_view)
        
        # Buttons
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
        
        # Pack
        content = dialog.get_content_area()
        content.pack_start(search_entry, False, False, 0)
        content.pack_start(scroll, True, True, 0)
        content.pack_start(button_box, False, False, 0)
        
        # Double-click to open
        tree_view.connect("row-activated", lambda v, path, col: self._history_open_current(tree_view, list_store))
        
        # Enter to open
        tree_view.connect("key-press-event", self._on_history_key_press, tree_view, list_store)
        
        # Search filter
        search_entry.connect("changed", self._on_history_search_changed, list_store)
        
        # Load initial history
        self._populate_history_list(list_store)
        
        dialog.show_all()
        search_entry.grab_focus()

    def _populate_history_list(self, list_store):
        """Populate history list store."""
        list_store.clear()
        history = load_history()
        for entry in history:
            title = entry.get("title", "")
            url = entry.get("url", "")
            visited_at = entry.get("visited_at", "")
            # Format time
            try:
                dt = datetime.fromisoformat(visited_at)
                time_str = dt.strftime("%Y-%m-%d %H:%M")
            except:
                time_str = visited_at
            list_store.append([title, url, time_str])

    def _on_history_key_press(self, widget, event, tree_view, list_store):
        """Handle key press in history list."""
        if event.keyval == Gdk.KEY_Return or event.keyval == Gdk.KEY_KP_Enter:
            self._history_open_current(tree_view, list_store)
            return True
        if event.keyval == Gdk.KEY_Escape:
            widget.get_toplevel().destroy()
            return True
        return False

    def _on_history_search_changed(self, entry, list_store):
        """Handle search entry change."""
        query = entry.get_text()
        self._populate_history_list(list_store)
        if query:
            query_lower = query.lower()
            # Filter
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
        """Open selected history entry in current tab."""
        selection = tree_view.get_selection()
        model, iter = selection.get_selected()
        if iter:
            url = model.get_value(iter, 1)
            self._navigate_current_tab(url)
            tree_view.get_toplevel().destroy()

    def _history_open_new_tab(self, tree_view):
        """Open selected history entry in new tab."""
        selection = tree_view.get_selection()
        model, iter = selection.get_selected()
        if iter:
            url = model.get_value(iter, 1)
            self.create_tab(url=url, focus=True)

    def _history_delete_selected(self, tree_view, list_store):
        """Delete selected history entry."""
        selection = tree_view.get_selection()
        model, iter = selection.get_selected()
        if iter:
            url = model.get_value(iter, 1)
            # Remove from file
            history = load_history()
            history = [h for h in history if h.get("url") != url]
            save_history(history)
            # Remove from list
            list_store.remove(iter)

    def _history_clear_all(self, dialog):
        """Clear all history with confirmation."""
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
    # EVENT HANDLERS - WEBVIEW
    # -------------------------------------------------------------------------

    def _on_title_changed(self, webview, param):
        """Page title changed (notify::title)."""
        title = webview.get_title()
        for i, (wv, _, _, _, title_label, _) in enumerate(self.tabs):
            if wv == webview:
                title_label.set_text(title or "Tab mới")
                break

    def _on_favicon_changed(self, webview, favicon):
        """Favicon changed."""
        for i, (wv, label_box, _, favicon_img, _, _) in enumerate(self.tabs):
            if wv == webview:
                if favicon:
                    # Load favicon from pixbuf
                    favicon_img.set_from_pixbuf(favicon)
                else:
                    favicon_img.set_from_icon_name("text-html", Gtk.IconSize.MENU)
                break

    def _on_load_changed(self, webview, event):
        """Load status changed (normal tabs)."""
        if event == WebKit2.LoadEvent.FINISHED:
            self.progress_bar.set_fraction(1.0)
            self.progress_bar.hide()
            self._update_current_tab()
            self._save_session()
            
            # Record history
            uri = webview.get_uri()
            title = webview.get_title() or uri
            add_history_entry(title, uri)
        elif event == WebKit2.LoadEvent.STARTED:
            self.progress_bar.show()
            self.progress_bar.set_fraction(0.0)

    def _on_load_changed_private(self, webview, event):
        """Load status changed (private tabs)."""
        if event == WebKit2.LoadEvent.FINISHED:
            self.progress_bar.set_fraction(1.0)
            self.progress_bar.hide()
            self._update_current_tab()
            # Private tabs: do NOT save session, do NOT record history
            # Reset idle timer on navigation
            tab_idx = self.notebook.page_num(webview)
            self._reset_idle_timer(tab_idx)
        elif event == WebKit2.LoadEvent.STARTED:
            self.progress_bar.show()
            self.progress_bar.set_fraction(0.0)

    def _on_uri_changed(self, webview, param):
        """URI changed (notify::uri)."""
        uri = webview.get_uri()
        if self.current_tab_idx >= 0:
            wv, _, _, _, _, _ = self.tabs[self.current_tab_idx]
            if wv == webview:
                if uri and not uri.startswith("about:"):
                    self.address_entry.set_text(uri)
                self._update_bookmark_star_state(uri)
                self._save_session()

    def _on_load_progress(self, webview, param):
        """Load progress changed."""
        progress = webview.get_estimated_load_progress()
        self.progress_bar.set_fraction(progress)
        if progress < 1.0:
            self.progress_bar.show()

    def _on_can_go_back(self, webview, param):
        """Can go back changed."""
        if self.current_tab_idx >= 0:
            wv, _, _, _, _, _ = self.tabs[self.current_tab_idx]
            if wv == webview:
                self.back_btn.set_sensitive(webview.can_go_back())

    def _on_can_go_forward(self, webview, param):
        """Can go forward changed."""
        if self.current_tab_idx >= 0:
            wv, _, _, _, _, _ = self.tabs[self.current_tab_idx]
            if wv == webview:
                self.forward_btn.set_sensitive(webview.can_go_forward())

    def _on_load_failed(self, webview, event, uri, error):
        """Load failed."""
        self.status_label.set_text(f"Lỗi: {error.message}")
        # Show error in page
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
        """TLS certificate error."""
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
            # User chose to continue - accept certificate temporarily
            webview.load_uri(uri)
        else:
            self.status_label.set_text("Đã dừng do lỗi chứng chỉ")

    def _on_authenticate(self, webview, auth):
        """Authentication request."""
        # For now, just cancel auth requests
        return False

    def _on_insecure_content(self, webview, event):
        """Insecure content detected."""
        if event == WebKit2.InsecureContentEvent.MIXED_CONTENT:
            self.status_label.set_text("Trang này có nội dung không an toàn")
        elif event == WebKit2.InsecureContentEvent.MIXED_CONTENT_FORMS:
            self.status_label.set_text("Biểu mẫu không an toàn được phát hiện")

    def _on_decide_policy(self, webview, decision, decision_type):
        """Policy decision."""
        if decision_type == WebKit2.PolicyDecisionType.NAVIGATION_ACTION:
            # Reset idle timer on navigation
            tab_idx = self.notebook.page_num(webview)
            self._reset_idle_timer(tab_idx)
            # Handle navigation
            pass
        elif decision_type == WebKit2.PolicyDecisionType.NEW_WINDOW_ACTION:
            # New window request - open as tab instead
            nav_decision = decision
            uri = nav_decision.get_request().get_uri()
            if uri:
                self.create_tab(url=uri, focus=True)
            decision.ignore()
            return True
        return False

    def _on_webview_create(self, webview, nav_action):
        """Create new WebView for target=_blank."""
        uri = nav_action.get_request().get_uri()
        new_idx = self.create_tab(url=uri, focus=True)
        return self.tabs[new_idx][0]

    def _on_permission_request(self, webview, permission):
        """Permission request (geolocation, notifications, camera/mic)."""
        # Deny by default
        permission.deny()

        perm_type = type(permission).__name__
        self.status_label.set_text(f"Đã từ chối yêu cầu: {perm_type}")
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
    # FIND IN PAGE
    # -------------------------------------------------------------------------

    def _show_find_bar(self):
        """Show find bar."""
        if self.find_bar:
            self.find_bar.show()
            self.find_bar.entry.grab_focus()
            return

        if self.current_tab_idx < 0:
            return

        webview = self.tabs[self.current_tab_idx][0]
        find_controller = webview.get_find_controller()

        # Create find bar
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

        # Insert find bar before status bar
        main_box = self.get_child()
        children = main_box.get_children()
        # Find status bar and inserts before it
        for i, child in enumerate(children):
            if isinstance(child, Gtk.Box) and child.get_orientation() == Gtk.Orientation.HORIZONTAL:
                # Check if it's the status bar by looking for status_label
                for c in child.get_children():
                    if c == self.status_label:
                        main_box.insert(find_bar, i)
                        break
                break

        find_bar.show_all()
        entry.grab_focus()

        # Connect Enter to search
        def on_find_activate(e):
            text = e.get_text()
            if text:
                find_controller.search(text, WebKit2.FindOptions.CASE_INSENSITIVE, 10)
        entry.connect("activate", on_find_activate)

        self.find_bar = find_bar
        self.find_bar.entry = entry

    def _hide_find_bar(self):
        """Hide find bar."""
        if self.find_bar:
            self.find_bar.hide()
            self.find_bar = None

    # -------------------------------------------------------------------------
    # DOWNLOADS
    # -------------------------------------------------------------------------

    def _setup_downloads(self):
        """Setup download handling."""
        DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)

        # Connect to download signal on web context
        self.web_context.connect("download-started", self._on_download_started)

    def _on_download_started(self, context, download):
        """Download started."""
        download.connect("response", self._on_download_response)
        download.connect("failed", self._on_download_failed)
        download.connect("finished", self._on_download_finished)

        # Set destination
        suggested = download.get_suggested_filename() or "download"
        dest_path = self._get_unique_download_path(suggested)
        download.set_destination(dest_path.as_uri())

        self.status_label.set_text(f"Đang tải xuống: {suggested}")

    def _get_unique_download_path(self, filename: str) -> Path:
        """Get unique download path, appending counter if exists."""
        dest = DOWNLOAD_DIR / filename
        if not dest.exists():
            return dest

        # Append counter
        name = dest.stem
        suffix = dest.suffix
        counter = 1
        while True:
            new_dest = DOWNLOAD_DIR / f"{name}_{counter}{suffix}"
            if not new_dest.exists():
                return new_dest
            counter += 1

    def _on_download_response(self, download, response):
        """Download response."""
        pass

    def _on_download_failed(self, download, error):
        """Download failed."""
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

    def _on_download_finished(self, download):
        """Download finished."""
        dest = download.get_destination()
        filename = Path(dest).name
        self.status_label.set_text(f"Đã tải xuống: {filename}")

    # -------------------------------------------------------------------------
    # SESSION RESTORE
    # -------------------------------------------------------------------------

    def _save_session(self):
        """Save open tab URLs to JSON file. Private tabs are NOT saved."""
        urls = []
        for webview, _, _, _, _, private_metadata in self.tabs:
            # Skip private tabs
            if private_metadata is not None:
                continue
            uri = webview.get_uri()
            if uri and not uri.startswith("about:"):
                urls.append(uri)

        if urls:
            SESSION_FILE.parent.mkdir(parents=True, exist_ok=True)
            with open(SESSION_FILE, "w") as f:
                json.dump(urls, f)

    def _restore_or_open_tabs(self):
        """Restore tabs from session or open initial tabs."""
        # Setup downloads
        self._setup_downloads()

        # Check for command-line URLs
        if self.urls_to_restore:
            for url in self.urls_to_restore:
                self.create_tab(url=url, focus=False)
            if self.tabs:
                self.notebook.set_current_page(0)
            return

        # Check for saved session
        if not self.no_restore and SESSION_FILE.exists():
            try:
                with open(SESSION_FILE, "r") as f:
                    urls = json.load(f)
                for url in urls:
                    self.create_tab(url=url, focus=False)
                if self.tabs:
                    self.notebook.set_current_page(0)
                return
            except (json.JSONDecodeError, IOError):
                pass

        # Open home tab
        self.create_tab(focus=True)

    def _on_destroy(self, widget):
        """Window destroyed."""
        self._save_session()
        Gtk.main_quit()

    def _on_delete_event(self, widget, event):
        """Window delete event."""
        self._save_session()
        return False


# ============================================================================
# URL NORMALIZATION
# ============================================================================

def normalize_url(text: str) -> str:
    """
    Normalize user input to a URL.
    - If it looks like a URL, return it with https:// if missing scheme (http for localhost/IP).
    - Otherwise, return a Google search URL.
    """
    text = text.strip()
    if not text:
        return None
    
    # Check if it's a search phrase (no dots, no scheme, spaces)
    # localhost:port must be checked before scheme parsing:
    # urlparse reads "localhost" in "localhost:8765" as a scheme.
    _host = text.split("/")[0].split(":")[0].lower()
    if _host == "localhost":
        return f"http://{text}"
    parsed = urlparse(text)
    if parsed.scheme in ("http", "https", "file", "about"):
        return text
    
    # If it contains spaces and no dots, treat as search
    if ' ' in text and '.' not in text:
        return f"https://www.google.com/search?q={quote(text)}"
    
    # localhost / IP with optional port stays http (local dev servers)
    host = text.split("/")[0].split(":")[0].lower()
    if host == "localhost" or all(part.isdigit() for part in host.split(".")):
        return f"http://{text}"
    # If it looks like a domain (contains dot, no spaces): https by default
    if '.' in text and ' ' not in text:
        return f"https://{text}"
    
    # Otherwise, treat as search
    return f"https://www.google.com/search?q={quote(text)}"


# ============================================================================
# HOME PAGE HTML (fallback, not used anymore)
# ============================================================================

HOME_PAGE_HTML = """
<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Trang chủ KBrowser</title>
<style>
* { margin: 0; padding: 0; box-sizing: border-box; }
body {
    font-family: system-ui, -apple-system, sans-serif;
    background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
    min-height: 100vh;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    padding: 20px;
}
.container {
    background: white;
    border-radius: 16px;
    padding: 40px;
    box-shadow: 0 10px 40px rgba(0,0,0,0.2);
    text-align: center;
    max-width: 500px;
    width: 100%;
}
h1 {
    font-size: 2.5rem;
    color: #333;
    margin-bottom: 8px;
}
.subtitle {
    color: #666;
    margin-bottom: 30px;
    font-size: 1rem;
}
.search-box {
    display: flex;
    gap: 10px;
    margin-bottom: 30px;
}
.search-box input {
    flex: 1;
    padding: 12px 16px;
    border: 2px solid #e0e0e0;
    border-radius: 8px;
    font-size: 1rem;
    outline: none;
    transition: border-color 0.2s;
}
.search-box input:focus {
    border-color: #667eea;
}
.search-box button {
    padding: 12px 24px;
    background: #667eea;
    color: white;
    border: none;
    border-radius: 8px;
    font-size: 1rem;
    cursor: pointer;
    transition: background 0.2s;
}
.search-box button:hover {
    background: #5a6fd6;
}
.shortcuts {
    display: grid;
    grid-template-columns: repeat(3, 1fr);
    gap: 15px;
}
.shortcut {
    display: flex;
    flex-direction: column;
    align-items: center;
    padding: 15px;
    border-radius: 8px;
    background: #f5f5f5;
    text-decoration: none;
    color: #333;
    transition: background 0.2s;
}
.shortcut:hover {
    background: #e8e8e8;
}
.shortcut-icon {
    font-size: 1.5rem;
    margin-bottom: 5px;
}
.shortcut-label {
    font-size: 0.85rem;
}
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
        <a class="shortcut" href="https://reddit.com">
            <span class="shortcut-icon">💬</span>
            <span class="shortcut-label">Reddit</span>
        </a>
        <a class="shortcut" href="https://en.wikipedia.org">
            <span class="shortcut-icon">📖</span>
            <span class="shortcut-label">Wikipedia</span>
        </a>
        <a class="shortcut" href="https://news.ycombinator.com">
            <span class="shortcut-icon">📰</span>
            <span class="shortcut-label">Hacker News</span>
        </a>
    </div>
</div>
<script>
function doSearch(e) {
    e.preventDefault();
    var q = document.getElementById('searchInput').value.trim();
    if (q) {
        window.location.href = 'https://www.google.com/search?q=' + encodeURIComponent(q);
    }
    return false;
}
</script>
</body>
</html>
"""


# ============================================================================
# MAIN ENTRY POINT
# ============================================================================

def print_versions():
    """Print version information."""
    import gi
    print(f"Python: {sys.version.split()[0]}")
    print(f"PyGObject: {gi.__version__}")
    print(f"GTK: {Gtk.MAJOR_VERSION}.{Gtk.MINOR_VERSION}.{Gtk.MICRO_VERSION}")
    print(f"WebKit2: {WebKit2.MAJOR_VERSION}.{WebKit2.MINOR_VERSION}.{WebKit2.MICRO_VERSION}")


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

    # Create and run browser
    browser = KBrowser(urls=args.urls, no_restore=args.no_restore)
    browser.show()
    Gtk.main()


if __name__ == "__main__":
    main()
