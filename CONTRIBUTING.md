# Contributing to the portfolio site

Thanks for taking a look. This is a small studio project, so the process is light.

- **Found a bug or have an idea?** Open an issue using the template. Say what you expected and what happened.
- **Want to change something?** Open an issue first for anything bigger than a typo, then send a small pull request that does one thing.
- **Before you push:** run the checks listed in the README and update `HANDOFF.md` if your change moves the work.
- **How changes land:** every change, including Chase's, goes through a pull request into `main`; nothing is pushed straight to it. A PR merges only when its checks are green (Site checks, the security scans, CodeQL, and the agents and handoff checks), and only on Chase's go, because a merge to `main` deploys the live site. Site checks also run every Monday and can be started by hand from the Actions tab, so the repo can't quietly go red between changes.
- **Be kind.** Everyone here follows the [Code of Conduct](CODE_OF_CONDUCT.md).

Security problems go through [SECURITY.md](SECURITY.md), not a public issue.
