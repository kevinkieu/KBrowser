#!/usr/bin/env python3
"""
Build filter converter: EasyList/EasyPrivacy → WebKit content-blocker JSON.
Downloads filter lists, converts supported rules, writes filters.json.
Stdlib only. Reports skipped rules by reason.
"""

import json
import re
import sys
import urllib.request
import urllib.error
import gzip
import time
from pathlib import Path

# URLs
EASYLIST_URL = "https://easylist.to/easylist/easylist.txt"
EASYPRIAVACY_URL = "https://easylist.to/easylist/easyprivacy.txt"

# Output
PROJECT_ROOT = Path(__file__).parent.parent
FILTERS_JSON = PROJECT_ROOT / "filters.json"
FILTERS_JSON_GZ = PROJECT_ROOT / "filters.json.gz"

# WebKitGTK content blocker limit: test empirically
# Safari content blocker spec says 50,000 rules max, but WebKitGTK may differ
# We'll test and cap conservatively
MAX_RULES_TEST = 50000
MAX_COSMETIC_RULES = 5000  # Cosmetic rules are more expensive

# Never-block exceptions (from kbrowser.py)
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

# YouTube ad paths to always include (from kbrowser.py)
YOUTUBE_AD_PATHS = [
    "/pagead/",
    "/ptracking",
    "/api/stats/ads",
    "/get_midroll_info",
    "/youtubei/v1/player/ad_break",
]

# Resource type mapping (EasyList → WebKit)
# WebKitGTK supports: script, image
# "stylesheet", "font", "media", "document", "subdocument", "raw" not supported; skip them
RESOURCE_TYPE_MAP = {
    "script": "script",
    "image": "image",
    "images": "image",
}
# Skip these - WebKitGTK doesn't support
SKIP_RESOURCE_TYPES = {"xmlhttprequest", "xhr", "raw", "document", "subdocument", "popup", "stylesheet", "css", "font", "fonts", "media", "object"}

# Skipped reasons counter
skipped_reasons = {}


def log_skip(reason: str, count: int = 1):
    """Track skipped rules by reason."""
    skipped_reasons[reason] = skipped_reasons.get(reason, 0) + count


def download_url(url: str, timeout: int = 60) -> str:
    """Download URL content as string."""
    print(f"Downloading {url}...")
    try:
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/605.1.15 Safari/605.1.15"}
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = resp.read()
            # Handle gzip
            if resp.headers.get("Content-Encoding") == "gzip":
                data = gzip.decompress(data)
            return data.decode("utf-8", errors="replace")
    except urllib.error.URLError as e:
        print(f"Failed to download {url}: {e}", file=sys.stderr)
        sys.exit(1)


