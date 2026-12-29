import html
import json
import re
import subprocess
import urllib.parse
from collections import Counter
from pathlib import Path

# Folder containing your HTML study decks
DECKS_DIR = Path("book-summary")
OUTPUT_FILE = Path("index.html")
EXCLUDE_FILES = {"index.html", "template.html"}


def get_git_added_timestamp(file_path: Path) -> int:
    """Return Unix timestamp of when the file was first added to Git (newest-first sorting)."""
    try:
        result = subprocess.run(
            ["git", "log", "--diff-filter=A", "--follow", "--format=%at", "-1", "--", str(file_path)],
            capture_output=True,
            text=True,
            check=False,
        )
        ts = result.stdout.strip()
        if ts.isdigit():
            return int(ts)
    except Exception:
        pass
    return int(file_path.stat().st_mtime)


def extract_json_const(content: str, const_name: str):
    """Safely extract a JSON object or array assigned to `const <const_name> = ...;`."""
    match = re.search(rf"const\s+{re.escape(const_name)}\s*=\s*", content)
    if not match:
        return None
    raw = content[match.end():].lstrip()
    try:
        obj, _ = json.JSONDecoder().raw_decode(raw)
        return obj
    except json.JSONDecodeError:
        return None


def extract_deck_metadata(file_path: Path) -> dict:
    content = file_path.read_text(encoding="utf-8", errors="ignore")

    # 0. Structured metadata from BOOK_META & BOOK_TAGS (new template)
    book_meta = extract_json_const(content, "BOOK_META")
    if not isinstance(book_meta, dict):
        book_meta = {}

    book_tags = extract_json_const(content, "BOOK_TAGS")
    if not isinstance(book_tags, list) or not book_tags:
        book_tags = book_meta.get("tags", []) if isinstance(book_meta.get("tags"), list) else []

    # Preserve order while deduplicating case-insensitively
    seen_tags = set()
    tags = []
    for t in book_tags:
        clean = str(t).strip()
        if clean and clean.lower() not in seen_tags:
            seen_tags.add(clean.lower())
            tags.append(clean)

    # 1. Extract embedded Base64 cover from `const BOOK_COVER = "...";`
    cover_match = re.search(
        r'const\s+BOOK_COVER\s*=\s*["\'](data:image/[^"\']+)["\']\s*;',
        content,
    )
    cover = cover_match.group(1) if cover_match else ""

    # 2. Extract Book Title (prefer BOOK_META.title, fallback to <h1> / <title>)
    meta_title = str(book_meta.get("title") or "").strip()
    if meta_title:
        title = meta_title
    else:
        title_match = re.search(r"<h1[^>]*>(.*?)</h1>", content, re.DOTALL | re.IGNORECASE)
        if not title_match:
            title_match = re.search(r"<title[^>]*>(.*?)</title>", content, re.DOTALL | re.IGNORECASE)
        raw_title = title_match.group(1) if title_match else file_path.stem.replace("-", " ")
        title = html.unescape(re.sub(r"<[^>]+>", "", raw_title)).strip()
        title = re.sub(r"\s*[—–\-|]\s*2[×x]2\s+Study\s+Slide\s+Deck\s*$", "", title, flags=re.IGNORECASE).strip()

    # 3. Extract Author (prefer BOOK_META.author, fallback to header span)
    meta_author = str(book_meta.get("author") or "").strip()
    if meta_author:
        author = meta_author
    else:
        author_match = re.search(
            r'<header[\s\S]*?<span[^>]*text-amber-400/90[^>]*>(.*?)</span>',
            content,
            re.IGNORECASE,
        )
        author = (
            html.unescape(re.sub(r"<[^>]+>", "", author_match.group(1))).strip()
            if author_match
            else ""
        )

    chapters = book_meta.get("chapters")
    return {
        "href": file_path.as_posix(),
        "title": title,
        "author": author,
        "tags": tags,
        "chapters": int(chapters) if isinstance(chapters, (int, float)) else None,
        "cover": cover,
        "added_ts": get_git_added_timestamp(file_path),
    }


