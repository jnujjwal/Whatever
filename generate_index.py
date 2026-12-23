import html
import re
import subprocess
import urllib.parse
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
    # Fallback to local file modification time if untracked or git is unavailable
    return int(file_path.stat().st_mtime)


def extract_deck_metadata(file_path: Path) -> dict:
    content = file_path.read_text(encoding="utf-8", errors="ignore")

    # 1. Extract embedded Base64 cover from `const BOOK_COVER = "...";`
    cover_match = re.search(
        r'const\s+BOOK_COVER\s*=\s*["\'](data:image/[^"\']+)["\']\s*;',
        content,
    )
    cover = cover_match.group(1) if cover_match else ""

    # 2. Extract Book Title (prefer <h1>, fallback to <title>)
    title_match = re.search(r"<h1[^>]*>(.*?)</h1>", content, re.DOTALL | re.IGNORECASE)
    if not title_match:
        title_match = re.search(r"<title[^>]*>(.*?)</title>", content, re.DOTALL | re.IGNORECASE)

    raw_title = title_match.group(1) if title_match else file_path.stem.replace("-", " ")
    title = html.unescape(re.sub(r"<[^>]+>", "", raw_title)).strip()
    # Strip "— 2×2 Study Slide Deck" or similar suffixes
    title = re.sub(r"\s*[—–\-|]\s*2[×x]2\s+Study\s+Slide\s+Deck\s*$", "", title, flags=re.IGNORECASE).strip()

    # 3. Extract Author (from the amber-400/90 span in <header>)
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

    return {
        "href": file_path.as_posix(),
        "title": title,
        "author": author,
        "cover": cover,
        "added_ts": get_git_added_timestamp(file_path),
    }


def render_card(book: dict) -> str:
    safe_title = html.escape(book["title"])
    safe_author = html.escape(book["author"])
    safe_href = urllib.parse.quote(book["href"], safe="/")

    if book["cover"]:
        cover_html = (
            f'<img src="{book["cover"]}" alt="{safe_title} cover" loading="lazy" '
            f'class="w-full h-full object-cover group-hover:scale-105 transition-transform duration-300">'
        )
    else:
        cover_html = (
            '<div class="w-full h-full flex flex-col items-center justify-center p-3 text-center '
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

    return f"""
        <a href="{safe_href}" data-search="{html.escape((book['title'] + ' ' + book['author']).lower())}"
           class="book-card group bg-slate-900/75 border border-slate-800/90 hover:border-indigo-500/50 rounded-xl overflow-hidden shadow-md hover:shadow-indigo-950/40 transition flex flex-col">
            <div class="aspect-[3/4] w-full bg-slate-950 overflow-hidden border-b border-slate-800/80">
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

    # Sort by GitHub availability date (newest first).
    # Change reverse=True to reverse=False if you prefer oldest first.
    books.sort(key=lambda b: (b["added_ts"], b["title"].lower()), reverse=True)

    cards_html = "\n".join(render_card(b) for b in books)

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
        body {{ background-color: #0F172A; color: #F1F5F9; }}
    </style>
</head>
<body class="min-h-screen font-sans antialiased">
    <header class="sticky top-0 z-20 bg-[#0F172A]/90 backdrop-blur-md border-b border-slate-800/80">
        <div class="max-w-7xl mx-auto px-4 sm:px-6 py-3 flex flex-wrap items-center justify-between gap-3">
            <div>
                <h1 class="font-serif text-lg sm:text-xl font-semibold text-slate-50">Uj Bookshelf</h1>
                <p class="text-xs text-slate-400">{len(books)} Book{'s' if len(books) != 1 else ''}</p>
            </div>
            <div class="ml-auto w-full sm:w-64">
                <input type="text" id="search" oninput="filterBooks()" placeholder="Search by title or author..."
                    class="w-full bg-slate-900 border border-slate-700/80 text-slate-200 placeholder-slate-500 text-xs sm:text-sm rounded-lg px-3 py-1.5 focus:outline-none focus:ring-2 focus:ring-indigo-500/60">
            </div>
        </div>
    </header>

    <main class="max-w-7xl mx-auto px-4 sm:px-6 py-5">
        <div id="grid" class="grid grid-cols-2 sm:grid-cols-4 md:grid-cols-5 lg:grid-cols-6 gap-3.5">
            {cards_html}
        </div>
        <p id="empty" class="hidden text-center text-sm text-slate-500 py-16">No matching books found.</p>
    </main>

    <script>
        function filterBooks() {{
            const q = document.getElementById('search').value.toLowerCase().trim();
            let visible = 0;
            document.querySelectorAll('.book-card').forEach(card => {{
                const match = !q || card.dataset.search.includes(q);
                card.classList.toggle('hidden', !match);
                if (match) visible++;
            }});
            document.getElementById('empty').classList.toggle('hidden', visible > 0);
        }}
    </script>
</body>
</html>
"""
    OUTPUT_FILE.write_text(index_html, encoding="utf-8")
    print(f"Generated {OUTPUT_FILE} with {len(books)} book(s).")


if __name__ == "__main__":
    build_index()
