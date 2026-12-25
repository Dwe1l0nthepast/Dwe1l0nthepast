#!/usr/bin/env python3
"""Generate terminal-style SVGs and sync latest blog posts for GitHub Profile."""

from __future__ import annotations

import datetime as dt
import email.utils
import json
import os
import re
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from xml.sax.saxutils import escape

USERNAME = "Dwe1l0nthepast"
BLOG_URL = "https://Dwe1l0nthepast.github.io/blog/"
RSS_URL = "https://Dwe1l0nthepast.github.io/blog/rss.xml"
EMAIL = "1776122348@qq.com"

ROOT = Path(__file__).resolve().parent.parent
ASSETS_DIR = ROOT / "assets"
README_PATH = ROOT / "README.md"

FONT_STACK = (
    "'JetBrains Mono', 'Cascadia Code', 'Fira Code', 'SFMono-Regular', "
    "Consolas, 'Liberation Mono', Menlo, 'PingFang SC', 'Microsoft YaHei', monospace"
)

# 22x20 pixel-art orange tabby cat resting on a wooden perch (nod to avatar)
CAT_GRID = [
    "...DD............DD...",
    "..DOOD..........DOOD..",
    "..DOOOD.DDDDDD.DOOOD..",
    "..DOIODDOOOOOODDOIOD..",
    ".DOLLLOODOLLODDOLLLOD.",
    ".DOLLLLLOOOOOOLLLLLOD.",
    "DDOLLLLLLLLLLLLLLLLODD",
    ".DOLLLWELLLLLLWELLLOD.",
    "DDOLLLEELLLLLLLEELLODD",
    ".DOLLLLLLCCCCLLLLLLOD.",
    ".DOLLLLLCCPPCCLLLLLOD.",
    "..DOLLLLCCCCCCLLLLOD..",
    "..DOOOLLCCCCCCLLOOOD..",
    "TTBBBBBBCCCCCCBBBBBBTT",
    "HHBBBBBBBBBBBBBBBBBBHH",
    ".....DOOD....DOOD.....",
    "....DOLLOD..DOLLOD....",
    "....DOLLOD..DOLLOD....",
    "....DCCCCD..DCCCCD....",
    ".....DDDD....DDDD.....",
]

assert all(len(row) == 22 for row in CAT_GRID), "All CAT_GRID rows must be width 22"

CAT_PALETTE = {
    "D": "#9a4310",  # dark tabby stripe / outline
    "O": "#de7726",  # ginger orange
    "L": "#f2a34d",  # warm light orange
    "I": "#f0a399",  # inner ear tint
    "C": "#fae5ca",  # cream muzzle / chin / paws
    "E": "#1a1513",  # dark eye
    "W": "#ffffff",  # eye highlight
    "P": "#eb7878",  # pink nose
    "T": "#c99b68",  # wood bar top highlight
    "B": "#9a6b40",  # wood bar main
    "H": "#6c4829",  # wood bar bottom shadow
}

THEMES = {
    "dark": {
        "bg": "#0d1117",
        "chrome": "#161b22",
        "panel": "#131820",
        "tile": "#161b22",
        "border": "#30363d",
        "border_soft": "#21262d",
        "track": "#21262d",
        "text": "#e6edf3",
        "subtext": "#8b949e",
        "muted": "#6e7681",
        "green": "#3fb950",
        "cyan": "#58a6ff",
        "teal": "#39c5cf",
        "orange": "#f0883e",
        "purple": "#bc8cff",
        "yellow": "#d29922",
        "red": "#ff7b72",
        "ansi": [
            "#484f58",
            "#ff7b72",
            "#3fb950",
            "#d29922",
            "#58a6ff",
            "#bc8cff",
            "#39c5cf",
            "#f0883e",
        ],
    },
    "light": {
        "bg": "#ffffff",
        "chrome": "#f6f8fa",
        "panel": "#f6f8fa",
        "tile": "#f6f8fa",
        "border": "#d0d7de",
        "border_soft": "#e5e9ee",
        "track": "#eaeef2",
        "text": "#1f2328",
        "subtext": "#59636e",
        "muted": "#6e7781",
        "green": "#1a7f37",
        "cyan": "#0969da",
        "teal": "#1b7c83",
        "orange": "#bc4c00",
        "purple": "#8250df",
        "yellow": "#9a6700",
        "red": "#cf222e",
        "ansi": [
            "#24292f",
            "#cf222e",
            "#1a7f37",
            "#9a6700",
            "#0969da",
            "#8250df",
            "#1b7c83",
            "#bc4c00",
        ],
    },
}

