# Scene search

Find any piece in the editor's Scene panel by typing, instead of scrolling the tree.

## What you get

- A search field pinned at the top of the Scene panel, above the tree. It stays put while the tree scrolls.
- **Ctrl+F** anywhere in the editor (when you are not typing in another field) opens the Scene tab and focuses the field. **Esc** in the field clears it; a second Esc returns focus to the scene.
- Results update as you type, with a match count beside the field ("14 of 312").

## How a match works

- Several words narrow the search: every word has to match something about the piece. `kitchen anchor` finds the anchors in the kitchen; `porch light` finds the lights on the porch.
- A word matches, without case, the start of any word in:
  - the piece's **name** as the tree shows it ("Awning 2", "Post 3", a name you gave it);
  - its **type**, with plain synonyms: `fixture` finds light fixtures, effect fixtures and lamp models; `light` finds lights and light fixtures; `awning` finds supported roofs; `device` finds device anchors and yard devices;
  - its linked **Home Assistant entity** (`light.porch_left`, so `porch_left` works too);
  - its **model** from the Library, where it has one (`sconce`);
  - the **room, floor and building** it sits in, so a room name narrows to that room's contents.
- Prefix matching keeps typing fast (`anc` finds anchors) without the noise of matches in the middle of words.

## How results show

- The tree keeps its shape. Matching rows show with their parents, and the parents open automatically. A parent that is only there for context is dimmed; the matched part of each name is bold.
- Nothing else changes: selection, Ctrl and Shift clicks, keyboard arrows, the context menu and the eye and lock buttons work the same on the filtered tree. Shift-click range picks among the rows you can see.
- **Enter** in the field selects the first match and frames it. **Down arrow** moves into the results.
- A **Select all** button beside the count selects every visible, unlocked match at once (for example every anchor), so a bulk Move to, hide or material change is one step.
- Clearing the search puts the tree back exactly as it was: the open and closed branches you had before you typed come back.
- The search only filters the list. The 3D view does not change.
- The search text lasts for the editor session (switching tabs keeps it), not across reloads.

## Cost

- No rendering cost: no draws, shaders or textures. It filters the rows the tree already builds.
- Matching runs on each keystroke over the full row list. An owner-sized house (a few thousand rows) filters in well under a frame; the plan measures this on the demo house and a 5,000-row stress plan.

## Out of scope

- Filtering the 3D view (isolate the matches). That can follow as its own item if you want it.
- Saved searches and a `type:` query syntax. The synonyms above cover the type case.
- The Layers and Library tabs (Library already has its own search).

## Pieces

One piece. The search is usable the day it lands, and nothing here splits into smaller useful parts.

## Build split

- **Codex:** the search field, matching and filtered tree in the Scene tree code, with node tests first.
- **Gemini:** independent review.
- **Me:** design and plan, a browser check on the demo house (overview, filtered, cleared) with before/after pictures, and the demo shot for the hub.
