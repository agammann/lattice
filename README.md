# Lattice

Lattice helps authors track the source passages behind lessons and guides. Import a source, anchor a card to a unique passage, and compare the evidence when you import a revision. Lattice stores source versions, cards, and review history in a local SQLite file. It needs Python 3.10 or newer and uses only the standard library.

A lesson quotes `red` from the [first edition](examples/course-v1.txt). The [next edition](examples/course-v2.txt) says `amber`. Lattice flags the passage as **changed** and shows `amber` for review. The lesson still says `red` until you edit it.

**[Review the red-to-amber change](https://project-demos.alx21.chatgpt.site/lattice/)** · [Demo source](https://github.com/agammann/lattice/blob/main/docs/try-it.html)

## Local review screen

Run `python app.py` from this directory, then open `http://127.0.0.1:8765` in a browser on the same computer. Stop the server with Ctrl+C. The server binds to loopback on a trusted computer. Local use is single-user. The default database is `lattice.sqlite3` in the directory where you run the command. Use `python app.py --db review.sqlite3` to open a separate project.

In an empty project, choose **Load sample course and review a change**. This saves the two bundled course versions and one card in the current database. Compare `red` with `amber`, then continue at step 4. For your own material, start with step 1 in a separate project.

1. Enter a source name and paste text or choose a UTF-8 text file. Select **Save source version**.
2. Select that source and add a card. Copy a passage that occurs exactly once, using **View latest source** to inspect the text.
3. Save a revised source under the same name. Compare **Original passage** and **Latest candidate** in the review queue. You can try this with `examples/course-v1.txt` and `examples/course-v2.txt` using `red` as the anchor.
4. Open **Review or edit card** to save edits and record a note for the displayed version. Lattice keeps prior card text and saved notes. Unsaved drafts stay in the current tab while you filter or save the other form. Save review notes before importing a new source version.
5. Choose **Export evidence** to download a JSON copy of the source texts, cards, versions and history. Store it with the same care as the source material.

The browser screen accepts plain text and limits each request to 2 MB. Use the CLI for basic HTML extraction.

## Try the CLI

Run these commands from this directory with a fresh database and an unused export path. If your Python command is `python3`, use it in place of `python`.

```sh
python lattice.py --db demo.sqlite3 import course examples/course-v1.txt
python lattice.py --db demo.sqlite3 card course "First lesson" "The example says red." red
python lattice.py --db demo.sqlite3 import course examples/course-v2.txt
python lattice.py --db demo.sqlite3 queue
# Expect "status": "changed", "old_passage": "red" and "candidate": "amber".
# Check the candidate against the revised source before recording your review.
python lattice.py --db demo.sqlite3 review 1 "Checked against the revised source; lesson needs editing."
python lattice.py --db demo.sqlite3 export evidence.json
python -m unittest -v
```

In `evidence.json`, `reviews` contains your note for version 2, while the card in `cards` still says `The example says red.` To edit that same card, run `python app.py --db demo.sqlite3` and open `http://127.0.0.1:8765`. Change `red` to `amber` with **Save card edits**, then choose **Export evidence**. In the new export, `cards` shows the updated text and `card_revisions` keeps the old text.

The `queue` command prints one line to stderr with the number awaiting review and the first edge to inspect. Only changed or unresolvable passages without a review for the latest version count as pending. Redirect stdout to save the full JSON array, including unchanged and reviewed passages.

Use `python lattice.py --help` and subcommand `--help` for options. A source name identifies successive versions. Anchor text must occur exactly once in the latest version at creation, counting overlaps. Each card has one anchor. Create separate cards for multiple dependencies. Review notes acknowledge a specific source version and preserve the original anchor and card text. CLI export requires an unused path and protects existing files, including the database. The JSON includes complete source texts, cards, edges, versions and review history.

## Interpretation and limitations

`unchanged` means the source is identical or the quote still occurs exactly once with no detected context conflict. Lattice checks up to 32 characters on each side, stopping at a line break or `.`, `!` or `?`. If a nearby word or phrase adjoining the quote is unique in both versions but now points elsewhere, the passage is `unresolvable`. For example, changing “Stop: red. Go: green.” to “Stop: amber. Go: red.” sends `red` for review. Moving the intact sentence can leave it unchanged. Rewritten or repeated context can escape detection, so check meaning manually.

`changed` is a tentative candidate between unique nearby text fragments. Unrelated text can form the same boundaries, so inspect the candidate. `unresolvable` means Lattice could not relocate the passage conservatively. Review a deleted, repeated, or relocated passage against the full source before updating a lesson.

Keep separate database files and backups for separate projects. The workflow excludes concurrent edits, migration between schema versions, re-anchoring and JSON import. Basic HTML extraction may omit visual meaning. Extract text separately from PDFs and scans. Source refresh is manual.

## Related tools

For web change monitoring, see [changedetection.io](https://github.com/dgtlmoon/changedetection.io) and [Visualping](https://help.visualping.io/en/articles/14476033). For requirements and documentation traceability, see [StrictDoc](https://github.com/strictdoc-project/strictdoc).

## License

MIT. Original implementation uses the Python standard library.


