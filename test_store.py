#!/usr/bin/env python3
"""
Unit tests for bookmarks and history store logic.
Run with: python3 test_store.py
"""

import os
import sys
import json
import tempfile
import shutil
from pathlib import Path
from datetime import datetime

# Setup temp data dir
TEMP_DIR = tempfile.mkdtemp(prefix="kbrowser_test_")
DATA_DIR = Path(TEMP_DIR)

# Monkey-patch the module's DATA_DIR before importing
import kbrowser
kbrowser.DATA_DIR = DATA_DIR
kbrowser.BOOKMARKS_FILE = DATA_DIR / "bookmarks.json"
kbrowser.HISTORY_FILE = DATA_DIR / "history.json"

def cleanup():
    """Remove temp dir."""
    shutil.rmtree(TEMP_DIR, ignore_errors=True)

def test_bookmarks_add_remove():
    """Test add/remove/toggle bookmark."""
    print("Testing bookmarks add/remove/toggle...")
    
    # Start fresh
    if kbrowser.BOOKMARKS_FILE.exists():
        kbrowser.BOOKMARKS_FILE.unlink()
    
    # Add bookmark
    bm = kbrowser.add_bookmark("Test Site", "https://example.com")
    assert bm["title"] == "Test Site"
    assert bm["url"] == "https://example.com"
    assert "added_at" in bm
    print(f"  Added: {bm}")
    
    # Check is_bookmarked
    assert kbrowser.is_bookmarked("https://example.com") == True
    assert kbrowser.is_bookmarked("https://other.com") == False
    print("  is_bookmarked: OK")
    
    # Add same URL again (should not duplicate)
    bm2 = kbrowser.add_bookmark("Other Title", "https://example.com")
    assert bm2["url"] == "https://example.com"
    bookmarks = kbrowser.load_bookmarks()
    assert len(bookmarks) == 1  # Still only one
    print("  No duplicate on re-add: OK")
    
    # Remove bookmark
    removed = kbrowser.remove_bookmark("https://example.com")
    assert removed == True
    assert kbrowser.is_bookmarked("https://example.com") == False
    print("  Removed: OK")
    
    # Remove non-existent
    removed = kbrowser.remove_bookmark("https://nonexistent.com")
    assert removed == False
    print("  Remove non-existent returns False: OK")
    
    print("  Bookmarks tests PASSED\n")

def test_bookmarks_corrupt_file():
    """Test tolerance of corrupt bookmarks file."""
    print("Testing corrupt bookmarks file tolerance...")
    
    # Write corrupt JSON
    with open(kbrowser.BOOKMARKS_FILE, "w") as f:
        f.write("{ invalid json [[[")
    
    # Should return empty list, not crash
    bookmarks = kbrowser.load_bookmarks()
    assert bookmarks == []
    print("  Corrupt file returns empty list: OK")
    
    # Write non-list JSON
    with open(kbrowser.BOOKMARKS_FILE, "w") as f:
        json.dump({"not": "a list"}, f)
    
    bookmarks = kbrowser.load_bookmarks()
    assert bookmarks == []
    print("  Non-list JSON returns empty list: OK")
    
    # Missing file
    kbrowser.BOOKMARKS_FILE.unlink()
    bookmarks = kbrowser.load_bookmarks()
    assert bookmarks == []
    print("  Missing file returns empty list: OK")
    
    print("  Corrupt file tests PASSED\n")