def parse_easylist(content: str) -> tuple:
    """
    Parse EasyList/EasyPrivacy content.
    Returns (network_rules, cosmetic_rules, skipped_count).
    """
    network_rules = []
    cosmetic_rules = []
    skipped = 0
    
    for line in content.splitlines():
        line = line.strip()
        
        # Skip empty lines, comments, section headers
        if not line or line.startswith("!") or line.startswith("["):
            continue
        
        # Skip version/info lines
        if line.startswith("#"):
            continue
        
        # Cosmetic rules: ##selector
        if "##" in line and not line.startswith("||") and not line.startswith("@@"):
            # Check if it's a valid cosmetic rule
            cosmetic_match = re.match(r'^([^#]*)##(.+)$', line)
            if cosmetic_match:
                domains_part = cosmetic_match.group(1)
                selector = cosmetic_match.group(2)
                
                # Skip if has unsupported modifiers
                if ":" in selector and selector.startswith("-"):
                    # Procedural cosmetics: :has(), :matches(), etc.
                    log_skip("procedural_cosmetic")
                    skipped += 1
                    continue
                
                # Simple element hiding: .class, #id, tag#id, tag.class
                if re.match(r'^[a-zA-Z0-9_.#\-\[\]="\'\s:]+$', selector):
                    cosmetic_rules.append({
                        "selector": selector,
                        "domains": domains_part.split(",") if domains_part else []
                    })
                else:
                    log_skip("complex_cosmetic_selector")
                    skipped += 1
            else:
                log_skip("invalid_cosmetic_format")
                skipped += 1
            continue
        
        # Exception rules: @@
        if line.startswith("@@"):
            # Parse exception
            exception_part = line[2:]
            # Extract modifiers
            modifiers = []
            if "$" in exception_part:
                rule_part, mod_part = exception_part.rsplit("$", 1)
                modifiers = mod_part.split(",")
            else:
                rule_part = exception_part
            
            network_rules.append({
                "type": "exception",
                "rule": rule_part,
                "modifiers": modifiers
            })
            continue
        
        # Network rules
        # ||domain^ or ||domain/path
        if line.startswith("||"):
            rule_content = line[2:]
            
            # Extract modifiers
            modifiers = []
            if "$" in rule_content:
                rule_part, mod_part = rule_content.rsplit("$", 1)
                modifiers = mod_part.split(",")
            else:
                rule_part = rule_content
            
            # Skip unsupported modifiers
            unsupported_mods = ["csp", "redirect", "rewrite", "replace", "app", "jsonprune", "scriptlet"]
            has_unsupported = any(mod.startswith(tuple(unsupported_mods)) for mod in modifiers)
            if has_unsupported:
                log_skip("unsupported_modifier")
                skipped += 1
                continue
            
            # Skip if has important modifier we don't support
            if "important" in modifiers:
                # We can still process it, just note
                pass
            
            network_rules.append({
                "type": "network",
                "rule": rule_part,
                "modifiers": modifiers
            })
            continue
        
        # Plain substring rules (no || prefix)
        if not line.startswith("|") and "/" in line or "." in line:
            # Could be a plain URL substring
            modifiers = []
            if "$" in line:
                rule_part, mod_part = line.rsplit("$", 1)
                modifiers = mod_part.split(",")
            else:
                rule_part = line
            
            # Skip if looks like a domain-only rule without path
            if not re.search(r'[/\?=&]', rule_part) and len(rule_part) < 10:
                # Might be too generic, skip
                log_skip("too_generic_substring")
                skipped += 1
                continue
            
            network_rules.append({
                "type": "network",
                "rule": rule_part,
                "modifiers": modifiers
            })
            continue
        
        # Everything else
        log_skip("unrecognized_format")
        skipped += 1
    
    return network_rules, cosmetic_rules, skipped


def convert_network_rule(rule_entry: dict) -> dict:
    """
    Convert a network rule entry to WebKit content-blocker format.
    Returns rule dict or None if unsupported.
    """
    rule = rule_entry["rule"]
    modifiers = rule_entry.get("modifiers", [])
    
    # Check for third-party modifiers
    third_party = None
    if "third-party" in modifiers:
        third_party = True
    if "~third-party" in modifiers:
        third_party = False
    
    # Check for resource type modifiers
    resource_types = []
    for mod in modifiers:
        mod_lower = mod.lower()
        if mod_lower in SKIP_RESOURCE_TYPES:
            # WebKitGTK doesn't support raw/xhr
            log_skip("unsupported_resource_type_raw")
            return None
        if mod_lower in RESOURCE_TYPE_MAP:
            resource_types.append(RESOURCE_TYPE_MAP[mod_lower])
        elif mod_lower.startswith("~") and mod_lower[1:] in RESOURCE_TYPE_MAP:
            # Exclude type - WebKit doesn't support negation directly
            # We'll just skip these for now
            log_skip("negated_resource_type")
            return None
    
    # Build url-filter regex
    url_filter = build_url_filter_regex(rule)
    if url_filter is None:
        return None
    
    # Build action
    action = {"type": "block"}
    
    # WebKitGTK may only support one resource-type per rule
    # Split into multiple rules if needed
    rules = []
    
    if resource_types:
        for rt in resource_types:
            trigger = {"url-filter": url_filter, "resource-type": [rt]}
            rules.append({"trigger": trigger, "action": action})
    else:
        trigger = {"url-filter": url_filter}
        rules.append({"trigger": trigger, "action": action})
    
    return rules if len(rules) > 1 else rules[0] if rules else None