def get_tag_index(books: list[dict]) -> list[dict]:
    """Return unique tags sorted by frequency descending, then alphabetically."""
    counts = Counter()
    display_names = {}
    for b in books:
        for tag in b["tags"]:
            key = tag.lower()
            counts[key] += 1
            display_names.setdefault(key, tag)

    sorted_keys = sorted(counts.keys(), key=lambda k: (-counts[k], display_names[k].lower()))
    return [{"tag": display_names[k], "count": counts[k]} for k in sorted_keys]


def render_card(book: dict) -> str:
    safe_title = html.escape(book["title"])
    safe_author = html.escape(book["author"])
    safe_href = urllib.parse.quote(book["href"], safe="/")
    tags = book.get("tags", [])

    if book["cover"]:
        cover_html = (
            f'<img src="{book["cover"]}" alt="{safe_title} cover" loading="lazy" '
            f'class="w-full h-full object-cover group-hover:scale-105 transition-transform duration-300">'
        )
    else:
        cover_html = (
            '<div class="fallback-cover w-full h-full flex flex-col items-center justify-center p-3 text-center '
            'bg-gradient-to-br from-slate-800 via-slate-900 to-indigo-950">'
            '<span class="text-[10px] font-bold uppercase tracking-widest text-indigo-400 mb-1.5">Study Deck</span>'
            f'<span class="font-serif text-xs sm:text-sm font-semibold text-slate-100 line-clamp-4">{safe_title}</span>'
            "</div>"
        )

    author_html = (
        f'<p class="text-[10px] font-semibold uppercase tracking-wider text-amber-400/90 truncate">{safe_author}</p>'
        if safe_author
        else ""
    )

    search_blob = " ".join([book["title"], book["author"], *tags]).lower()
    data_tags = "|".join(t.lower() for t in tags)

    return f"""
        <a href="{safe_href}"
           data-search="{html.escape(search_blob)}"
           data-tags="{html.escape(data_tags)}"
           data-added="{book['added_ts']}"
           data-title="{html.escape(book['title'].lower())}"
           class="book-card group bg-slate-900/75 border border-slate-800/90 hover:border-indigo-500/50 rounded-xl overflow-hidden shadow-md hover:shadow-indigo-950/40 transition flex flex-col">
            <div class="card-cover-wrap aspect-[3/4] w-full bg-slate-950 overflow-hidden border-b border-slate-800/80">
                {cover_html}
            </div>
            <div class="p-2.5 flex-1 flex flex-col justify-between gap-1">
                {author_html}
                <h2 class="font-serif text-xs sm:text-sm font-semibold text-slate-100 group-hover:text-indigo-300 leading-snug transition line-clamp-2">{safe_title}</h2>
            </div>
        </a>"""