def test_history_add_dedupe_cap():
    """Test history add, consecutive dedupe, and cap."""
    print("Testing history add/dedupe/cap...")
    
    # Start fresh
    if kbrowser.HISTORY_FILE.exists():
        kbrowser.HISTORY_FILE.unlink()
    
    # Add entry
    kbrowser.add_history_entry("Example", "https://example.com")
    history = kbrowser.load_history()
    assert len(history) == 1
    assert history[0]["url"] == "https://example.com"
    assert history[0]["title"] == "Example"
    print("  Added entry: OK")
    
    # Add same URL again (consecutive duplicate - should update, not add)
    kbrowser.add_history_entry("Example Updated", "https://example.com")
    history = kbrowser.load_history()
    assert len(history) == 1
    assert history[0]["title"] == "Example Updated"
    print("  Consecutive dedupe: OK")
    
    # Add different URL
    kbrowser.add_history_entry("Other", "https://other.com")
    history = kbrowser.load_history()
    assert len(history) == 2
    assert history[0]["url"] == "https://other.com"  # Newest first
    assert history[1]["url"] == "https://example.com"
    print("  Different URL adds: OK")
    
    # Skip about:blank
    kbrowser.add_history_entry("Internal", "about:blank")
    history = kbrowser.load_history()
    assert len(history) == 2  # Still 2
    print("  about:blank skipped: OK")
    
    # Test cap (500 entries)
    print("  Testing cap at 500 entries...")
    kbrowser.HISTORY_FILE.unlink()
    for i in range(600):
        kbrowser.add_history_entry(f"Site {i}", f"https://site{i}.com")
    
    history = kbrowser.load_history()
    assert len(history) == 500
    # Last added should be first
    assert history[0]["url"] == "https://site599.com"
    print(f"  Cap at 500: OK (got {len(history)} entries)")
    
    print("  History tests PASSED\n")

def test_history_corrupt_file():
    """Test tolerance of corrupt history file."""
    print("Testing corrupt history file tolerance...")
    
    # Write corrupt JSON
    with open(kbrowser.HISTORY_FILE, "w") as f:
        f.write("not json at all")
    
    history = kbrowser.load_history()
    assert history == []
    print("  Corrupt file returns empty list: OK")
    
    # Missing file
    kbrowser.HISTORY_FILE.unlink()
    history = kbrowser.load_history()
    assert history == []
    print("  Missing file returns empty list: OK")
    
    print("  Corrupt history tests PASSED\n")

def test_history_search():
    """Test history search."""
    print("Testing history search...")
    
    # Start fresh
    if kbrowser.HISTORY_FILE.exists():
        kbrowser.HISTORY_FILE.unlink()
    kbrowser.add_history_entry("Google Search", "https://google.com")
    kbrowser.add_history_entry("GitHub", "https://github.com")
    kbrowser.add_history_entry("YouTube Videos", "https://youtube.com")
    
    # Search by title
    results = kbrowser.search_history("Google")
    assert len(results) == 1
    assert results[0]["url"] == "https://google.com"
    print("  Search by title: OK")
    
    # Search by URL
    results = kbrowser.search_history("github")
    assert len(results) == 1
    assert results[0]["url"] == "https://github.com"
    print("  Search by URL: OK")
    
    # Empty search returns all
    results = kbrowser.search_history("")
    assert len(results) == 3
    print("  Empty search returns all: OK")
    
    # No match
    results = kbrowser.search_history("nonexistent")
    assert len(results) == 0
    print("  No match returns empty: OK")
    
    print("  Search tests PASSED\n")

def test_history_clear():
    """Test clear history."""
    print("Testing clear history...")
    
    kbrowser.HISTORY_FILE.unlink()
    kbrowser.add_history_entry("Test", "https://test.com")
    
    assert len(kbrowser.load_history()) == 1
    
    kbrowser.clear_history()
    
    assert len(kbrowser.load_history()) == 0
    print("  Clear history: OK")
    
    print("  Clear tests PASSED\n")

def main():
    print("=" * 60)
    print("KBrowser Store Unit Tests")
    print("=" * 60)
    print()
    
    try:
        test_bookmarks_add_remove()
        test_bookmarks_corrupt_file()
        test_history_add_dedupe_cap()
        test_history_corrupt_file()
        test_history_search()
        test_history_clear()
        
        print("=" * 60)
        print("ALL TESTS PASSED")
        print("=" * 60)
        return 0
    except AssertionError as e:
        print(f"\nTEST FAILED: {e}")
        import traceback
        traceback.print_exc()
        return 1
    except Exception as e:
        print(f"\nERROR: {e}")
        import traceback
        traceback.print_exc()
        return 1
    finally:
        cleanup()

if __name__ == "__main__":
    sys.exit(main())
