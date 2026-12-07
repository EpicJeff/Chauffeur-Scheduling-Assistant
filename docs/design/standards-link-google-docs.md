# Standards link: read Google Docs (bug fix)

## The bug

Adding a Google Docs standards link to a class says "not found". The reader
fetches the link exactly as pasted, so a Docs `/edit` link returns the editor
page (a script shell with no text), and nothing is found. The Canvas link
reader already turns Docs, Slides, Sheets and Drive links into their plain
export, but the standards reader does not use it.

Measured against the two links tried (both public, both export as text):

| Link | Export without tab | Export with the picked tab |
|---|---|---|
| NC K-12 Science standards | 184 KB, every grade | 8.8 KB, Sixth Grade only |
| Grade 6 Science support document | 154 KB | 154 KB (single tab) |

Two more problems sit behind the first:

1. **The picked tab is dropped.** Without `tab=`, the first link gives every
   grade from K to 12, so the class would get other grades' standards.
2. **Long documents are cut at 60,000 characters.** The support document is
   154 KB, so most of it would never be read. Its chunks are also read one
   after another, so a long read takes minutes.

## The fix

1. **One link rewrite, shared.** Move the Docs/Slides/Sheets/Drive rewrite in
   the Canvas reader into one helper and call it from both readers. For a Docs
   link it keeps the `tab=` id from the pasted link (`tab=t.<id>`, checked
   against a strict pattern), so the export holds only the picked tab. The
   Canvas reader keeps today's behaviour, plus the tab.
2. **Same sign-in guard.** If an export comes back as a web page or a Google
   sign-in, the standards card says the link is not public ("refused"), not
   "not found".
3. **Read the whole document.** Raise the cap from 60,000 to 240,000
   characters (covers both documents with room to spare) and read the
   12,000-character chunks four at a time. The read still saves nothing
   unless every chunk succeeds, and a failed read keeps the old standards.
4. **Keep to the student's grade.** The split step is also told the student's
   grade when it is set. If the document covers several grades it keeps only
   that grade's standards; a single-grade document is unaffected. This makes a
   whole K-12 link (no tab picked) still give the right standards.

## Cost

The support document is 13 chunks: 13 heavy-model calls per read (about
40k input tokens), only when a parent adds or refreshes the link. Today's
link reads are at most 5 calls. The tab link is one call. These are
parent-tapped reads and stay outside the daily automatic cap, as now.

## Out of scope

- Changing how standards are matched to units.
- Private documents: they still need to be shared as "anyone with the link".

## Tests

- The rewrite helper: Docs with and without `tab=`, a bad tab value dropped,
  `/u/0/` links, Slides, Sheets, Drive `file/d/` and `open?id=`.
- The standards reader fetches the export URL (with the tab) for a Docs link,
  says "refused" for an HTML export, reads past 60,000 characters in parallel
  chunks, and still fails as a whole when any chunk fails.
- The grade is in the split payload when set and absent when not.
- The existing Canvas link tests still pass.

## Pieces

One piece: the fix lands whole.
