#!/usr/bin/env python3
"""Generate a sorted constexpr C++ header of offline search bangs from kagisearch/bangs."""

import argparse
import json
import pathlib
import sys

FALLBACK_BANGS = [
    {"t": "g", "s": "Google", "u": "https://www.google.com/search?q={{{s}}}", "sc": ""},
    {"t": "ddg", "s": "DuckDuckGo", "u": "https://duckduckgo.com/?q={{{s}}}", "sc": ""},
    {"t": "w", "s": "Wikipedia", "u": "https://en.wikipedia.org/w/index.php?search={{{s}}}", "sc": ""},
    {"t": "gh", "s": "GitHub", "u": "https://github.com/search?q={{{s}}}", "sc": ""},
    {"t": "yt", "s": "YouTube", "u": "https://www.youtube.com/results?search_query={{{s}}}", "sc": ""},
    {"t": "aw", "s": "ArchWiki", "u": "https://wiki.archlinux.org/index.php?search={{{s}}}", "sc": ""},
    {"t": "mdn", "s": "MDN Web Docs", "u": "https://developer.mozilla.org/en-US/search?q={{{s}}}", "sc": ""},
    {"t": "rs", "s": "docs.rs", "u": "https://docs.rs/releases/search?query={{{s}}}", "sc": ""},
]


def c_escape(s: str) -> str:
    out = []
    for ch in s:
        if ch == "\\":
            out.append("\\\\")
        elif ch == '"':
            out.append('\\"')
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\r":
            out.append("\\r")
        elif ch == "\t":
            out.append("\\t")
        elif ord(ch) < 32:
            out.append(f"\\x{ord(ch):02x}")
        else:
            out.append(ch)
    return "".join(out)


def convert_template(raw_url: str) -> str | None:
    if not raw_url.startswith(("http://", "https://")):
        return None
    if "{{{s}}}" not in raw_url:
        return None
    # Chromium TemplateURL expects {searchTerms}
    return raw_url.replace("{{{s}}}", "{searchTerms}")


def generate_header(entries: list[dict], out_path: pathlib.Path) -> int:
    dedup: dict[str, tuple[str, str, bool]] = {}
    for item in entries:
        trig = (item.get("t") or "").strip()
        name = (item.get("s") or "").strip()
        raw_url = (item.get("u") or "").strip()
        if not trig or not name or len(trig) > 32:
            continue
        # Require ASCII trigger so omnibox u"!" + ASCII matching stays fast and deterministic.
        if not trig.isascii() or any(c.isspace() for c in trig):
            continue
        url = convert_template(raw_url)
        if not url:
            continue
        trig_lower = trig.lower()
        is_ai = (item.get("sc") or "").lower() == "ai"
        if trig_lower not in dedup:
            dedup[trig_lower] = (name, url, is_ai)

    sorted_rows = sorted(dedup.items(), key=lambda kv: kv[0])
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("// Auto-generated offline bangs table from kagisearch/bangs (MIT).\n")
        f.write("#ifndef COMPONENTS_SEARCH_ENGINES_SPACESHIP_OFFLINE_BANGS_DATA_H_\n")
        f.write("#define COMPONENTS_SEARCH_ENGINES_SPACESHIP_OFFLINE_BANGS_DATA_H_\n\n")
        f.write("#include <array>\n#include <cstddef>\n#include <string_view>\n\n")
        f.write("namespace spaceship_bangs {\n\n")
        f.write("struct OfflineBang {\n")
        f.write("  std::string_view trigger;\n")
        f.write("  std::string_view name;\n")
        f.write("  std::string_view url_template;\n")
        f.write("  bool is_ai;\n")
        f.write("};\n\n")
        f.write(f"inline constexpr std::array<OfflineBang, {len(sorted_rows)}> kOfflineBangs = {{{{\n")
        for trig, (name, url, is_ai) in sorted_rows:
            f.write(
                f'    {{"{c_escape(trig)}", "{c_escape(name)}", "{c_escape(url)}", {"true" if is_ai else "false"}}},\n'
            )
        f.write("}};\n\n")
        f.write("}  // namespace spaceship_bangs\n\n")
        f.write("#endif  // COMPONENTS_SEARCH_ENGINES_SPACESHIP_OFFLINE_BANGS_DATA_H_\n")
    return len(sorted_rows)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", type=pathlib.Path)
    ap.add_argument("--fallback", action="store_true")
    ap.add_argument("--output", type=pathlib.Path, required=True)
    args = ap.parse_args()

    if args.fallback or not args.input:
        entries = FALLBACK_BANGS
    else:
        entries = json.loads(args.input.read_text(encoding="utf-8"))
    count = generate_header(entries, args.output)
    print(f"Generated {args.output} with {count} offline bangs")
    return 0


if __name__ == "__main__":
    sys.exit(main())