LANG_COLORS = {
    "C++": "#f34b7d",
    "C": "#555555",
    "TypeScript": "#3178c6",
    "Python": "#3572a5",
    "Go": "#00add8",
    "Astro": "#ff5d01",
    "JavaScript": "#f1e05a",
    "Shell": "#89e051",
    "Rust": "#dea584",
    "SQL": "#e38c00",
    "HTML": "#e34c26",
}

EXCLUDED_LANGS = {"HTML", "CSS", "SCSS", "Less", "Jupyter Notebook", "Makefile", "CMake"}


def http_get(url: str, headers: dict[str, str] | None = None, timeout: int = 20) -> bytes:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": f"{USERNAME}-profile-updater/1.0", **(headers or {})},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def fetch_rss_posts(limit: int = 5) -> tuple[list[dict[str, str]], int]:
    """Fetch latest blog posts and total post count from RSS feed."""
    try:
        raw = http_get(RSS_URL)
        root = ET.fromstring(raw)
        items = root.findall("./channel/item")
        posts: list[dict[str, str]] = []
        for item in items[:limit]:
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            pub_raw = (item.findtext("pubDate") or "").strip()
            try:
                parsed_dt = email.utils.parsedate_to_datetime(pub_raw)
                date_str = parsed_dt.astimezone(dt.timezone(dt.timedelta(hours=8))).strftime("%Y-%m-%d")
            except Exception:
                date_str = pub_raw[:10]
            if title and link:
                posts.append({"title": title, "link": link, "date": date_str})
        return posts, len(items)
    except Exception as exc:
        print(f"[warn] RSS fetch failed: {exc}")
        return [], 46


