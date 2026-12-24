#!/usr/bin/env python3
"""
Unit tests for downloads store and closed tabs stack logic.
Run with: python3 test_downloads.py
"""

import os
import sys
import json
import tempfile
import shutil
from pathlib import Path
from datetime import datetime

# Setup temp data dir
TEMP_DIR = tempfile.mkdtemp(prefix="kbrowser_downloads_test_")
DATA_DIR = Path(TEMP_DIR)

# Monkey-patch the module's DATA_DIR before importing
import kbrowser
kbrowser.DATA_DIR = DATA_DIR
kbrowser.BOOKMARKS_FILE = DATA_DIR / "bookmarks.json"
kbrowser.HISTORY_FILE = DATA_DIR / "history.json"
kbrowser.DOWNLOADS_FILE = DATA_DIR / "downloads.json"

def cleanup():
    """Remove temp dir."""
    shutil.rmtree(TEMP_DIR, ignore_errors=True)

def test_downloads_add_clear():
    """Test add/clear download records."""
    print("Testing downloads add/clear...")
    
    # Start fresh
    if kbrowser.DOWNLOADS_FILE.exists():
        kbrowser.DOWNLOADS_FILE.unlink()
    
    # Add download record
    entry = kbrowser.add_download_record(
        filename="test.pdf",
        path="/home/user/Downloads/test.pdf",
        source_url="https://example.com/test.pdf",
        size_bytes=1024,
        status="done"
    )
    assert entry["filename"] == "test.pdf"
    assert entry["path"] == "/home/user/Downloads/test.pdf"
    assert entry["source_url"] == "https://example.com/test.pdf"
    assert entry["size_bytes"] == 1024
    assert entry["status"] == "done"
    assert "finished_at" in entry
    print(f"  Added: {entry}")
    
    # Add failure record
    entry2 = kbrowser.add_download_record(
        filename="failed.zip",
        path="/home/user/Downloads/failed.zip",
        source_url="https://example.com/failed.zip",
        size_bytes=None,
        status="failed"
    )
    assert entry2["status"] == "failed"
    print("  Added failure record: OK")
    
    # Load and verify order (newest first)
    downloads = kbrowser.load_downloads()
    assert len(downloads) == 2
    assert downloads[0]["filename"] == "failed.zip"  # Newest first
    assert downloads[1]["filename"] == "test.pdf"
    print("  Order (newest first): OK")
    
    # Clear
    kbrowser.clear_downloads()
    downloads = kbrowser.load_downloads()
    assert len(downloads) == 0
    print("  Clear: OK")
    
    print("  Downloads add/clear tests PASSED\n")

def test_downloads_cap():
    """Test downloads list cap at 100."""
    print("Testing downloads cap at 100...")
    
    kbrowser.DOWNLOADS_FILE.unlink()
    
    # Add 150 records
    for i in range(150):
        kbrowser.add_download_record(
            filename=f"file_{i}.pdf",
            path=f"/home/user/Downloads/file_{i}.pdf",
            source_url=f"https://example.com/file_{i}.pdf",
            size_bytes=i * 100,
            status="done"
        )
    
    downloads = kbrowser.load_downloads()
    assert len(downloads) == 100, f"Expected 100, got {len(downloads)}"
    
    # Newest should be first (file_149)
    assert downloads[0]["filename"] == "file_149.pdf"
    # Oldest in cap should be file_50
    assert downloads[99]["filename"] == "file_50.pdf"
    
    print(f"  Cap at 100: OK (got {len(downloads)} entries)")
    print("  Downloads cap tests PASSED\n")

def test_downloads_corrupt_file():
    """Test tolerance of corrupt downloads file."""
    print("Testing corrupt downloads file tolerance...")
    
    # Write corrupt JSON
    with open(kbrowser.DOWNLOADS_FILE, "w") as f:
        f.write("{ invalid json [[[")
    
    downloads = kbrowser.load_downloads()
    assert downloads == []
    print("  Corrupt file returns empty list: OK")
    
    # Write non-list JSON
    with open(kbrowser.DOWNLOADS_FILE, "w") as f:
        json.dump({"not": "a list"}, f)
    
    downloads = kbrowser.load_downloads()
    assert downloads == []
    print("  Non-list JSON returns empty list: OK")
    
    # Missing file
    kbrowser.DOWNLOADS_FILE.unlink()
    downloads = kbrowser.load_downloads()
    assert downloads == []
    print("  Missing file returns empty list: OK")
    
    print("  Corrupt file tests PASSED\n")

