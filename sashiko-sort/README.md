# sashiko-sort

Sorts GCC patch mail in an IMAP folder by the result of Sashiko's automated review ([gcc.sashiko.dev](https://gcc.sashiko.dev)). Reviewed series go to `<prefix>clean` or to `<prefix><severity>` for their highest finding. Before that, patches outside your areas of interest and patches already committed to trunk go to a trash folder.

Nothing is deleted. You empty the trash folder yourself.

## Usage

| Mode | What it does | Example |
|------|--------------|---------|
| Full sort | Area filter, committed check, then the Sashiko sort | `/sashiko-sort` |
| Dry run | Shows what would move, moves nothing | `/sashiko-sort dry run` |
| Filter only | Area and committed filters only, no Sashiko lookups (seconds) | `/sashiko-sort filter only` |

At the end it reports:
- how many messages moved to each folder
- the subjects sent to the trash folder
- the apparently committed patches, each with its trunk commit
- any errors

The per-series list is shown only on request.

## How it works

1. **Fetch:** runs `git -C <gcc_repo> fetch origin` for the committed check. It never pulls, merges, checks out or resets that tree.
2. **Re-judge:** moves every mail in the `<prefix>*` folders back to the source folder, so each series is judged against Sashiko's current result.
3. **Area filter:** moves a thread to the trash folder when every patch in it touches only files outside your areas.
4. **Committed check:** moves a patch to the trash folder when its subject matches an `origin/master` commit within `commit_window`.
5. **Sashiko sort:** moves each reviewed series to `<prefix>clean` or `<prefix>critical`, `high`, `medium` or `low`.
6. **Replies:** a reply with no patch follows its original into whatever folder that went to.

`scripts/sort.py` does all of this and takes a few minutes, so it runs in the background.

## Sorting rules

| Case | Result |
|------|--------|
| Every patch in the thread is outside the configured areas | trash folder, replies included |
| Subject carries an `outside_tags_alone` tag (e.g. `OpenMP:`) | outside, whatever files it touches |
| Patchless reply with no original found | judged by its subject tags against `outside_tags` |
| Patch subject matches a recent `origin/master` commit | trash folder, with its replies |
| Sashiko status `Reviewed`, no findings | `<prefix>clean` |
| Sashiko status `Reviewed`, with findings | `<prefix><highest severity>` (unrecognized severity counts as critical) |
| Review not finished, failed to apply, or unknown to Sashiko | stays in the source folder |
| Patchless reply to mail already sorted | follows the original |

More details:
- A series always moves as a whole: the cover letter, the patches and the replies.
- ChangeLogs, `gcc/doc/` and `c-c++-common` tests are neutral in the area filter.
- Any file inside your areas, in any patch of the thread, keeps the whole thread.
- The committed check compares subjects after dropping `Re:`/`PING`/`[...]` prefixes, case and a trailing period.

## Configuration

| Key | Meaning | Default |
|-----|---------|---------|
| `user`, `imap_host` | IMAP login and server (IMAPS, server must support `MOVE`) | required |
| `imap_port` | IMAP port | `993` |
| `password_file` | IMAP password file, mode 600 | required |
| `source_folder` | Folder the patch mail arrives in | `gcc` |
| `sashiko_prefix` | Prefix for the destination folders | `gcc/sashiko-` |
| `trash_folder` | Folder for outside-area and committed mail | `gcc/to-be-deleted` |
| `follow_folders` | Other folders whose patchless replies follow the original | none |
| `gcc_repo` | GCC clone whose `origin` is upstream | `~/src/gcc` |
| `commit_window` | How far back `origin/master` is searched (`git --since`) | `1 week ago` |
| `outside_paths` | Regexes for files outside your areas; `{ports}` expands to `outside_ports` | none (area filter off) |
| `outside_ports` | Target ports substituted for `{ports}` | none |
| `outside_tags` | Subject tags (`c++:`, `i386:`) for outside areas, used for replies | none |
| `outside_tags_alone` | Tags that make a mail outside whatever files it touches | none |

## Notes

- **Login:** plain IMAP LOGIN. For Gmail, use an app password; OAuth isn't supported.
- **Mail flags:** headers are read with `BODY.PEEK`, so read/unread flags don't change.
- **Moves:** done with `UID MOVE`, so mail clients pick them up on their next sync.
- **Cache:** `~/.cache/sashiko-sort/cache.json` keeps the patchset mappings and verdicts, so an interrupted run picks up where it stopped. Delete the file to start over.
- **Rate limits:** Sashiko rate-limits hard. Requests are spaced 2 s apart and back off on HTTP 429.

## Files

| Path | Purpose |
|------|---------|
| `SKILL.md` | Skill definition and procedure |
| `config.json` | Mailbox, folders, GCC tree and area settings |
| `scripts/sort.py` | Does the filtering and sorting (`--dry-run`, `--filter-only`, `--src`, `--prefix`, `--config`) |
