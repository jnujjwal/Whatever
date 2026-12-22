import html
import json
import os
import re
import urllib.parse
import urllib.request

IGNORE_FILES = {"index.html"}
IGNORE_DIRS = {".git", ".github", "node_modules"}


def extract_title(filepath):
    """Extract title from HTML <title> tag, or fall back to the filename."""
    try:
        with open(filepath, "r", encoding="utf-8", errors="ignore") as f:
            content = f.read(4096)
        match = re.search(r"<title>(.*?)</title>", content, re.IGNORECASE | re.DOTALL)
        if match:
            title = html.unescape(match.group(1)).strip()
            if title:
                return title
    except Exception:
        pass
    name = os.path.splitext(os.path.basename(filepath))[0]
    return name.replace("-", " ").replace("_", " ").title()


def fetch_cover_url(title):
    """Query Open Library API for a book cover image URL."""
    query = urllib.parse.quote(title)
    url = f"https://openlibrary.org/search.json?title={query}&limit=1"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "BookshelfIndexBot/1.0"})
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            docs = data.get("docs", [])
            if docs and "cover_i" in docs[0]:
                cover_id = docs[0]["cover_i"]
                return f"https://covers.openlibrary.org/b/id/{cover_id}-M.jpg"
    except Exception:
        pass
    return None


def find_books():
    """Find all HTML files in the repository (excluding index.html)."""
    books = []
    for root, dirs, files in os.walk("."):
        dirs[:] = [d for d in dirs if d not in IGNORE_DIRS and not d.startswith(".")]
        for filename in sorted(files):
            if filename.endswith(".html") and filename not in IGNORE_FILES:
                rel_path = os.path.relpath(os.path.join(root, filename), ".")
                rel_path = rel_path.replace(os.sep, "/")
                title = extract_title(rel_path)
                cover = fetch_cover_url(title)
                books.append({"title": title, "path": rel_path, "cover": cover})
    return sorted(books, key=lambda b: b["title"].lower())


def build_html(books):
    cards = []
    for book in books:
        safe_title = html.escape(book["title"])
        safe_path = urllib.parse.quote(book["path"])
        if book["cover"]:
            img_tag = f'<img src="{book["cover"]}" alt="{safe_title} cover" loading="lazy">'
        else:
            img_tag = f'<div class="placeholder">{safe_title}</div>'

        cards.append(
            f"""        <a class="card" href="{safe_path}">
            <div class="cover">{img_tag}</div>
            <div class="title">{safe_title}</div>
        </a>"""
        )

    cards_html = "\n".join(cards) if cards else "<p>No books added yet.</p>"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>My Bookshelf</title>
    <style>
        body {{
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            background: #0f172a;
            color: #e2e8f0;
            margin: 0;
            padding: 2rem;
        }}
        h1 {{
            max-width: 1000px;
            margin: 0 auto 2rem;
            font-size: 1.75rem;
            font-weight: 600;
        }}
        .grid {{
            display: grid;
            grid-template-columns: repeat(auto-fill, minmax(160px, 1fr));
            gap: 1.5rem;
            max-width: 1000px;
            margin: 0 auto;
        }}
        .card {{
            text-decoration: none;
            color: inherit;
            display: flex;
            flex-direction: column;
            border-radius: 8px;
            padding: 0.5rem;
            transition: transform 0.2s ease, background 0.2s ease;
        }}
        .card:hover {{
            transform: translateY(-4px) scale(1.02);
            background: #1e293b;
        }}
        .cover {{
            aspect-ratio: 2 / 3;
            background: #1e293b;
            border-radius: 6px;
            overflow: hidden;
            display: flex;
            align-items: center;
            justify-content: center;
            margin-bottom: 0.75rem;
        }}
        .cover img {{
            width: 100%;
            height: 100%;
            object-fit: cover;
        }}
        .placeholder {{
            padding: 1rem;
            text-align: center;
            font-size: 0.9rem;
            color: #94a3b8;
        }}
        .title {{
            font-size: 0.95rem;
            font-weight: 500;
            line-height: 1.3;
        }}
    </style>
</head>
<body>
    <h1>My Bookshelf</h1>
    <div class="grid">
{cards_html}
    </div>
</body>
</html>
"""


if __name__ == "__main__":
    books = find_books()
    with open("index.html", "w", encoding="utf-8") as f:
        f.write(build_html(books))
    print(f"Generated index.html with {len(books)} book(s).")