def fetch_github_stats() -> dict:
    """Fetch live profile metrics from GitHub GraphQL API when token is available."""
    fallback = {
        "contributions": 418,
        "public_repos": 17,
        "stars": 0,
        "followers": 3,
        "created_year": 2021,
        "languages": [
            ("C++", 30.5, LANG_COLORS["C++"]),
            ("TypeScript", 25.0, LANG_COLORS["TypeScript"]),
            ("Python", 22.0, LANG_COLORS["Python"]),
            ("Go", 12.5, LANG_COLORS["Go"]),
            ("Astro", 10.0, LANG_COLORS["Astro"]),
        ],
    }

    token = os.environ.get("GH_PROFILE_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if not token:
        print("[info] No GITHUB_TOKEN set; using verified local baseline stats.")
        return fallback

    query = """
    query($login: String!) {
      user(login: $login) {
        createdAt
        followers { totalCount }
        contributionsCollection {
          contributionCalendar {
            totalContributions
          }
        }
        repositories(first: 100, ownerAffiliations: OWNER, isFork: false, privacy: PUBLIC) {
          totalCount
          nodes {
            name
            stargazerCount
            languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
              edges {
                size
                node {
                  name
                  color
                }
              }
            }
          }
        }
        allPublicRepos: repositories(first: 1, ownerAffiliations: OWNER, privacy: PUBLIC) {
          totalCount
        }
      }
    }
    """

    payload = json.dumps({"query": query, "variables": {"login": USERNAME}}).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": f"{USERNAME}-profile-updater/1.0",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        user = data.get("data", {}).get("user")
        if not user:
            print(f"[warn] Unexpected GraphQL response: {data}")
            return fallback

        contributions = (
            user.get("contributionsCollection", {})
            .get("contributionCalendar", {})
            .get("totalContributions", fallback["contributions"])
        )
        public_repos = user.get("allPublicRepos", {}).get("totalCount", fallback["public_repos"])
        followers = user.get("followers", {}).get("totalCount", fallback["followers"])
        created_at = user.get("createdAt", "2021-01-01T00:00:00Z")
        created_year = int(created_at[:4])

        nodes = user.get("repositories", {}).get("nodes", [])
        stars = sum(int(n.get("stargazerCount", 0)) for n in nodes)

        lang_bytes: dict[str, int] = {}
        lang_colors: dict[str, str] = {}
        for repo in nodes:
            for edge in repo.get("languages", {}).get("edges", []):
                lname = edge["node"]["name"]
                lsize = int(edge["size"])
                lcolor = edge["node"].get("color") or LANG_COLORS.get(lname, "#58a6ff")
                if lname in EXCLUDED_LANGS:
                    continue
                lang_bytes[lname] = lang_bytes.get(lname, 0) + lsize
                lang_colors[lname] = LANG_COLORS.get(lname, lcolor)

        if len(lang_bytes) >= 3:
            sorted_langs = sorted(lang_bytes.items(), key=lambda kv: kv[1], reverse=True)[:5]
            total_b = sum(v for _, v in sorted_langs) or 1
            languages = [
                (name, round(size * 100.0 / total_b, 1), lang_colors.get(name, "#58a6ff"))
                for name, size in sorted_langs
            ]
        else:
            languages = fallback["languages"]

        return {
            "contributions": contributions,
            "public_repos": public_repos,
            "stars": stars,
            "followers": followers,
            "created_year": created_year,
            "languages": languages,
        }
    except Exception as exc:
        print(f"[warn] GraphQL fetch failed ({exc}); using fallback stats.")
        return fallback


def render_cat_pixels(origin_x: int, origin_y: int, cell: int = 8) -> str:
    """Render pixel-art orange cat as crisp SVG rects."""
    rects: list[str] = []
    for r, row in enumerate(CAT_GRID):
        for c, ch in enumerate(row):
            color = CAT_PALETTE.get(ch)
            if not color:
                continue
            x = origin_x + c * cell
            y = origin_y + r * cell
            rects.append(f'<rect x="{x}" y="{y}" width="{cell}" height="{cell}" fill="{color}" />')
    return "\n      ".join(rects)


def render_hero_svg(theme_name: str, stats: dict, post_count: int) -> str:
    t = THEMES[theme_name]
    cat_svg = render_cat_pixels(origin_x=44, origin_y=114, cell=8)

    swatches = "\n    ".join(
        f'<rect x="{270 + i * 34}" y="335" width="28" height="14" rx="3" fill="{color}" />'
        for i, color in enumerate(t["ansi"])
    )

    contributions = stats["contributions"]
    public_repos = stats["public_repos"]
    created_year = stats["created_year"]

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 850 412" width="850" height="412" role="img" aria-label="Dwe1l0nthepast terminal neofetch profile">
  <style>
    .mono {{
      font-family: {FONT_STACK};
    }}
    @keyframes blink {{
      0%, 49% {{ opacity: 1; }}
      50%, 100% {{ opacity: 0; }}
    }}
    @keyframes pulse {{
      0%, 100% {{ opacity: 1; }}
      50% {{ opacity: 0.35; }}
    }}
    .cursor {{
      animation: blink 1.1s step-end infinite;
    }}
    .live-dot {{
      animation: pulse 2.4s ease-in-out infinite;
    }}
  </style>

  <!-- Outer Terminal Window -->
  <rect x="1" y="1" width="848" height="410" rx="12" fill="{t['bg']}" stroke="{t['border']}" stroke-width="1.2" />

  <!-- Titlebar -->
  <path d="M13 1 H837 Q849 1 849 13 V38 H1 V13 Q1 1 13 1 Z" fill="{t['chrome']}" />
  <line x1="1" y1="38" x2="849" y2="38" stroke="{t['border']}" stroke-width="1" />

  <!-- Traffic Lights -->
  <circle cx="22" cy="20" r="5.5" fill="#ff5f56" />
  <circle cx="40" cy="20" r="5.5" fill="#ffbd2e" />
  <circle cx="58" cy="20" r="5.5" fill="#27c93f" />

  <!-- Title -->
  <text x="425" y="24" text-anchor="middle" class="mono" font-size="12" fill="{t['subtext']}">dwe1l0nthepast@github: ~ — zsh</text>

  <!-- Right tmux status -->
  <circle cx="766" cy="20" r="3.5" fill="{t['green']}" class="live-dot" />
  <text x="776" y="24" class="mono" font-size="11" fill="{t['muted']}">tmux:0</text>

  <!-- Prompt 1 -->
  <text x="26" y="68" class="mono" font-size="13.5">
    <tspan font-weight="700" fill="{t['green']}">❯</tspan><tspan xml:space="preserve"> </tspan><tspan font-weight="600" fill="{t['cyan']}">neofetch</tspan><tspan fill="{t['muted']}" xml:space="preserve"> --user {escape(USERNAME)}</tspan>
  </text>

  <!-- Left Panel: Pixel-Art Orange Cat -->
  <rect x="26" y="88" width="212" height="222" rx="8" fill="{t['panel']}" stroke="{t['border_soft']}" stroke-width="1" />
  <g shape-rendering="crispEdges">
      {cat_svg}
  </g>
  <text x="132" y="297" text-anchor="middle" class="mono" font-size="10.5" fill="{t['muted']}">~/avatar.ans · 22x20</text>

  <!-- Status Pill under Cat -->
  <rect x="26" y="322" width="212" height="28" rx="6" fill="{t['panel']}" stroke="{t['border_soft']}" stroke-width="1" />
  <circle cx="44" cy="336" r="3.5" fill="{t['orange']}" />
  <text x="56" y="340" class="mono" font-size="11" fill="{t['subtext']}">SYS: BUILDING &amp; WRITING</text>

  <!-- Right Panel: Neofetch System Specs -->
  <text x="270" y="106" class="mono" font-size="14.5" font-weight="700">
    <tspan fill="{t['green']}">dwe1l0nthepast</tspan><tspan fill="{t['muted']}">@</tspan><tspan fill="{t['cyan']}">github</tspan>
  </text>
  <line x1="270" y1="118" x2="822" y2="118" stroke="{t['border']}" stroke-width="1" />

  <!-- Core Info -->
  <g class="mono" font-size="12.8">
    <text x="270" y="142" font-weight="700" fill="{t['cyan']}">Location</text>
    <text x="350" y="142" fill="{t['muted']}">:</text>
    <text x="364" y="142" fill="{t['text']}">Jinan, Shandong, China (UTC+8)</text>

    <text x="270" y="165" font-weight="700" fill="{t['cyan']}">Focus</text>
    <text x="350" y="165" fill="{t['muted']}">:</text>
    <text x="364" y="165" fill="{t['text']}">OS Internals · Networking · C/C++ · CLI Tools</text>

    <text x="270" y="188" font-weight="700" fill="{t['cyan']}">Stack</text>
    <text x="350" y="188" fill="{t['muted']}">:</text>
    <text x="364" y="188" fill="{t['text']}">C/C++ · Python · TypeScript · Go · Qt · Astro</text>

    <text x="270" y="211" font-weight="700" fill="{t['cyan']}">Blog</text>
    <text x="350" y="211" fill="{t['muted']}">:</text>
    <text x="364" y="211">
      <tspan fill="{t['orange']}">Dwe1l0nthepast.github.io/blog</tspan><tspan fill="{t['muted']}" xml:space="preserve"> ({post_count} posts)</tspan>
    </text>

    <text x="270" y="234" font-weight="700" fill="{t['cyan']}">Motto</text>
    <text x="350" y="234" fill="{t['muted']}">:</text>
    <text x="364" y="234" fill="{t['subtext']}">把一件事情向别人讲清楚，才是真正掌握了它</text>
  </g>

  <line x1="270" y1="250" x2="822" y2="250" stroke="{t['border_soft']}" stroke-width="1" stroke-dasharray="4 3" />

  <!-- Live Telemetry -->
  <g class="mono" font-size="12.8">
    <text x="270" y="274" font-weight="700" fill="{t['purple']}">Commits</text>
    <text x="350" y="274" fill="{t['muted']}">:</text>
    <text x="364" y="274">
      <tspan fill="{t['green']}" font-weight="600">{contributions}</tspan><tspan fill="{t['subtext']}" xml:space="preserve"> contributions in the last year</tspan>
    </text>

    <text x="270" y="297" font-weight="700" fill="{t['purple']}">Repos</text>
    <text x="350" y="297" fill="{t['muted']}">:</text>
    <text x="364" y="297" fill="{t['text']}">{public_repos} public repositories · active since {created_year}</text>

    <text x="270" y="320" font-weight="700" fill="{t['purple']}">Contact</text>
    <text x="350" y="320" fill="{t['muted']}">:</text>
    <text x="364" y="320" fill="{t['subtext']}">{escape(EMAIL)}</text>
  </g>

  <!-- ANSI Terminal Palette -->
  <g>
    {swatches}
    <text x="550" y="346" class="mono" font-size="10.5" fill="{t['muted']}">ansi-8 · terminal</text>
  </g>

  <!-- Bottom Interactive Prompt -->
  <line x1="26" y1="366" x2="824" y2="366" stroke="{t['border_soft']}" stroke-width="1" />
  <text x="26" y="391" class="mono" font-size="13.5">
    <tspan font-weight="700" fill="{t['green']}">❯</tspan><tspan fill="{t['subtext']}" xml:space="preserve"> cd ~/projects &amp;&amp; ls -la </tspan><tspan fill="{t['green']}" class="cursor">█</tspan>
  </text>
</svg>
'''


def render_stats_svg(theme_name: str, stats: dict, post_count: int, synced_date: str) -> str:
    t = THEMES[theme_name]
    langs = stats["languages"][:5]

    bar_rows: list[str] = []
    bar_max_w = 248.0
    for idx, (name, pct, color) in enumerate(langs):
        y = 114 + idx * 25
        fill_w = max(8.0, round(bar_max_w * min(pct, 100.0) / 100.0, 1))
        bar_rows.append(
            f'''    <circle cx="32" cy="{y - 4}" r="4" fill="{color}" />
    <text x="44" y="{y}" class="mono" font-size="12.2" fill="{t['text']}">{escape(name)}</text>
    <rect x="136" y="{y - 10}" width="{int(bar_max_w)}" height="10" rx="3" fill="{t['track']}" />
    <rect x="136" y="{y - 10}" width="{fill_w}" height="10" rx="3" fill="{color}" />
    <text x="444" y="{y}" text-anchor="end" class="mono" font-size="12" fill="{t['subtext']}">{pct:.1f}%</text>'''
        )

    lang_block = "\n".join(bar_rows)

    if stats["stars"] >= 10:
        tile4_label = "STARS EARNED"
        tile4_value = str(stats["stars"])
    else:
        tile4_label = "ACTIVE SINCE"
        tile4_value = str(stats["created_year"])

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 850 258" width="850" height="258" role="img" aria-label="Dwe1l0nthepast GitHub language and telemetry stats">
  <style>
    .mono {{
      font-family: {FONT_STACK};
    }}
  </style>

  <!-- Outer Window -->
  <rect x="1" y="1" width="848" height="256" rx="12" fill="{t['bg']}" stroke="{t['border']}" stroke-width="1.2" />

  <!-- Titlebar -->
  <path d="M13 1 H837 Q849 1 849 13 V36 H1 V13 Q1 1 13 1 Z" fill="{t['chrome']}" />
  <line x1="1" y1="36" x2="849" y2="36" stroke="{t['border']}" stroke-width="1" />
  <circle cx="22" cy="19" r="5" fill="#ff5f56" />
  <circle cx="39" cy="19" r="5" fill="#ffbd2e" />
  <circle cx="56" cy="19" r="5" fill="#27c93f" />
  <text x="425" y="23" text-anchor="middle" class="mono" font-size="12" fill="{t['subtext']}">dwe1l0nthepast@github: ~/metrics — gh-stat</text>
  <text x="826" y="23" text-anchor="end" class="mono" font-size="10.5" fill="{t['muted']}">AUTO-SYNC</text>

  <!-- Command -->
  <text x="26" y="64" class="mono" font-size="13">
    <tspan font-weight="700" fill="{t['green']}">❯</tspan><tspan xml:space="preserve"> </tspan><tspan font-weight="600" fill="{t['cyan']}">gh-stat</tspan><tspan fill="{t['muted']}" xml:space="preserve"> --languages --telemetry</tspan>
  </text>

  <!-- Left: Languages -->
  <text x="26" y="90" class="mono" font-size="10.5" font-weight="700" letter-spacing="0.8" fill="{t['muted']}">TOP LANGUAGES</text>
  <g>
{lang_block}
  </g>

  <!-- Vertical Divider -->
  <line x1="468" y1="80" x2="468" y2="224" stroke="{t['border_soft']}" stroke-width="1" />

  <!-- Right: 2x2 Telemetry Tiles -->
  <text x="492" y="90" class="mono" font-size="10.5" font-weight="700" letter-spacing="0.8" fill="{t['muted']}">TELEMETRY</text>

  <!-- Tile 1: Contributions -->
  <rect x="492" y="102" width="158" height="54" rx="8" fill="{t['tile']}" stroke="{t['border_soft']}" stroke-width="1" />
  <text x="506" y="121" class="mono" font-size="10" fill="{t['muted']}">CONTRIBUTIONS (1Y)</text>
  <text x="506" y="146" class="mono" font-size="20" font-weight="700" fill="{t['green']}">{stats['contributions']}</text>

  <!-- Tile 2: Public Repos -->
  <rect x="664" y="102" width="158" height="54" rx="8" fill="{t['tile']}" stroke="{t['border_soft']}" stroke-width="1" />
  <text x="678" y="121" class="mono" font-size="10" fill="{t['muted']}">PUBLIC REPOS</text>
  <text x="678" y="146" class="mono" font-size="20" font-weight="700" fill="{t['cyan']}">{stats['public_repos']}</text>

  <!-- Tile 3: Blog Posts -->
  <rect x="492" y="166" width="158" height="54" rx="8" fill="{t['tile']}" stroke="{t['border_soft']}" stroke-width="1" />
  <text x="506" y="185" class="mono" font-size="10" fill="{t['muted']}">BLOG ARTICLES</text>
  <text x="506" y="210" class="mono" font-size="20" font-weight="700" fill="{t['orange']}">{post_count}</text>

  <!-- Tile 4: Active Since / Stars -->
  <rect x="664" y="166" width="158" height="54" rx="8" fill="{t['tile']}" stroke="{t['border_soft']}" stroke-width="1" />
  <text x="678" y="185" class="mono" font-size="10" fill="{t['muted']}">{tile4_label}</text>
  <text x="678" y="210" class="mono" font-size="20" font-weight="700" fill="{t['purple']}">{tile4_value}</text>

  <!-- Footer -->
  <text x="822" y="244" text-anchor="end" class="mono" font-size="10" fill="{t['muted']}">last synced: {escape(synced_date)} (UTC+8) · zero external card dependencies</text>
</svg>
'''


def render_initial_snake_svg(theme_name: str) -> str:
    """Fallback terminal-styled contribution snake SVG before Platane/snk first runs."""
    t = THEMES[theme_name]
    levels = (
        ["#161b22", "#0e4429", "#006d32", "#26a641", "#39d353"]
        if theme_name == "dark"
        else ["#ebedf0", "#9be9a8", "#40c463", "#30a14e", "#216e39"]
    )
    snake_color = "#f0883e" if theme_name == "dark" else "#e36209"

    cells: list[str] = []
    cols, rows = 51, 7
    cell, gap = 12, 3
    ox, oy = 44, 24
    snake_path = {(22, 3), (23, 3), (24, 3), (25, 3), (26, 3), (26, 2), (27, 2)}

    for c in range(cols):
        for r in range(rows):
            x = ox + c * (cell + gap)
            y = oy + r * (cell + gap)
            if (c, r) in snake_path:
                fill = snake_color
            else:
                v = ((c * 7 + r * 13) % 11)
                lvl = 0 if c < 25 and v < 7 else (v % 5)
                fill = levels[lvl]
            cells.append(f'<rect x="{x}" y="{y}" width="{cell}" height="{cell}" rx="2.5" fill="{fill}" />')

    grid_svg = "\n    ".join(cells)
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 850 156" width="850" height="156" role="img" aria-label="GitHub contribution snake preview">
  <rect x="1" y="1" width="848" height="154" rx="12" fill="{t['bg']}" stroke="{t['border']}" stroke-width="1.2" />
  <g>
    {grid_svg}
  </g>
  <text x="425" y="142" text-anchor="middle" font-family="{FONT_STACK}" font-size="10.5" fill="{t['muted']}">contribution snake initializes automatically via GitHub Actions</text>
</svg>
'''


def update_readme_posts(posts: list[dict[str, str]]) -> None:
    if not posts or not README_PATH.exists():
        return

    content = README_PATH.read_text(encoding="utf-8")
    lines = [
        f"- `{p['date']}` · [{p['title']}]({p['link']})"
        for p in posts
    ]
    replacement = (
        "<!-- BLOG-POST-LIST:START -->\n"
        + "\n".join(lines)
        + "\n<!-- BLOG-POST-LIST:END -->"
    )
    updated = re.sub(
        r"<!-- BLOG-POST-LIST:START -->.*?<!-- BLOG-POST-LIST:END -->",
        replacement,
        content,
        flags=re.DOTALL,
    )
    README_PATH.write_text(updated, encoding="utf-8", newline="\n")


def main() -> None:
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    posts, post_count = fetch_rss_posts(limit=5)
    stats = fetch_github_stats()

    now_cst = dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).strftime("%Y-%m-%d")

    for theme in ("dark", "light"):
        hero_svg = render_hero_svg(theme, stats, post_count)
        (ASSETS_DIR / f"terminal-hero-{theme}.svg").write_text(hero_svg, encoding="utf-8", newline="\n")

        stats_svg = render_stats_svg(theme, stats, post_count, now_cst)
        (ASSETS_DIR / f"terminal-stats-{theme}.svg").write_text(stats_svg, encoding="utf-8", newline="\n")

        snake_path = ASSETS_DIR / f"snake-{theme}.svg"
        if not snake_path.exists():
            snake_path.write_text(render_initial_snake_svg(theme), encoding="utf-8", newline="\n")

    update_readme_posts(posts)
    print(f"[ok] Updated terminal SVGs and {len(posts)} blog posts ({post_count} total).")


if __name__ == "__main__":
    main()