def test_downloads_remove():
    """Test remove download record by path."""
    print("Testing downloads remove...")
    
    if kbrowser.DOWNLOADS_FILE.exists():
        kbrowser.DOWNLOADS_FILE.unlink()
    
    kbrowser.add_download_record("a.pdf", "/path/a.pdf", "https://a.com", 100, "done")
    kbrowser.add_download_record("b.pdf", "/path/b.pdf", "https://b.com", 200, "done")
    kbrowser.add_download_record("c.pdf", "/path/c.pdf", "https://c.com", 300, "done")
    
    # Remove middle
    removed = kbrowser.remove_download_record("/path/b.pdf")
    assert removed == True
    
    downloads = kbrowser.load_downloads()
    assert len(downloads) == 2
    paths = [d["path"] for d in downloads]
    assert "/path/b.pdf" not in paths
    print("  Remove by path: OK")
    
    # Remove non-existent
    removed = kbrowser.remove_download_record("/path/nonexistent.pdf")
    assert removed == False
    print("  Remove non-existent returns False: OK")
    
    print("  Downloads remove tests PASSED\n")

def test_human_readable_size():
    """Test human readable size formatting."""
    print("Testing human_readable_size...")
    
    assert kbrowser.human_readable_size(None) == "Unknown"
    assert kbrowser.human_readable_size(500) == "500 B"
    assert kbrowser.human_readable_size(1536) == "1.5 KB"
    assert kbrowser.human_readable_size(1572864) == "1.5 MB"
    assert kbrowser.human_readable_size(1610612736) == "1.5 GB"
    print("  Size formatting: OK")
    
    print("  Human readable size tests PASSED\n")

def test_closed_tabs_stack():
    """Test closed tabs stack push/pop/cap."""
    print("Testing closed tabs stack...")
    
    # Create a mock browser to test stack
    class MockBrowser:
        def __init__(self):
            self._closed_tabs = []
        
        def _push_closed_tab(self, url, title):
            self._closed_tabs.append({"url": url, "title": title})
            if len(self._closed_tabs) > kbrowser.CLOSED_TABS_MAX:
                self._closed_tabs.pop(0)
        
        def _pop_closed_tab(self):
            if not self._closed_tabs:
                return None
            return self._closed_tabs.pop()
    
    mock = MockBrowser()
    
    # Push tabs
    mock._push_closed_tab("https://a.com", "Site A")
    mock._push_closed_tab("https://b.com", "Site B")
    mock._push_closed_tab("https://c.com", "Site C")
    
    # Pop (LIFO)
    closed = mock._pop_closed_tab()
    assert closed["url"] == "https://c.com"
    assert closed["title"] == "Site C"
    print("  Pop LIFO: OK")
    
    closed = mock._pop_closed_tab()
    assert closed["url"] == "https://b.com"
    print("  Second pop: OK")
    
    # Pop remaining
    closed = mock._pop_closed_tab()
    assert closed["url"] == "https://a.com"
    
    # Pop empty
    closed = mock._pop_closed_tab()
    assert closed is None
    print("  Pop empty returns None: OK")
    
    # Test cap
    mock2 = MockBrowser()
    for i in range(30):
        mock2._push_closed_tab(f"https://site{i}.com", f"Site {i}")
    
    assert len(mock2._closed_tabs) == kbrowser.CLOSED_TABS_MAX
    # Oldest should be removed, so first should be site_10
    assert mock2._closed_tabs[0]["url"] == "https://site10.com"
    # Newest should be last
    assert mock2._closed_tabs[19]["url"] == "https://site29.com"
    print(f"  Cap at {kbrowser.CLOSED_TABS_MAX}: OK")
    
    print("  Closed tabs stack tests PASSED\n")

def main():
    print("=" * 60)
    print("KBrowser Downloads & Closed Tabs Unit Tests")
    print("=" * 60)
    print()
    
    try:
        test_downloads_add_clear()
        test_downloads_cap()
        test_downloads_corrupt_file()
        test_downloads_remove()
        test_human_readable_size()
        test_closed_tabs_stack()
        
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