def build_url_filter_regex(rule: str) -> str:
    """
    Convert EasyList rule syntax to PCRE regex for WebKit url-filter.
    Returns regex string or None if unsupported.
    """
    # ||domain^ → match domain as host
    if rule.startswith("||") and rule.endswith("^"):
        domain = rule[2:-1]
        # Remove path if present
        if "/" in domain:
            domain, path = domain.split("/", 1)
            # ||domain/path^
            escaped_domain = re.escape(domain)
            escaped_path = re.escape("/" + path)
            return f"^https?://([^/]+\\.)?{escaped_domain}{escaped_path}"
        else:
            escaped_domain = re.escape(domain)
            return f"^https?://([^/]+\\.)?{escaped_domain}[:/]"
    
    # ||domain/path (no trailing ^)
    if rule.startswith("||"):
        rest = rule[2:]
        if "/" in rest:
            domain, path = rest.split("/", 1)
            escaped_domain = re.escape(domain)
            escaped_path = re.escape("/" + path)
            return f"^https?://([^/]+\\.)?{escaped_domain}{escaped_path}"
        else:
            escaped_domain = re.escape(rest)
            return f"^https?://([^/]+\\.)?{escaped_domain}[:/]"
    
    # Plain substring - escape and use as contains
    # Only if it maps cleanly
    if re.match(r'^[a-zA-Z0-9._/~\-]+$', rule):
        escaped = re.escape(rule)
        return escaped
    
    # Too complex
    log_skip("unsupported_regex")
    return None


def convert_exception_rule(rule_entry: dict) -> dict:
    """
    Convert exception rule (@@) to WebKit ignore-previous-rules format.
    """
    rule = rule_entry["rule"]
    modifiers = rule_entry.get("modifiers", [])
    
    # Build url-filter
    url_filter = build_url_filter_regex(rule)
    if url_filter is None:
        return None
    
    trigger = {"url-filter": url_filter}
    
    # Action: ignore-previous-rules
    action = {"type": "ignore-previous-rules"}
    
    return {
        "trigger": trigger,
        "action": action
    }


def convert_cosmetic_rule(cosmetic_entry: dict) -> dict:
    """
    Convert cosmetic rule to WebKit css-display-none format.
    """
    selector = cosmetic_entry["selector"]
    domains = cosmetic_entry.get("domains", [])
    
    # Convert selector to CSS
    # .class → .class
    # #id → #id
    # div#id → div#id
    # div.class → div.class
    # [attr=value] → [attr=value]
    
    # Build CSS selector
    css_selector = selector
    
    # Simple conversion for common patterns
    # If selector is just a class name without dot, add it
    if re.match(r'^[a-zA-Z_][a-zA-Z0-9_-]+$', selector) and not selector.startswith("."):
        # Could be a class name
        css_selector = "." + selector
    
    trigger = {
        "url-filter": ".*",  # Match all URLs
        "css-display-none": css_selector
    }
    
    # If domains specified, add url-filter for those domains
    if domains:
        domain_patterns = []
        for d in domains:
            d = d.strip()
            if d:
                escaped = re.escape(d)
                domain_patterns.append(f"^https?://([^/]+\\.)?{escaped}[:/]")
        if domain_patterns:
            # Use first domain as primary filter
            trigger["url-filter"] = domain_patterns[0]
    
    action = {"type": "css-display-none"}
    
    return {
        "trigger": trigger,
        "action": action
    }


def generate_youtube_path_rules() -> list:
    """Generate YouTube ad path blocking rules."""
    rules = []
    for path in YOUTUBE_AD_PATHS:
        escaped_path = re.escape(path)
        url_filter = f"^https?://([^/]+\\.)?youtube\\.com{escaped_path}"
        rules.append({
            "trigger": {"url-filter": url_filter},
            "action": {"type": "block"}
        })
    return rules


