#!/usr/bin/env python3
"""
Headless tests for background tab suspension decision logic and lazy restore plan.
Run with: python3 test_suspension.py
"""

import os
import kbrowser


def test_should_suspend_basic():
    now = 1000.0
    # Not viewed for exactly the timeout -> suspend
    assert kbrowser.should_suspend_tab(
        suspended=False, is_current=False, is_private=False, is_home=False,
        playing_audio=False, last_viewed=now - 300, now=now, suspend_after=300
    ) is True
    # Not viewed long enough -> keep
    assert kbrowser.should_suspend_tab(
        suspended=False, is_current=False, is_private=False, is_home=False,
        playing_audio=False, last_viewed=now - 299, now=now, suspend_after=300
    ) is False


def test_should_suspend_exceptions():
    now = 1000.0
    base = dict(
        suspended=False, is_current=False, is_private=False, is_home=False,
        playing_audio=False, last_viewed=0.0, now=now, suspend_after=300
    )
    # Current tab is never suspended
    assert kbrowser.should_suspend_tab(**{**base, "is_current": True}) is False
    # Private tabs are never suspended
    assert kbrowser.should_suspend_tab(**{**base, "is_private": True}) is False
    # Home tabs are never suspended
    assert kbrowser.should_suspend_tab(**{**base, "is_home": True}) is False
    # Tab playing audio is never suspended
    assert kbrowser.should_suspend_tab(**{**base, "playing_audio": True}) is False
    # Already-suspended tab stays as-is
    assert kbrowser.should_suspend_tab(**{**base, "suspended": True}) is False
    # Unknown last_viewed timestamp -> keep
    assert kbrowser.should_suspend_tab(**{**base, "last_viewed": None}) is False


def test_resolve_suspend_seconds():
    assert kbrowser.resolve_suspend_after_seconds(None) == float(kbrowser.SUSPEND_AFTER_SECONDS)
    assert kbrowser.resolve_suspend_after_seconds("") == float(kbrowser.SUSPEND_AFTER_SECONDS)
    assert kbrowser.resolve_suspend_after_seconds("12.5") == 12.5
    # Invalid / non-positive values fall back to default
    assert kbrowser.resolve_suspend_after_seconds("abc") == float(kbrowser.SUSPEND_AFTER_SECONDS)
    assert kbrowser.resolve_suspend_after_seconds("0") == float(kbrowser.SUSPEND_AFTER_SECONDS)
    assert kbrowser.resolve_suspend_after_seconds("-5") == float(kbrowser.SUSPEND_AFTER_SECONDS)
    # Environment variable is read when no explicit value is passed
    old = os.environ.get("KBROWSER_SUSPEND_SECONDS")
    try:
        os.environ["KBROWSER_SUSPEND_SECONDS"] = "7"
        assert kbrowser.resolve_suspend_after_seconds() == 7.0
    finally:
        if old is None:
            os.environ.pop("KBROWSER_SUSPEND_SECONDS", None)
        else:
            os.environ["KBROWSER_SUSPEND_SECONDS"] = old


def test_parse_suspend_minutes():
    # Valid choices pass through
    for minutes in kbrowser.SUSPEND_MINUTES_CHOICES:
        assert kbrowser.parse_suspend_minutes(minutes) == minutes
        assert kbrowser.parse_suspend_minutes(str(minutes)) == minutes
    # Default when missing / invalid
    assert kbrowser.parse_suspend_minutes(None) == kbrowser.DEFAULT_SUSPEND_MINUTES
    assert kbrowser.parse_suspend_minutes("") == kbrowser.DEFAULT_SUSPEND_MINUTES
    assert kbrowser.parse_suspend_minutes("abc") == kbrowser.DEFAULT_SUSPEND_MINUTES
    assert kbrowser.parse_suspend_minutes("7") == kbrowser.DEFAULT_SUSPEND_MINUTES  # not a choice
    assert kbrowser.parse_suspend_minutes("-1") == kbrowser.DEFAULT_SUSPEND_MINUTES
    assert kbrowser.parse_suspend_minutes("3.5") == kbrowser.DEFAULT_SUSPEND_MINUTES
    # Explicit default override
    assert kbrowser.parse_suspend_minutes("99", default=15) == 15


def test_suspend_off_disables_auto():
    # Everything says "suspend", but auto-suspension is switched off.
    assert kbrowser.should_suspend_tab(
        suspended=False, is_current=False, is_private=False, is_home=False,
        playing_audio=False, last_viewed=0.0, now=1000.0, suspend_after=300,
        auto_enabled=False
    ) is False
    # With auto-suspension on, the same inputs do suspend.
    assert kbrowser.should_suspend_tab(
        suspended=False, is_current=False, is_private=False, is_home=False,
        playing_audio=False, last_viewed=0.0, now=1000.0, suspend_after=300,
        auto_enabled=True
    ) is True


def test_manual_suspend_eligibility():
    # Eligible: a normal background tab.
    assert kbrowser.is_manual_suspend_eligible(
        suspended=False, is_current=False, is_private=False,
        is_home=False, playing_audio=False
    ) is True
    # Never eligible: already suspended, current, private, home, or playing audio.
    assert kbrowser.is_manual_suspend_eligible(
        suspended=True, is_current=False, is_private=False,
        is_home=False, playing_audio=False
    ) is False
    assert kbrowser.is_manual_suspend_eligible(
        suspended=False, is_current=True, is_private=False,
        is_home=False, playing_audio=False
    ) is False
    assert kbrowser.is_manual_suspend_eligible(
        suspended=False, is_current=False, is_private=True,
        is_home=False, playing_audio=False
    ) is False
    assert kbrowser.is_manual_suspend_eligible(
        suspended=False, is_current=False, is_private=False,
        is_home=True, playing_audio=False
    ) is False
    assert kbrowser.is_manual_suspend_eligible(
        suspended=False, is_current=False, is_private=False,
        is_home=False, playing_audio=True
    ) is False


def test_restore_plan_lazy():
    urls = ["https://a.example", "https://b.example", "https://c.example"]
    plan = kbrowser.build_restore_plan(urls)
    assert plan == [
        ("https://a.example", False),
        ("https://b.example", True),
        ("https://c.example", True),
    ]
    assert kbrowser.build_restore_plan([]) == []
    assert kbrowser.build_restore_plan(["https://only.example"]) == [
        ("https://only.example", False)
    ]


def test_trim_cache_directory():
    import tempfile, shutil, time
    from pathlib import Path
    tmp = Path(tempfile.mkdtemp(prefix="kbrowser_cache_test_"))
    try:
        (tmp / "old.bin").write_bytes(b"a" * 60)
        (tmp / "new.bin").write_bytes(b"b" * 60)
        os.utime(tmp / "old.bin", (1000, 1000))
        os.utime(tmp / "new.bin", (2000, 2000))
        freed = kbrowser.trim_cache_directory(tmp, max_bytes=80)
        assert freed == 60
        assert not (tmp / "old.bin").exists()
        assert (tmp / "new.bin").exists()
        assert kbrowser.trim_cache_directory(tmp, max_bytes=1000) == 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            print(f"RUN {name}")
            fn()
    print("All suspension tests passed.")


if __name__ == "__main__":
    main()