def build_index():
    html_files = (
        [p for p in DECKS_DIR.glob("*.html") if p.name not in EXCLUDE_FILES]
        if DECKS_DIR.exists()
        else []
    )
    books = [extract_deck_metadata(p) for p in html_files]

    # Default initial order: GitHub availability date (newest first).
    books.sort(key=lambda b: (b["added_ts"], b["title"].lower()), reverse=True)

    tag_index_json = json.dumps(get_tag_index(books), ensure_ascii=False)
    cards_html = "\n".join(render_card(b) for b in books)
    count_label = f"{len(books)} Book{'s' if len(books) != 1 else ''}"

    index_html = f"""<!DOCTYPE html>
<html lang="en" class="dark">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Uj Bookshelf</title>
    <script src="https://cdn.tailwindcss.com"></script>
    <link rel="preconnect" href="https://fonts.googleapis.com">
    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
    <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Lora:wght@500;600&display=swap" rel="stylesheet">
    <script>
        tailwind.config = {{
            darkMode: 'class',
            theme: {{
                extend: {{
                    fontFamily: {{
                        sans: ['Inter', 'system-ui', 'sans-serif'],
                        serif: ['Lora', 'Georgia', 'serif'],
                    }}
                }}
            }}
        }}
    </script>
    <style>
        :root {{ color-scheme: dark; }}
        html.light {{ color-scheme: light; }}

        body {{ background-color: #0F172A; color: #F1F5F9; transition: background-color 0.2s ease, color 0.2s ease; }}

        /* Light Mode Overrides (No localStorage — toggled purely in memory) */
        html.light body {{ background-color: #f8fafc; color: #0f172a; }}
        html.light header {{ background-color: rgba(255, 255, 255, 0.92); border-bottom-color: #e2e8f0; }}
        html.light footer {{ border-top-color: #e2e8f0; }}
        html.light h1,
        html.light .book-card h2 {{ color: #0f172a; }}
        html.light .book-card:hover h2 {{ color: #4338ca; }}
        html.light #book-count,
        html.light #view-count-wrap {{ color: #475569; }}
        html.light #search,
        html.light #sort,
        html.light #btn-theme-toggle {{ background-color: #ffffff; border-color: #cbd5e1; color: #0f172a; }}
        html.light #search::placeholder {{ color: #64748b; }}
        html.light #btn-clear-search {{ color: #64748b; }}
        html.light #btn-clear-search:hover {{ color: #0f172a; background-color: #f1f5f9; }}
        html.light #sort option {{ background-color: #ffffff; color: #0f172a; }}
        html.light #btn-theme-toggle:hover {{ background-color: #f1f5f9; }}
        html.light #tag-dropdown {{ background-color: #ffffff; border-color: #cbd5e1; box-shadow: 0 12px 28px rgba(15, 23, 42, 0.14); }}
        html.light .tag-option {{ color: #1e293b; }}
        html.light .tag-option:hover,
        html.light .tag-option[aria-selected="true"] {{ background-color: #eef2ff; color: #3730a3; }}
        html.light .tag-option-prefix {{ color: #64748b; }}
        html.light .tag-option-count {{ color: #64748b; background-color: #f1f5f9; }}
        html.light .tag-dropdown-header {{ color: #64748b; border-bottom-color: #e2e8f0; }}
        html.light .book-card {{ background-color: #ffffff; border-color: #e2e8f0; box-shadow: 0 1px 3px rgba(15, 23, 42, 0.06); }}
        html.light .book-card:hover {{ border-color: #6366f1; box-shadow: 0 6px 16px rgba(79, 70, 229, 0.12); }}
        html.light .card-cover-wrap {{ background-color: #f1f5f9; border-bottom-color: #e2e8f0; }}
        html.light .fallback-cover {{ background: linear-gradient(135deg, #e2e8f0, #f8fafc, #e0e7ff); }}
        html.light .fallback-cover span:last-child {{ color: #0f172a; }}
        html.light .book-card p.text-amber-400\/90 {{ color: #b45309; }}
        html.light #disclaimer-btn {{ color: #475569; }}
        html.light #disclaimer-btn:hover {{ color: #0f172a; }}
        html.light #disclaimer-tooltip {{ background-color: #ffffff; border-color: #cbd5e1; color: #334155; }}
        html.light #disclaimer-tooltip p,
        html.light #disclaimer-tooltip span {{ color: #0f172a; }}
        html.light #disclaimer-tooltip ul {{ color: #334155; }}
        html.light #disclaimer-tooltip > div {{ border-top-color: #ffffff; }}
    </style>
</head>
<body class="min-h-screen flex flex-col font-sans antialiased">
    <header class="sticky top-0 z-20 bg-[#0F172A]/90 backdrop-blur-md border-b border-slate-800/80">
        <div class="max-w-7xl mx-auto px-4 sm:px-6 py-3 flex flex-wrap items-center justify-between gap-3">
            <div>
                <h1 class="font-serif text-lg sm:text-xl font-semibold text-slate-50">Uj Bookshelf</h1>
                <p class="text-xs text-slate-400 flex items-center gap-1.5">
                    <span id="book-count">{count_label}</span>
                    <span id="view-count-wrap" class="hidden">
                        <span class="opacity-60">|</span>
                        <a href="https://hits.sh/jnujjwal.github.io/Whatever/" target="_blank" rel="noopener noreferrer" id="view-count" class="hover:underline"></a>
                    </span>
                </p>
            </div>
            <div class="ml-auto w-full sm:w-auto flex items-center gap-2">
                <div id="search-wrap" class="relative flex-1 sm:w-64 md:w-72">
                    <input type="text" id="search" autocomplete="off"
                        role="combobox" aria-autocomplete="list" aria-expanded="false" aria-controls="tag-dropdown"
                        oninput="onSearchInput()" onfocus="openTagDropdown()" onkeydown="onSearchKeydown(event)"
                        placeholder="Search title, author, or tag:..."
                        class="w-full bg-slate-900 border border-slate-700/80 text-slate-200 placeholder-slate-500 text-xs sm:text-sm rounded-lg pl-3 pr-8 py-1.5 focus:outline-none focus:ring-2 focus:ring-indigo-500/60">
                    <button type="button" id="btn-clear-search" onclick="clearSearch()" aria-label="Clear search" title="Clear search"
                        class="hidden absolute right-1.5 top-1/2 -translate-y-1/2 w-5 h-5 rounded-full text-slate-400 hover:text-slate-100 hover:bg-slate-800 inline-flex items-center justify-center text-xs leading-none transition focus:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500/60">
                        ×
                    </button>
                    <div id="tag-dropdown" role="listbox"
                        class="hidden absolute left-0 right-0 top-full mt-1.5 bg-slate-900 border border-slate-700/90 rounded-xl shadow-2xl shadow-black/50 overflow-hidden z-40">
                        <div class="tag-dropdown-header px-3 py-1.5 border-b border-slate-800 text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                            Filter by Tag
                        </div>
                        <ul id="tag-dropdown-list" class="max-h-60 overflow-y-auto py-1"></ul>
                    </div>
                </div>
                <select id="sort" onchange="sortBooks()" aria-label="Sort books"
                    class="bg-slate-900 border border-slate-700/80 text-slate-200 text-xs sm:text-sm rounded-lg px-2.5 py-1.5 focus:outline-none focus:ring-2 focus:ring-indigo-500/60 cursor-pointer shrink-0">
                    <option value="newest">Newest</option>
                    <option value="oldest">Oldest</option>
                    <option value="title">Title A–Z</option>
                </select>
                <button type="button" id="btn-theme-toggle" onclick="toggleTheme()" aria-label="Switch to light mode" title="Toggle light / dark mode"
                    class="p-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700/80 text-slate-300 inline-flex items-center justify-center shrink-0 transition">
                    <svg id="icon-sun" class="w-4 h-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                        <circle cx="12" cy="12" r="4"></circle>
                        <path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41"></path>
                    </svg>
                    <svg id="icon-moon" class="w-4 h-4 hidden" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                        <path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"></path>
                    </svg>
                </button>
            </div>
        </div>
    </header>

    <main class="flex-1 w-full max-w-7xl mx-auto px-4 sm:px-6 py-5">
        <div id="grid" class="grid grid-cols-2 sm:grid-cols-4 md:grid-cols-5 lg:grid-cols-6 gap-3.5">
            {cards_html}
        </div>
        <p id="empty" class="hidden text-center text-sm text-slate-500 py-16">No matching books found.</p>
    </main>

    <footer class="border-t border-slate-800/80 mt-8">
        <div class="max-w-7xl mx-auto px-4 sm:px-6 py-4 text-center">
            <div id="disclaimer-wrap" class="relative inline-block group">
                <button type="button" id="disclaimer-btn" onclick="toggleDisclaimer(event)"
                    aria-expanded="false" aria-controls="disclaimer-tooltip"
                    class="text-xs text-slate-400 hover:text-slate-200 leading-relaxed underline decoration-dotted decoration-slate-600 underline-offset-4 cursor-pointer focus:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500/60 rounded px-1">
                    Disclaimer: This summary is compiled solely for personal self-study and knowledge gathering; all rights and credit belong to the respective authors and publishers.
                </button>
                <div id="disclaimer-tooltip" role="tooltip"
                    class="invisible opacity-0 group-hover:visible group-hover:opacity-100 group-focus-within:visible group-focus-within:opacity-100 transition-opacity duration-200 absolute bottom-full left-1/2 -translate-x-1/2 mb-2.5 w-72 sm:w-96 p-3.5 text-left text-[11px] leading-relaxed text-slate-200 bg-slate-900 border border-slate-700/90 rounded-xl shadow-xl z-30">
                    <p class="font-semibold text-slate-100 mb-1.5">Copyright & Ownership Notice</p>
                    <ul class="space-y-1 text-slate-300 list-disc pl-4">
                        <li><span class="text-slate-100 font-medium">Non-Commercial:</span> Free, ad-free, and created solely for personal study.</li>
                        <li><span class="text-slate-100 font-medium">Unofficial:</span> Not affiliated with, endorsed, or sponsored by any author or publisher.</li>
                        <li><span class="text-slate-100 font-medium">Not a Substitute:</span> Please purchase the original books to support the authors.</li>
                        <li><span class="text-slate-100 font-medium">Trademarks & Covers:</span> Book titles, trademarks, and cover artwork belong to their respective owners.</li>
                        <li><span class="text-slate-100 font-medium">Removal Requests:</span> If you are a rights holder and want content removed, please reach out for prompt takedown.</li>
                    </ul>
                    <div class="absolute top-full left-1/2 -translate-x-1/2 -mt-px border-8 border-transparent border-t-slate-900"></div>
                </div>
            </div>
        </div>
    </footer>

    <script>
        const TOTAL_BOOKS = {len(books)};
        const ALL_TAGS = {tag_index_json};
        let activeSuggestionIndex = -1;
        let currentSuggestions = [];

        function escapeHtml(str) {{
            return String(str ?? '')
                .replace(/&/g, '&amp;')
                .replace(/</g, '&lt;')
                .replace(/>/g, '&gt;')
                .replace(/"/g, '&quot;')
                .replace(/'/g, '&#39;');
        }}

        function toggleTheme() {{
            const html = document.documentElement;
            const isLight = html.classList.toggle('light');
            html.classList.toggle('dark', !isLight);
            const sun = document.getElementById('icon-sun');
            const moon = document.getElementById('icon-moon');
            const btn = document.getElementById('btn-theme-toggle');
            if (sun && moon) {{
                sun.classList.toggle('hidden', isLight);
                moon.classList.toggle('hidden', !isLight);
            }}
            if (btn) btn.setAttribute('aria-label', isLight ? 'Switch to dark mode' : 'Switch to light mode');
        }}

        function updateClearButton() {{
            const input = document.getElementById('search');
            const clearBtn = document.getElementById('btn-clear-search');
            if (clearBtn) clearBtn.classList.toggle('hidden', !input.value);
        }}

        function clearSearch() {{
            const input = document.getElementById('search');
            input.value = '';
            updateClearButton();
            closeTagDropdown();
            filterBooks();
            input.focus();
        }}

        function getMatchingTags(rawQuery) {{
            const q = rawQuery.toLowerCase().trim();
            if (!ALL_TAGS.length) return [];
            const term = q.startsWith('tag:') ? q.slice(4).trim() : q;
            if (!term) return ALL_TAGS.slice(0, 8);
            return ALL_TAGS.filter(item => item.tag.toLowerCase().includes(term)).slice(0, 8);
        }}

        function renderTagDropdown(matches) {{
            const dropdown = document.getElementById('tag-dropdown');
            const list = document.getElementById('tag-dropdown-list');
            const input = document.getElementById('search');
            currentSuggestions = matches;
            activeSuggestionIndex = -1;

            if (!matches.length) {{
                dropdown.classList.add('hidden');
                input.setAttribute('aria-expanded', 'false');
                return;
            }}

            list.innerHTML = matches.map((item, idx) => {{
                const safeTag = escapeHtml(item.tag);
                const noun = item.count === 1 ? 'book' : 'books';
                return `
                    <li>
                        <button type="button" role="option" aria-selected="false" data-idx="${{idx}}"
                            onclick="selectTagSuggestion(${{idx}})"
                            class="tag-option w-full px-3 py-2 text-left text-xs flex items-center justify-between gap-2 text-slate-200 hover:bg-indigo-600/20 hover:text-indigo-200 transition">
                            <span class="truncate"><span class="tag-option-prefix text-slate-500 mr-0.5">tag:</span>${{safeTag}}</span>
                            <span class="tag-option-count shrink-0 px-1.5 py-0.5 rounded bg-slate-800 text-[10px] text-slate-400">${{item.count}} ${{noun}}</span>
                        </button>
                    </li>`;
            }}).join('');

            dropdown.classList.remove('hidden');
            input.setAttribute('aria-expanded', 'true');
        }}

        function openTagDropdown() {{
            const q = document.getElementById('search').value;
            renderTagDropdown(getMatchingTags(q));
        }}

        function closeTagDropdown() {{
            const dropdown = document.getElementById('tag-dropdown');
            const input = document.getElementById('search');
            dropdown.classList.add('hidden');
            input.setAttribute('aria-expanded', 'false');
            activeSuggestionIndex = -1;
        }}

        function updateActiveSuggestion() {{
            const options = document.querySelectorAll('#tag-dropdown-list .tag-option');
            options.forEach((opt, idx) => {{
                const isSelected = idx === activeSuggestionIndex;
                opt.setAttribute('aria-selected', String(isSelected));
                opt.classList.toggle('bg-indigo-600/25', isSelected);
                opt.classList.toggle('text-indigo-200', isSelected);
                if (isSelected) opt.scrollIntoView({{ block: 'nearest' }});
            }});
        }}

        function selectTagSuggestion(idx) {{
            const item = currentSuggestions[idx];
            if (!item) return;
            const input = document.getElementById('search');
            input.value = `tag:${{item.tag}}`;
            updateClearButton();
            closeTagDropdown();
            filterBooks();
        }}

        function onSearchInput() {{
            updateClearButton();
            filterBooks();
            openTagDropdown();
        }}

        function onSearchKeydown(event) {{
            const dropdown = document.getElementById('tag-dropdown');
            const isOpen = !dropdown.classList.contains('hidden');

            if (event.key === 'Escape') {{
                closeTagDropdown();
                return;
            }}
            if (!isOpen || !currentSuggestions.length) return;

            if (event.key === 'ArrowDown') {{
                event.preventDefault();
                activeSuggestionIndex = (activeSuggestionIndex + 1) % currentSuggestions.length;
                updateActiveSuggestion();
            }} else if (event.key === 'ArrowUp') {{
                event.preventDefault();
                activeSuggestionIndex = (activeSuggestionIndex - 1 + currentSuggestions.length) % currentSuggestions.length;
                updateActiveSuggestion();
            }} else if (event.key === 'Enter' && activeSuggestionIndex >= 0) {{
                event.preventDefault();
                selectTagSuggestion(activeSuggestionIndex);
            }}
        }}

        function sortBooks() {{
            const mode = document.getElementById('sort').value;
            const grid = document.getElementById('grid');
            const cards = Array.from(grid.querySelectorAll('.book-card'));

            cards.sort((a, b) => {{
                const ta = Number(a.dataset.added || 0);
                const tb = Number(b.dataset.added || 0);
                const na = a.dataset.title || '';
                const nb = b.dataset.title || '';

                if (mode === 'oldest') return (ta - tb) || na.localeCompare(nb);
                if (mode === 'title') return na.localeCompare(nb);
                return (tb - ta) || na.localeCompare(nb); // newest
            }});

            cards.forEach(card => grid.appendChild(card));
        }}

        function filterBooks() {{
            const q = document.getElementById('search').value.toLowerCase().trim();
            const isTagQuery = q.startsWith('tag:');
            const tagTerm = isTagQuery ? q.slice(4).trim() : '';
            let visible = 0;

            document.querySelectorAll('.book-card').forEach(card => {{
                let show = true;
                if (isTagQuery) {{
                    const cardTags = card.dataset.tags ? card.dataset.tags.split('|') : [];
                    show = !tagTerm || cardTags.some(t => t.includes(tagTerm));
                }} else if (q) {{
                    show = (card.dataset.search || '').includes(q);
                }}

                card.classList.toggle('hidden', !show);
                if (show) visible++;
            }});

            document.getElementById('empty').classList.toggle('hidden', visible > 0);
            const countEl = document.getElementById('book-count');
            if (countEl) {{
                const noun = visible === 1 ? 'Book' : 'Books';
                countEl.textContent = q
                    ? `${{visible}} of ${{TOTAL_BOOKS}} ${{noun}}`
                    : `${{TOTAL_BOOKS}} ${{TOTAL_BOOKS === 1 ? 'Book' : 'Books'}}`;
            }}
        }}

        async function loadViewCount() {{
            try {{
                const res = await fetch('https://hits.sh/jnujjwal.github.io/Whatever.svg?label=views');
                if (!res.ok) return;
                const svg = await res.text();
                const matches = [...svg.matchAll(/<text[^>]*>\s*([^<]+?)\s*<\/text>/g)];
                const countText = matches.length ? matches[matches.length - 1][1].trim() : '';
                if (!countText) return;
                const num = Number(countText.replace(/,/g, ''));
                const label = (!Number.isNaN(num) && num === 1) ? 'View' : 'Views';
                const el = document.getElementById('view-count');
                const wrap = document.getElementById('view-count-wrap');
                if (el && wrap) {{
                    el.textContent = `${{countText}} ${{label}}`;
                    wrap.classList.remove('hidden');
                }}
            }} catch (e) {{
                // Offline or blocked — leave hidden
            }}
        }}

        function toggleDisclaimer(event) {{
            event.stopPropagation();
            const btn = document.getElementById('disclaimer-btn');
            const tip = document.getElementById('disclaimer-tooltip');
            const isOpen = tip.classList.contains('!visible');
            tip.classList.toggle('!visible', !isOpen);
            tip.classList.toggle('!opacity-100', !isOpen);
            btn.setAttribute('aria-expanded', String(!isOpen));
        }}

        document.addEventListener('click', (event) => {{
            const searchWrap = document.getElementById('search-wrap');
            if (searchWrap && !searchWrap.contains(event.target)) {{
                closeTagDropdown();
            }}
            const wrap = document.getElementById('disclaimer-wrap');
            if (wrap && !wrap.contains(event.target)) {{
                const tip = document.getElementById('disclaimer-tooltip');
                const btn = document.getElementById('disclaimer-btn');
                tip.classList.remove('!visible', '!opacity-100');
                btn.setAttribute('aria-expanded', 'false');
            }}
        }});

        loadViewCount();
    </script>
</body>
</html>
"""
    OUTPUT_FILE.write_text(index_html, encoding="utf-8")
    print(f"Generated {OUTPUT_FILE} with {len(books)} book(s).")


if __name__ == "__main__":
    build_index()
