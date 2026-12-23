# Gathering context

- **Committed?** First check whether the patch is already on trunk (`git log
  --grep` on the PR number or subject). If so, say so up front.
- **Series.** For an "N/M" series, find the whole series. Apply the earlier
  patches this one builds on, and check whether outside series it depends on
  (e.g. "goes on top of X's series") have landed on trunk.
- **Follow-ups.** Read the replies in `thread[]`, and re-fetch: replies arrive
  after the review (the author may call a finding pre-existing and file a PR
  for it).
- **Older versions, always.** Use `versions[]` (each with `message_id`),
  `previous_patchset_id` and `patches[].previous_patch`. For each version
  fetch its patchset (its findings and dismissals), its posting and every
  reply (`thread[]`, plus
  `https://inbox.sourceware.org/gcc-patches/<msgid>/T/`). Reviewer comments
  and the author's answers explain why the code is written the way it is,
  what was already rejected, and what the version notes ("Changes since v1")
  respond to. Versions are not always linked: if links are missing, search by
  PR number, subject and author.
- **Bugs, always.** Fetch every referenced bug (`PR 123`, `PR target/123`,
  `BZ#123`) in the subject, commit message, thread and review, every time, in
  full, plus its See Also bugs: `https://gcc.gnu.org/bugzilla/rest/bug/<n>`
  and `.../comment` (key from `bugzilla_api_key_file` if set). Never try to
  get around Anubis. Note regression branches/milestone (backports), related
  PRs the patch also fixes, and the PR's reproducer: test it, not just the
  patch's own tests.
- **Direction check.** Across every version's thread and the PR, find what
  approach each reviewer/maintainer asked for (overall structure, not nits),
  and state up front whether the patch follows it or goes a different way.
  Direction often shifts over revisions, and a PR comment may propose a
  different design than a later review asked for: report both, with quotes.

## Weighing and quoting reviewers

- A comment from a global reviewer, or from the subsystem's maintainer or
  reviewer (see `MAINTAINERS`), carries weight and can support a position.
  Hold it only to what it actually says, and quote it when relying on it.
- Quote reviewers from their own messages, never from the author's paraphrase
  in a ChangeLog or version note: fetch the original before saying what a
  reviewer claimed or that it is wrong.
- Keep your opinion apart from project practice. Don't present a ranking
  (e.g. wrong-debug vs compare-debug) as the project's stance unless a doc or
  clear practice backs it; say which it is.
