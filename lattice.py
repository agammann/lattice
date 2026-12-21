import argparse, html.parser, json, re, sqlite3, sys
from pathlib import Path
from contextlib import nullcontext

SCHEMA = """
CREATE TABLE IF NOT EXISTS sources(id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL);
CREATE TABLE IF NOT EXISTS versions(id INTEGER PRIMARY KEY, source_id INTEGER NOT NULL REFERENCES sources(id), text TEXT NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS cards(id INTEGER PRIMARY KEY, title TEXT NOT NULL, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS edges(id INTEGER PRIMARY KEY, card_id INTEGER NOT NULL REFERENCES cards(id), version_id INTEGER NOT NULL REFERENCES versions(id), start INTEGER NOT NULL, end INTEGER NOT NULL, quote TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS reviews(id INTEGER PRIMARY KEY, edge_id INTEGER NOT NULL REFERENCES edges(id), version_id INTEGER NOT NULL REFERENCES versions(id), status TEXT NOT NULL, note TEXT NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS card_revisions(id INTEGER PRIMARY KEY, card_id INTEGER NOT NULL REFERENCES cards(id), title TEXT NOT NULL, body TEXT NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP);
"""


class TextHTML(html.parser.HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.hidden += 1
        elif tag in ("p", "div", "br", "li", "h1", "h2", "h3"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self.hidden:
            self.hidden -= 1
        elif tag in ("p", "div", "li", "h1", "h2", "h3"):
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def read_source(path):
    p = Path(path)
    if p.suffix.lower() == ".pdf":
        raise ValueError("PDF is not supported; extract text yourself first")
    text = p.read_text(encoding="utf-8")
    if p.suffix.lower() in (".html", ".htm"):
        parser = TextHTML()
        parser.feed(text)
        text = "".join(parser.parts)
    if not text.strip():
        raise ValueError("source is empty")
    return text


def connect(path):
    db = sqlite3.connect(path)
    try:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        # SQLite can mistake a one-byte file for an empty project.
        # A nonempty SQLite file must at least contain its 100-byte header.
        filename = db.execute("PRAGMA database_list").fetchone()["file"]
        if filename and 0 < Path(filename).stat().st_size < 100:
            raise sqlite3.DatabaseError("file is not a database")
        with db:
            db.executescript("BEGIN;\n" + SCHEMA)
    except (sqlite3.Error, OSError) as exc:
        db.close()
        raise sqlite3.DatabaseError(f"Cannot open database: {exc}. Check the --db path.") from exc
    return db


def add_source(db, name, text, *, commit=True):
    if not name.strip():
        raise ValueError("Source name is required")
    db.execute("INSERT OR IGNORE INTO sources(name) VALUES (?)", (name,))
    sid = db.execute("SELECT id FROM sources WHERE name=?", (name,)).fetchone()["id"]
    with db if commit else nullcontext():
        return db.execute(
            "INSERT INTO versions(source_id,text) VALUES (?,?)", (sid, text)
        ).lastrowid


def unique_offset(text, passage):
    if not passage:
        return None
    start = text.find(passage)
    if start < 0 or text.find(passage, start + 1) >= 0:
        return None
    return start


def validate_card(title, body):
    if not all(isinstance(value, str) and value.strip() for value in (title, body)):
        raise ValueError("Title and card text are required")


def add_card(db, source, title, body, quote, *, commit=True):
    validate_card(title, body)
    v = db.execute(
        "SELECT v.* FROM versions v JOIN sources s ON s.id=v.source_id WHERE s.name=? ORDER BY v.id DESC LIMIT 1",
        (source,),
    ).fetchone()
    if not v:
        raise ValueError("unknown source")
    start = unique_offset(v["text"], quote)
    if start is None:
        raise ValueError("passage must occur exactly once in the latest source")
    with db if commit else nullcontext():
        card = db.execute("INSERT INTO cards(title,body) VALUES (?,?)", (title, body)).lastrowid
        return db.execute(
            "INSERT INTO edges(card_id,version_id,start,end,quote) VALUES (?,?,?,?,?)",
            (card, v["id"], start, start + len(quote), quote),
        ).lastrowid


def displaced_context(old, new, boundary, latest, side):
    # Grow outwards by words to avoid matching a stray letter elsewhere.
    left = side == "left"
    nearby = old[max(0, boundary - 32) : boundary][::-1] if left else old[boundary : boundary + 32]
    fragment = re.split(r"[.!?\r\n]", nearby, maxsplit=1)[0]
    for word in re.finditer(r"\w+", fragment):
        probe = fragment[: word.end()]
        if left:
            probe = probe[::-1]
        if unique_offset(old, probe) is None:
            continue
        offset = unique_offset(new, probe)
        if offset is not None:
            return offset != (latest - len(probe) if left else latest)
    return False


def classify(old, new, start, end):
    quote = old[start:end]
    if old == new:
        return "unchanged", quote
    if quote in new:
        offset = unique_offset(new, quote)
        if (
            offset is None
            or displaced_context(old, new, start, offset, "left")
            or displaced_context(old, new, end, offset + len(quote), "right")
        ):
            return "unresolvable", None
        return "unchanged", quote

    # Use the nearest unique matching text on each side of the original passage.
    left = (old[start - size : start] for size in range(1, min(start, 32) + 1))
    right = (old[end : end + size] for size in range(1, min(len(old) - end, 32) + 1))
    before = next(
        (
            offset + len(probe)
            for probe in left
            if (offset := unique_offset(new, probe)) is not None
        ),
        None,
    )
    after = next(
        (offset for probe in right if (offset := unique_offset(new, probe)) is not None), None
    )
    if before is not None and after is not None and before <= after:
        return "changed", new[before:after]
    return "unresolvable", None


def queue(db):
    rows = db.execute("""SELECT e.*,c.title,c.body,v.text old,s.name source,
      latest.id latest_id,latest.text latest
      FROM edges e JOIN cards c ON c.id=e.card_id
      JOIN versions v ON v.id=e.version_id JOIN sources s ON s.id=v.source_id
      JOIN versions latest ON latest.id=(SELECT max(id) FROM versions WHERE source_id=s.id)
      ORDER BY e.id""")
    result = []
    for r in rows:
        state, candidate = classify(r["old"], r["latest"], r["start"], r["end"])
        review = db.execute(
            "SELECT status,note,created FROM reviews WHERE edge_id=? AND version_id=? ORDER BY id DESC LIMIT 1",
            (r["id"], r["latest_id"]),
        ).fetchone()
        result.append(
            dict(
                edge=r["id"],
                title=r["title"],
                body=r["body"],
                source=r["source"],
                baseline_version=r["version_id"],
                latest_version=r["latest_id"],
                status=state,
                old_passage=r["quote"],
                candidate=candidate,
                review=dict(review) if review else None,
            )
        )
    return result


def export_evidence(db):
    data = {"format": "lattice-evidence", "version": 1}
    for table in ("sources", "versions", "cards", "edges", "reviews", "card_revisions"):
        data[table] = [dict(row) for row in db.execute(f"SELECT * FROM {table}")]
    data["queue"] = queue(db)
    return data


def passage_preview(text):
    if text is None:
        return "unresolvable"
    return json.dumps(text[:32]) + ("..." if len(text) > 32 else "")


def main(argv=None):
    p = argparse.ArgumentParser(description="Track source passages used by authored cards.")
    p.add_argument("--db", default="lattice.sqlite3")
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("import")
    a.add_argument("source")
    a.add_argument("file")
    a = sub.add_parser("card")
    a.add_argument("source")
    a.add_argument("title")
    a.add_argument("body")
    a.add_argument("passage")
    sub.add_parser("queue")
    a = sub.add_parser("review")
    a.add_argument("edge", type=int)
    a.add_argument("note")
    a = sub.add_parser("export")
    a.add_argument("file")
    args = p.parse_args(argv)
    db = None
    try:
        db = connect(args.db)
        if args.cmd == "import":
            print("version", add_source(db, args.source, read_source(args.file)))
        elif args.cmd == "card":
            print("edge", add_card(db, args.source, args.title, args.body, args.passage))
        elif args.cmd == "queue":
            rows = queue(db)
            pending = [r for r in rows if r["status"] != "unchanged" and r["review"] is None]
            changed = sum(r["status"] == "changed" for r in pending)
            hint = f"Queue: {len(pending)} of {len(rows)} awaiting review"
            if pending:
                first = pending[0]
                hint += f" ({changed} changed, {len(pending) - changed} unresolvable)."
                hint += f" Start with edge {first['edge']} (unreviewed)"
                hint += f" {passage_preview(first['old_passage'])} -> {passage_preview(first['candidate'])}"
            print(hint + ".", file=sys.stderr)
            print(json.dumps(rows, indent=2, ensure_ascii=False))
        elif args.cmd == "review":
            if not args.note.strip():
                raise ValueError("review note cannot be empty")
            row = next((r for r in queue(db) if r["edge"] == args.edge), None)
            if not row:
                raise ValueError("unknown edge")
            with db:
                db.execute(
                    "INSERT INTO reviews(edge_id,version_id,status,note) VALUES (?,?,?,?)",
                    (args.edge, row["latest_version"], row["status"], args.note),
                )
            print("review recorded; baseline evidence retained")
        else:
            data = export_evidence(db)
            with Path(args.file).open("x", encoding="utf-8") as output:
                json.dump(data, output, indent=2, ensure_ascii=False)
                output.write("\n")
            print("exported", args.file)
    except (ValueError, OSError, sqlite3.Error) as e:
        p.exit(2, f"error: {e}\n")
    finally:
        if db is not None:
            db.close()


if __name__ == "__main__":
    main()





