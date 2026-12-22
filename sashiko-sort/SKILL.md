---
name: sashiko-sort
description: Sort GCC patch mails in an IMAP folder by Sashiko (gcc.sashiko.dev) review result, into <prefix>clean or <prefix>critical/high/medium/low by highest finding severity, after first moving patches outside the configured areas of interest and patches already committed to trunk to a trash folder. Mailbox, folders, GCC tree and areas come from config.json in the skill directory. Use when the user asks to filter, sort or clean their GCC patch folder by Sashiko result, or runs /sashiko-sort.
---

# Sashiko sort

Move every patch series in the source folder that Sashiko has finished reviewing to `<prefix>clean` (no findings) or `<prefix><severity>` (its highest finding: critical, high, medium, low), on the user's IMAP server.

## Configuration

Everything specific to the user is in `config.json` next to this file (`--config FILE` overrides it). Read it before the first run of a session; the folder names below are its keys.

| Key | Meaning | Default |
|---|---|---|
| `user`, `imap_host` | IMAP login and server (IMAPS; the server must support `MOVE`) | required |
| `imap_port` | | 993 |
| `password_file` | File holding the IMAP password, mode 600, kept out of git | required |
| `source_folder` | Folder the patch mail arrives in | `gcc` |
| `sashiko_prefix` | Destinations are `<prefix>clean`, `<prefix>critical`, ... | `gcc/sashiko-` |
| `trash_folder` | Outside-area and committed mail; created if missing | `gcc/to-be-deleted` |
| `follow_folders` | Other folders whose patchless replies follow the original | none |
| `gcc_repo` | GCC clone whose `origin` is upstream, for the committed check | `~/src/gcc` |
| `commit_window` | How far back `origin/master` is searched (`git --since`) | `1 week ago` |
| `outside_paths` | Regexes for files outside the user's areas; `{ports}` expands to `outside_ports` | none: area filter off |
| `outside_ports` | Target ports substituted for `{ports}` | none |
| `outside_tags` | Subject tags (`c++:`, `i386:`) for outside areas, used for replies | none |
| `outside_tags_alone` | Tags that put a mail outside whatever files it touches | none |

If `config.json` is missing or lacks `user`, `imap_host` or `password_file`, the script stops and names what is missing: tell the user, and don't guess values.

## Rules

- First, every mail in the `<prefix>*` folders moves back to the source folder, so each series is re-judged against Sashiko's current result. Skipped with `--dry-run` (moves nothing) and `--filter-only` (no Sashiko lookups, so the mails would stay in the source folder).
- Area filter, before the committed check and any Sashiko lookup: a thread whose patches are all strictly outside the configured areas moves to the trash folder, replies included. Nothing is deleted; the user deletes the trash folder's contents when they choose. With no `outside_paths` this step does nothing.
  - A patch is outside if it touches at least one file matching `outside_paths` and every other file it touches is outside or neutral.
  - A message with no patch that follows up something already in the trash folder moves there in this step too, so `--filter-only` covers it.
  - A patchless reply whose original is in none of these folders is judged by its subject tag (`c++:`, `i386:`, ...). It moves only if every tag is in `outside_tags`, and so are those of any other replies in its thread. The `[PATCH vN n/m]` part is ignored. Some mailers drop `Re:` and the threading headers, so a patchless mail with no `[PATCH]` in its subject counts as a reply too.
  - A mail whose subject carries a tag from `outside_tags_alone` (e.g. `OpenMP:`, since OpenMP patches reach into the C front end, `gimplify.cc`, etc.) is outside whatever files it touches. Any other tag next to it must be in `outside_tags` too (`OpenMP/Fortran:` goes, `vect, openmp:` is judged by its files).
  - ChangeLogs, `gcc/doc/` and `c-c++-common` tests are neutral: they neither qualify a patch nor keep it.
  - For other mail with a patch, only the files in the diffs count, not the subject. Any other file in any patch of the thread keeps the whole thread. So does a `[PATCH]` mail with no readable diff, or a thread that continues one in a follow folder or a `<prefix>*` folder.
- A series moves only if Sashiko's patchset status is `Reviewed`. It goes to `<prefix>clean` if it has no findings, otherwise to the folder for its highest severity across all patches. A finding whose severity isn't recognized counts as critical.
- A series moves as a whole: the cover letter, every patch and every reply.
- A series stays in the source folder if Sashiko hasn't finished reviewing it (pending, Failed To Apply, etc.), and so does any mail Sashiko doesn't know about.
- A message with no patch (no diff in any MIME part) that replies to a message in a follow folder, the trash folder or a `<prefix>*` folder goes to the folder holding the original. The nearest ancestor found decides (In-Reply-To first, then References from the end). This needs no Sashiko lookup and overrides the other rules.
- A patch that appears committed moves to the trash folder with its patchless replies, after the area filter and before any Sashiko lookup. "Appears committed" means its subject, with Re:/PING/[...] prefixes, case and a trailing period ignored, matches the subject of an `origin/master` commit within `commit_window`. Only that window is searched. If every patch in the thread is committed the whole thread moves, cover letter included; otherwise the uncommitted patches are sorted as usual.
- Mails are grouped into a series by Message-ID: the series root, or anything a mail's In-Reply-To/References names. Unthreaded patches are looked up one at a time with `/api/patchset?id=`.

## Steps

1. Update the repo used for the committed check: `git -C <gcc_repo> fetch origin`. Only fetch: never pull, merge, checkout or reset in that tree, which may be the user's working tree. The check reads `origin/master`. If the fetch fails (for example, the SSH key isn't loaded), tell the user and stop.
2. Run `python3 -I <this skill's directory>/scripts/sort.py` in the background, since it takes minutes. Add `--dry-run` if the user asks to only see what would move, and `--filter-only` to run just the area and committed filters (seconds, no Sashiko lookups). It first prints how many mails came back from each `<prefix>*` folder, then the outside threads, then the apparently committed messages, each patch with the matching trunk commit, then one line per series (`clean`, a severity or `pending:<status>`, message count, patchset id, subject), then how many messages went to each folder.
3. Report the number of messages moved to each folder (not the mails returned from the `<prefix>*` folders), the subjects sent to the trash folder, any errors, and the subject lines of the apparently committed patches, each with its commit hash. Give the series list only if the user asks for it.

## Notes

- Login is plain IMAP LOGIN with the password in `password_file`. Never print it. For Gmail this is an app password (spaces, as Gmail shows them, are stripped); OAuth isn't supported.
- Headers are read with BODY.PEEK, so read/unread flags don't change. The move is IMAP `UID MOVE`, so mail clients pick it up on their next sync.
- `~/.cache/sashiko-sort/cache.json` holds the Message-ID → patchset mappings, the Message-IDs Sashiko didn't know (rechecked after a day), and the final verdicts (clean or a severity). Pending series get looked up again. The cache is saved after every lookup, so if Sashiko keeps returning 429 the run still reports and moves what it has resolved, and the next run picks up where it stopped. Delete the file to start over.
- Sashiko rate-limits hard (429) on per-message `/api/patchset` lookups. Requests are spaced 2s apart and back off on 429. Don't shorten the spacing.
- The bulk list `/api/patchsets?per_page=100&page=N` (100 is the maximum) has findings counts per severity and the root Message-ID. Pages past 20 (2000 entries) return 403, so the script stops there; mails older than that fall back to per-message lookups.
