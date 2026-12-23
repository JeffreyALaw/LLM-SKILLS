---
name: sashiko-second-look
description: Second look at a Sashiko review of a GCC patch (gcc.sashiko.dev URL) - backstop its dismissed concerns and try to trigger its real findings. Container, sources and working style come from config.json in the skill directory. Use when the user gives a Sashiko patchset URL or asks to check, verify or reproduce a Sashiko review.
---

# Sashiko second look

Re-check a [Sashiko](https://gcc.sashiko.dev) review of a GCC patch: verify
its dismissed concerns, reproduce its real findings with testcases, then
review the patch for what Sashiko missed.

## Configuration

Everything specific to the user is in `config.json` next to this file. Read it
before the first step of a session. If it is missing or lacks a key, stop and
name what is missing: don't guess values.

| Key | Meaning | Example |
|---|---|---|
| `docker_image` | Image the review container is started from (see Requirements) | `gcc-review` |
| `container_name` | Container name; `{patchset}` is the Sashiko patchset id | `sashiko-{patchset}` |
| `mounts` | Bind mounts for `docker run`: `role`, `host`, `container`, `ro`. Roles: `ccache` (shared cache; mount where the container user's ccache looks), `sources` (pristine clones of every repo in `repos`, copied into `src_dir`), `archive` (optional archived compilers, `<host>/<target>/rNN-NNNN-g<hash>/`). Other roles are mounted as given | see config.json |
| `container_user` | User the container runs as; copied trees are chowned to it | `root` |
| `container_setup` | Shell commands run once in a new container, before anything else (e.g. put ccache first in `PATH`, set the cache limit: ccache keeps its limit in the container's own config, and a default limit smaller than a shared cache trims it) | see config.json |
| `container_check` | Commands whose output is shown after setup, to confirm it took | see config.json |
| `shell` | How every command in the container is run, so setup applies (`docker exec <c> <shell> '...'`) | `bash -lc` |
| `src_dir` | Directory in the container the clones are copied to | `/src` |
| `repos` | Clone name -> branch to pull. `gcc` is moved to the review baseline; the others stay on their branch | `{"gcc": "master", ...}` |
| `forbidden_paths` | Host paths never to use or touch | `["~/gcc"]` |
| `bugzilla_api_key_file` | GCC Bugzilla API key, bare key on one line; optional (reads work anonymously) | `~/.config/gcc-bugzilla-apikey` |
| `install_packages` | `false`: never install a missing package; tell the user, who updates the image | `false` |
| `keep_container` | `true`: leave the container running at the end | `true` |
| `build_policy` | `ask`: build only after the user's go-ahead (the user may build instead); `auto`: build when a test needs it | `ask` |
| `step_by_step` | `true`: one step at a time, wait for a go-ahead before the next | `true` |
| `terse` | `true`: the user is a GCC expert; very terse, no basics | `true` |

Never print the API key. Send it only to gcc.gnu.org, as `api_key=` and as
the `X-BUGZILLA-API-KEY` header.

### Requirements

- Docker on the local machine.
- An image (`docker_image`) with GCC's build dependencies and `ccache`.
- Full clones of every repo in `repos` in the `sources` mount (for crosses:
  `gcc`, `binutils-gdb`, `newlib-cygwin`).

## Workflow

1. **Fetch the review.** For `https://gcc.sashiko.dev/#/patchset/<msgid>` (no
   auth):
   - `GET https://gcc.sashiko.dev/api/patchset?id=<msgid>`:
     `baseline.commit` (the gcc hash reviewed); `reviews[].output` (a JSON
     string: `findings`, `dismissed_concerns` with reasoning and code
     locations, `review_map`, `prior_resolutions`); `reviews[].inline_review`
     (the posted text); `thread[]` (posting and replies); `versions[]`,
     `previous_patchset_id`, `patches[].previous_patch` (older versions).
   - `GET https://gcc.sashiko.dev/api/message?id=<msgid>`: full body and diff.
2. **Gather context**: `ref/context.md` (committed check, series, older
   versions, PRs, direction check, how to weigh and quote reviewers).
3. **Set up the container**: `ref/container.md`. Setting up sources is not a
   build.
4. **Re-check dismissed concerns.** Verify each dismissal's claims against
   the source at the baseline. Check its **premise**, not only its conclusion,
   against the source and the verifier (e.g. `verify_gimple_*`): a right
   conclusion built on a false premise can hide a gap. A dismissal resting on
   a false or incomplete claim becomes a finding. Weigh the upstream
   discussion and PR comments.
5. **Work through real findings** (the most important step):
   `ref/testing.md`. For each finding, build a testcase (C/C++ first,
   GIMPLE/RTL FE if needed) that shows the problem, guided by builds and
   dumps, and classify it as pre-existing, new/regression or undecided.
6. **Our own review.** Read the whole diff for what Sashiko misses: design
   problems such as a simpler mechanism, paths that aren't needed (e.g.
   `-O0`), compile-time complexity, missing locations, wrong comments. If
   Sashiko produced nothing useful, start here. Before judging a fix or
   proposing a simpler one, read the whole of every function it calls or
   replaces, and where the pass sits in the pipeline (e.g. after reload: hard
   registers only, no pseudos). Both change the trade-offs.

With `step_by_step`, stop after each step (and each finding in step 5) and
wait for a go-ahead.
