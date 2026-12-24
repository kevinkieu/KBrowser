#!/usr/bin/env python3
"""
Test filters.json validity and coverage.
Headless, stdlib only.
"""

import json
import re
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent
FILTERS_JSON = PROJECT_ROOT / "filters.json"
FILTERS_JSON_GZ = PROJECT_ROOT / "filters.json.gz"


def load_filters():
    """Load filters.json or filters.json.gz."""
    import gzip as gzip_module
    
    if FILTERS_JSON.exists():
        try:
            with open(FILTERS_JSON, "r", encoding="utf-8") as f:
                content = f.read()
                data = json.loads(content)
                if isinstance(data, dict) and "_gzip" in data:
                    # Load .gz instead
                    with gzip_module.open(FILTERS_JSON_GZ, "rt", encoding="utf-8") as f:
                        return json.load(f)
                return data
        except (json.JSONDecodeError, IOError) as e:
            print(f"Could not load filters.json: {e}", file=sys.stderr)
            return None
    elif FILTERS_JSON_GZ.exists():
        try:
            with gzip_module.open(FILTERS_JSON_GZ, "rt", encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, IOError, gzip_module.BadGzipFile) as e:
            print(f"Could not load filters.json.gz: {e}", file=sys.stderr)
            return None
    else:
        print("No filters.json or filters.json.gz found", file=sys.stderr)
        return None


def test_parses():
    """Test: filters.json parses as valid JSON list."""
    rules = load_filters()
    assert rules is not None, "filters.json failed to load"
    assert isinstance(rules, list), "filters.json root must be a list"
    print("✓ filters.json parses as valid JSON list")
    return rules


def test_rule_count(rules):
    """Test: rule count in expected range."""
    count = len(rules)
    # EasyList-based should have at least 1000 rules
    # But capped at compile limit
    assert count >= 100, f"Rule count ({count}) too low, expected >= 100"
    assert count <= 100000, f"Rule count ({count}) too high, expected <= 100000"
    print(f"✓ Rule count: {count} (in expected range 100-100000)")


def test_doubleclick_blocked(rules):
    """Test: doubleclick.net blocked."""
    found = False
    for rule in rules:
        url_filter = rule.get("trigger", {}).get("url-filter", "")
        if "doubleclick" in url_filter.lower():
            found = True
            break
    assert found, "No rule blocking doubleclick.net found"
    print("✓ doubleclick.net blocked")


def test_googlesyndication_blocked(rules):
    """Test: googlesyndication.com blocked."""
    found = False
    for rule in rules:
        url_filter = rule.get("trigger", {}).get("url-filter", "")
        if "googlesyndication" in url_filter.lower():
            found = True
            break
    assert found, "No rule blocking googlesyndication.com found"
    print("✓ googlesyndication.com blocked")


def test_youtube_not_blocked(rules):
    """Test: youtube.com watch not blocked."""
    for rule in rules:
        url_filter = rule.get("trigger", {}).get("url-filter", "")
        # Check if any rule would block youtube.com
        if re.search(r'youtube\.com[:/\\]', url_filter):
            # Exception: YouTube ad path rules are OK
            if "/pagead" in url_filter or "/ptracking" in url_filter or "/api/stats/ads" in url_filter:
                continue
            assert False, f"Rule blocks youtube.com: {url_filter}"
    print("✓ youtube.com not blocked (except ad paths)")


def test_googlevideo_not_blocked(rules):
    """Test: googlevideo.com not blocked."""
    for rule in rules:
        url_filter = rule.get("trigger", {}).get("url-filter", "")
        if re.search(r'googlevideo\.com[:/\\]', url_filter):
            assert False, f"Rule blocks googlevideo.com: {url_filter}"
    print("✓ googlevideo.com not blocked")


def test_github_not_blocked(rules):
    """Test: github.com not blocked."""
    for rule in rules:
        url_filter = rule.get("trigger", {}).get("url-filter", "")
        if re.search(r'github\.com[:/\\]', url_filter):
            assert False, f"Rule blocks github.com: {url_filter}"
    print("✓ github.com not blocked")


def test_youtube_pagead_rule(rules):
    """Test: YouTube pagead rule present."""
    found = False
    for rule in rules:
        url_filter = rule.get("trigger", {}).get("url-filter", "")
        if "youtube" in url_filter.lower() and "pagead" in url_filter.lower():
            found = True
            break
    assert found, "No YouTube pagead rule found"
    print("✓ YouTube pagead rule present")


def test_rule_structure(rules):
    """Test: each rule has valid structure."""
    for i, rule in enumerate(rules):
        assert isinstance(rule, dict), f"Rule {i} must be dict"
        assert "trigger" in rule, f"Rule {i} missing trigger"
        assert "action" in rule, f"Rule {i} missing action"
        trigger = rule["trigger"]
        action = rule["action"]
        assert isinstance(trigger, dict), f"Rule {i} trigger must be dict"
        assert isinstance(action, dict), f"Rule {i} action must be dict"
        assert "type" in action, f"Rule {i} action missing type"
        assert action["type"] in ("block", "ignore-previous-rules", "css-display-none"), \
            f"Rule {i} invalid action type: {action['type']}"
    print(f"✓ All {len(rules)} rules have valid structure")


def main():
    print("=" * 60)
    print("KBrowser Filter Tests")
    print("=" * 60)
    
    # Load and test
    rules = test_parses()
    test_rule_count(rules)
    test_doubleclick_blocked(rules)
    test_googlesyndication_blocked(rules)
    test_youtube_not_blocked(rules)
    test_googlevideo_not_blocked(rules)
    test_github_not_blocked(rules)
    test_youtube_pagead_rule(rules)
    test_rule_structure(rules)
    
    print("\n" + "=" * 60)
    print("All tests passed!")
    print("=" * 60)
    return 0


if __name__ == "__main__":
    sys.exit(main())
