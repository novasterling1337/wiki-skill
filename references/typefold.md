# Typefold in the Wiki vault

Typefold (`typefold`) is the sidebar and Home for the Wiki vault. It replaced the core file explorer, which is the point: the folder tree is chaotic and the type list is not.

## What is configured

`Wiki/.obsidian/plugins/typefold/data.json`:

| Key | Value | Why |
| --- | --- | --- |
| `replaceExplorer` | `true` | Typefold's sidebar instead of the core tree |
| `showFiles` | `false` | the Images/PDFs/Videos/Audio/Tags section is empty noise here |
| `homeMode` | `"note"` | |
| `homeNote` | `"Home.md"` | the vault root dashboard, not Typefold's greeting |
| `openHomeOnStartup` | `true` | |
| `types` | six entries | one per page-type folder |
| `typeOrder` | the six keys | sidebar order |

Each type entry:

```json
"concepts": {"label": "Concepts", "icon": "atom", "color": "#5856D6",
             "registered": true, "folders": ["wiki/concepts"],
             "folderNotes": "none", "noPage": true}
```

The six: `concepts` atom indigo, `sources` book-open blue, `entities` users green, `ideas` lightbulb yellow, `maps` map orange, `syntheses` flask-conical purple.

## Why those two flags matter

- `folderNotes: "none"` is mandatory. `owner.folderNotes || "all"` means an absent value is read as `"all"`, so a type registered without it starts writing `<folder>/<folder>.md` cards into the page folders on every new subfolder. That is the exact shape `wiki-lint.py` skips.
- `noPage: true` keeps type pages out of the vault entirely. Clicking a type in the sidebar still renders its notes in the sidebar's second column, because the view builds a filter block in memory. A page is only wanted when a Base board is worth a file in `Typefold/`.

`registered: true` is the membership flag. Types are matched by folder containment (`folders`), not by the `type` frontmatter property, unless `matchProperty` is set per type.

## Editing the settings

Obsidian holds settings in memory and rewrites `data.json` on the next save, so a live edit is lost. The sequence that works:

1. `osascript -e 'tell application "Obsidian" to quit'`, wait, confirm with `pgrep -x Obsidian`.
2. `cp data.json data.json.bak-<hhmm>`.
3. Rewrite with Python: load, patch keys, dump. Never hand-edit the JSON.
4. `open -a Obsidian "obsidian://open?vault=Wiki&file=Home"`, then re-read `data.json` to confirm the values survived (Obsidian may rewrite the file a few bytes larger on load, which is normal and means it accepted the config).

## The sidebar's second column

Its selection persists in `Wiki/.obsidian/workspace.json`, in the leaf whose `state.type` is `typefold-view`, as `state.state.selected`. `lastSelected` in `data.json` is the fallback and it loses to the workspace leaf on restore. A selection of `file:audio` on a vault with no audio renders an empty "Audio 0" column, which reads like a broken pane. Set the leaf to a real type key (`concepts`) with Obsidian closed, or click the type in the sidebar while it is open.

## Known gap

`raw/` and `ingest/` are unregistered on purpose, the taxonomy is six page types. With `replaceExplorer` on they have no sidebar entry, so they are reached through the Quick Switcher or Finder. Registering them as types would put two non-types in the list. Leaving the core explorer on gives the tree back and the chaos with it.

## Do not

- Do not turn on "Folder + subfolders" for any of the six. That is the folder-card writer.
- Do not enable folder notes for `raw/` or `ingest/` either. `ingest/ingest.md` gets archived as a source by the cron, since the scan has no size floor and the name does not start with `_`.
- Do not let Typefold take over Home without checking that `Home.md` still exists. A missing `homeNote` falls back to the greeting with a notice, silently.
