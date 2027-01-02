# GCC Claude Code skills

Claude Code skills for GCC development and maintenance. Each skill has its own page.

| Skill | Purpose |
|-------|---------|
| [gcc-bug-scan](gcc-bug-scan/README.md) | List new and changed GCC bugs that affect your ports or are blamed on your commits, CC you and tag them |
| [gcc-md-review](gcc-md-review/README.md) | Find bugs in GCC machine description (`.md`) files, by audit or patch review |
| [gcc-p3-prioritize](gcc-p3-prioritize/README.md) | Classify open P3 regressions as P1, P2, P4 or P5 and mail click-to-apply reports |
| [gcc-patchwork-maintenance](gcc-patchwork-maintenance/README.md) | Clean up GCC patches in Patchwork: superseded, committed, review outcomes, delegates, Sashiko checks |
| [jenkins-bisect](jenkins-bisect/README.md) | Bisect Jenkins CI build failures and DejaGnu regressions to the offending commit |
| [sashiko-sort](sashiko-sort/README.md) | Sort GCC patch mail in IMAP by Sashiko review result, after filtering out other areas and committed patches |

Shared scripts and rules (Bugzilla, IMAP, containers) live in `gcc-common/`.