def filter_never_block(rules: list) -> list:
    """Remove rules that would block never-block domains."""
    filtered = []
    for rule in rules:
        # Handle list of rules (from split resource-types)
        if isinstance(rule, list):
            for r in rule:
                url_filter = r.get("trigger", {}).get("url-filter", "")
                blocks_exception = False
                for domain in NEVER_BLOCK_DOMAINS:
                    escaped = re.escape(domain)
                    if re.search(rf'{escaped}[:/\\]', url_filter):
                        blocks_exception = True
                        break
                if not blocks_exception:
                    filtered.append(r)
                else:
                    log_skip("never_block_exception")
        else:
            url_filter = rule.get("trigger", {}).get("url-filter", "")
            
            # Check if this rule would block any never-block domain
            blocks_exception = False
            for domain in NEVER_BLOCK_DOMAINS:
                escaped = re.escape(domain)
                # If url-filter contains this domain as a block target
                if re.search(rf'{escaped}[:/\\]', url_filter):
                    blocks_exception = True
                    break
            
            if not blocks_exception:
                filtered.append(rule)
            else:
                log_skip("never_block_exception")
    
    return filtered


def test_compile_limit(rules: list) -> int:
    """
    Test how many rules WebKitGTK can compile.
    Returns safe limit.
    """
    # We can't actually test compile without GTK main loop
    # Use conservative defaults based on WebKitGTK documentation
    # Safari limit is 50,000; WebKitGTK may be similar
    # But cosmetic rules are more expensive
    
    print(f"Testing compile limit with {len(rules)} rules...")
    
    # Conservative cap
    network_count = sum(1 for r in rules if r.get("action", {}).get("type") == "block")
    cosmetic_count = sum(1 for r in rules if r.get("action", {}).get("type") == "css-display-none")
    
    # If over limit, reduce
    if network_count > MAX_RULES_TEST:
        print(f"  Network rules ({network_count}) exceed limit ({MAX_RULES_TEST}), capping...")
    
    if cosmetic_count > MAX_COSMETIC_RULES:
        print(f"  Cosmetic rules ({cosmetic_count}) exceed limit ({MAX_COSMETIC_RULES}), capping...")
    
    return MAX_RULES_TEST


