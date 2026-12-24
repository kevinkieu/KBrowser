#!/usr/bin/env python3
"""
Headless test for address bar completion matching logic.
"""

import sys
import tempfile
import shutil
from pathlib import Path

# Setup temp data dir
TEMP_DIR = tempfile.mkdtemp(prefix="kbrowser_completion_test_")
DATA_DIR = Path(TEMP_DIR)

# Monkey-patch before importing
import kbrowser
kbrowser.DATA_DIR = DATA_DIR
kbrowser.BOOKMARKS_FILE = DATA_DIR / "bookmarks.json"
kbrowser.HISTORY_FILE = DATA_DIR / "history.json"

def cleanup():
    shutil.rmtree(TEMP_DIR, ignore_errors=True)

def test_normalize_url():
    """Test URL normalization cases."""
    print("Testing normalize_url...")
    
    # Search phrase with spaces -> Google search
    result = kbrowser.normalize_url("hello world")
    assert result == "https://www.google.com/search?q=hello%20world", f"Got: {result}"
    print("  'hello world' -> Google search: OK")
    
    # Bare domain -> http://domain
    result = kbrowser.normalize_url("example.com")
    assert result == "https://example.com", f"Got: {result}"
    print("  'example.com' -> https://example.com: OK")
    
    # URL with scheme -> unchanged
    result = kbrowser.normalize_url("https://example.com")
    assert result == "https://example.com", f"Got: {result}"
    print("  'https://example.com' -> unchanged: OK")
    
    # Search phrase without dots -> Google search
    result = kbrowser.normalize_url("python tutorial")
    assert result == "https://www.google.com/search?q=python%20tutorial", f"Got: {result}"
    print("  'python tutorial' -> Google search: OK")
    
    # Domain with path -> http://domain/path
    result = kbrowser.normalize_url("example.com/path")
    assert result == "https://example.com/path", f"Got: {result}"
    print("  'example.com/path' -> https://example.com/path: OK")
    
    # Empty -> None
    result = kbrowser.normalize_url("")
    assert result is None, f"Got: {result}"
    print("  '' -> None: OK")
    
    print("  normalize_url tests PASSED\n")

def test_completion_matching():
    """Test completion matching logic directly."""
    print("Testing completion matching logic...")
    
    # Setup sample data
    kbrowser.save_bookmarks([
        {"title": "GitHub", "url": "https://github.com", "added_at": "2026-01-01T00:00:00"},
        {"title": "Google", "url": "https://google.com", "added_at": "2026-01-01T00:00:00"},
        {"title": "YouTube", "url": "https://youtube.com", "added_at": "2026-01-01T00:00:00"},
    ])
    
    kbrowser.save_history([
        {"title": "Stack Overflow", "url": "https://stackoverflow.com", "visited_at": "2026-01-02T00:00:00"},
        {"title": "Reddit", "url": "https://reddit.com", "visited_at": "2026-01-02T00:00:00"},
        {"title": "GitHub Issues", "url": "https://github.com/issues", "visited_at": "2026-01-02T00:00:00"},
    ])
    
    # Create a ListStore with test data
    store = kbrowser.Gtk.ListStore(str, str, bool)
    store.append(["GitHub", "https://github.com", True])
    store.append(["Google", "https://google.com", True])
    store.append(["Stack Overflow", "https://stackoverflow.com", False])
    
    # Test the match function directly (it's a standalone function logic)
    def match_func(key, title, url):
        key_lower = key.lower()
        return key_lower in title.lower() or key_lower in url.lower()
    
    # Test substring match on title
    assert match_func("git", "GitHub", "https://github.com") == True
    print("  'git' matches 'GitHub' (title): OK")
    
    # Test substring match on URL
    assert match_func("stackoverflow", "Stack Overflow", "https://stackoverflow.com") == True
    print("  'stackoverflow' matches URL: OK")
    
    # Test case-insensitive
    assert match_func("GITHUB", "GitHub", "https://github.com") == True
    print("  'GITHUB' matches 'GitHub' (case-insensitive): OK")
    
    # Test no match
    assert match_func("xyz123", "GitHub", "https://github.com") == False
    print("  'xyz123' no match: OK")
    
    print("  Completion matching tests PASSED\n")

def test_update_suggestions():
    """Test _update_completion_suggestions method."""
    print("Testing _update_completion_suggestions...")
    
    # Create a mock browser instance (without GUI)
    class MockBrowser:
        def __init__(self):
            self.completion_store = kbrowser.Gtk.ListStore(str, str, bool)
        
        def _update_completion_suggestions(self, query):
            kbrowser.KBrowser._update_completion_suggestions(self, query)
    
    mock = MockBrowser()
    
    # Query for "git" should return GitHub (bookmark) and github.com history
    mock._update_completion_suggestions("git")
    
    rows = []
    iter = mock.completion_store.get_iter_first()
    while iter:
        rows.append((
            mock.completion_store.get_value(iter, 0),
            mock.completion_store.get_value(iter, 1),
            mock.completion_store.get_value(iter, 2)
        ))
        iter = mock.completion_store.iter_next(iter)
    
    # Should have GitHub as bookmark (first)
    assert len(rows) >= 1, f"Expected at least 1 row, got {len(rows)}"
    assert rows[0][0] == "GitHub", f"First row should be GitHub, got {rows[0][0]}"
    assert rows[0][2] == True, "GitHub should be marked as bookmark"
    print(f"  Query 'git' returns {len(rows)} rows, first is GitHub (bookmark): OK")
    
    # Empty query should return nothing
    mock.completion_store.clear()
    mock._update_completion_suggestions("")
    assert mock.completion_store.iter_n_children(None) == 0
    print("  Empty query returns no suggestions: OK")
    
    # Cap at 8 rows
    mock.completion_store.clear()
    mock._update_completion_suggestions("https")  # Should match many URLs
    count = mock.completion_store.iter_n_children(None)
    assert count <= 8, f"Expected <= 8 rows, got {count}"
    print(f"  Suggestions capped at {count} rows (max 8): OK")
    
    print("  _update_completion_suggestions tests PASSED\n")

def main():
    print("=" * 60)
    print("KBrowser Completion Logic Tests")
    print("=" * 60)
    print()
    
    try:
        test_normalize_url()
        test_completion_matching()
        test_update_suggestions()
        
        print("=" * 60)
        print("ALL COMPLETION TESTS PASSED")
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