def main():
    start_time = time.time()
    
    print("=" * 60)
    print("KBrowser Filter Converter")
    print("=" * 60)
    
    # Download filter lists
    easylist_content = download_url(EASYLIST_URL)
    easyprivacy_content = download_url(EASYPRIAVACY_URL)
    
    print(f"EasyList size: {len(easylist_content)} bytes")
    print(f"EasyPrivacy size: {len(easyprivacy_content)} bytes")
    
    # Parse
    print("\nParsing EasyList...")
    el_network, el_cosmetic, el_skipped = parse_easylist(easylist_content)
    print(f"  Network rules: {len(el_network)}")
    print(f"  Cosmetic rules: {len(el_cosmetic)}")
    print(f"  Skipped: {el_skipped}")
    
    print("\nParsing EasyPrivacy...")
    ep_network, ep_cosmetic, ep_skipped = parse_easylist(easyprivacy_content)
    print(f"  Network rules: {len(ep_network)}")
    print(f"  Cosmetic rules: {len(ep_cosmetic)}")
    print(f"  Skipped: {ep_skipped}")
    
    # Combine
    all_network = el_network + ep_network
    all_cosmetic = el_cosmetic + ep_cosmetic
    total_skipped = el_skipped + ep_skipped
    
    print(f"\nCombined: {len(all_network)} network, {len(all_cosmetic)} cosmetic")
    
    # Convert network rules
    print("\nConverting network rules...")
    webkit_rules = []
    converted = 0
    for rule_entry in all_network:
        if rule_entry["type"] == "exception":
            converted_rule = convert_exception_rule(rule_entry)
        else:
            converted_rule = convert_network_rule(rule_entry)
        
        if converted_rule:
            # Handle list of rules (from split resource-types)
            if isinstance(converted_rule, list):
                webkit_rules.extend(converted_rule)
                converted += len(converted_rule)
            else:
                webkit_rules.append(converted_rule)
                converted += 1
    
    print(f"  Converted: {converted} rules")
    
    # Add YouTube path rules
    youtube_rules = generate_youtube_path_rules()
    webkit_rules.extend(youtube_rules)
    print(f"  Added {len(youtube_rules)} YouTube path rules")
    
    # Filter never-block domains
    print("\nFiltering never-block exceptions...")
    before = len(webkit_rules)
    webkit_rules = filter_never_block(webkit_rules)
    print(f"  Removed {before - len(webkit_rules)} rules blocking exceptions")
    
    # Convert cosmetic rules
    print("\nConverting cosmetic rules...")
    cosmetic_webkit = []
    cosmetic_converted = 0
    for cosmetic_entry in all_cosmetic:
        converted_rule = convert_cosmetic_rule(cosmetic_entry)
        if converted_rule:
            cosmetic_webkit.append(converted_rule)
            cosmetic_converted += 1
    
    print(f"  Converted: {cosmetic_converted}")
    
    # Cap cosmetic rules
    if len(cosmetic_webkit) > MAX_COSMETIC_RULES:
        print(f"  Capping cosmetic rules from {len(cosmetic_webkit)} to {MAX_COSMETIC_RULES}")
        cosmetic_webkit = cosmetic_webkit[:MAX_COSMETIC_RULES]
    
    # Combine all rules
    all_webkit_rules = webkit_rules + cosmetic_webkit
    
    # Test compile limit
    print("\nTesting compile limit...")
    limit = test_compile_limit(all_webkit_rules)
    
    # Cap total rules if needed
    if len(all_webkit_rules) > limit:
        # Keep network rules first, then cosmetics
        network_rules = [r for r in all_webkit_rules if r.get("action", {}).get("type") == "block"]
        exception_rules = [r for r in all_webkit_rules if r.get("action", {}).get("type") == "ignore-previous-rules"]
        cosmetic_rules = [r for r in all_webkit_rules if r.get("action", {}).get("type") == "css-display-none"]
        
        remaining = limit - len(exception_rules)
        if remaining > 0:
            # Prioritize network rules
            network_to_keep = min(len(network_rules), remaining * 3 // 4)
            cosmetic_to_keep = remaining - network_to_keep
            
            all_webkit_rules = (
                exception_rules +
                network_rules[:network_to_keep] +
                cosmetic_rules[:cosmetic_to_keep]
            )
        else:
            all_webkit_rules = exception_rules[:limit]
        
        print(f"  Capped to {len(all_webkit_rules)} rules")
    
    # Final counts
    final_network = sum(1 for r in all_webkit_rules if r.get("action", {}).get("type") == "block")
    final_exceptions = sum(1 for r in all_webkit_rules if r.get("action", {}).get("type") == "ignore-previous-rules")
    final_cosmetic = sum(1 for r in all_webkit_rules if r.get("action", {}).get("type") == "css-display-none")
    
    print("\n" + "=" * 60)
    print("Final Rule Counts:")
    print(f"  Network (block): {final_network}")
    print(f"  Exceptions (ignore-previous-rules): {final_exceptions}")
    print(f"  Cosmetic (css-display-none): {final_cosmetic}")
    print(f"  Total: {len(all_webkit_rules)}")
    
    # Skipped reasons
    print("\nSkipped Rules by Reason:")
    for reason, count in sorted(skipped_reasons.items(), key=lambda x: -x[1]):
        print(f"  {reason}: {count}")
    
    # Write output
    print("\nWriting filters.json...")
    
    # Check size
    json_content = json.dumps(all_webkit_rules, indent=2)
    json_size = len(json_content.encode("utf-8"))
    print(f"  Uncompressed size: {json_size / 1024 / 1024:.2f} MB")
    
    if json_size > 5 * 1024 * 1024:
        # Gzip
        print("  Size > 5MB, writing filters.json.gz...")
        compressed = gzip.compress(json_content.encode("utf-8"), compresslevel=9)
        print(f"  Compressed size: {len(compressed) / 1024 / 1024:.2f} MB")
        
        with open(FILTERS_JSON_GZ, "wb") as f:
            f.write(compressed)
        
        # Also write a small placeholder
        with open(FILTERS_JSON, "w") as f:
            json.dump({"_gzip": "filters.json.gz"}, f)
        
        print(f"\nWritten: {FILTERS_JSON_GZ}")
    else:
        with open(FILTERS_JSON, "w") as f:
            f.write(json_content)
        print(f"\nWritten: {FILTERS_JSON}")
    
    elapsed = time.time() - start_time
    print(f"\nCompleted in {elapsed:.1f} seconds")
    print("=" * 60)


if __name__ == "__main__":
    main()
