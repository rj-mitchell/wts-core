# Reporting a security problem

wts-core is the Python package shared by the Where They Stand sites on the charity's server. It holds the parts
that keep readers' information to what the sites' privacy notices say: the daily visitor code, the nightly
deletions, backups, and reports and statements. If you find a way to make it keep, show or send something it should
not, please tell us privately before telling anyone else.

## How to report

Email admin@wheretheystand.uk. Say what you found, where, and how to see it. Please do not open a public issue or
pull request for it, and do not include other people's personal information in the report: describe where it is.

## What happens next

- We acknowledge a report within 5 working days.
- We tell you what we found and what we will do, and tell you when it is fixed and released.
- We will not take legal action against anyone who reports a problem in good faith, looks only as far as is needed
  to show it, and gives us reasonable time to fix it before making it public.

There is no bug bounty: the charity has no money for one. We are glad to thank you by name in the changelog, if you
would like that.

## What counts

- Anything that keeps or exposes a reader's IP address, a visitor code after its day, a report's contact address
  after the report is closed, a statement's confirming address, or a backup.
- A statement under the right of reply reaching the AI model, the search index or a log.
- A check on a briefing that can be made to pass text it should flag.
- A secret (a key, a token, a password) in this repository or its history.

A problem with one of the sites is best sent to that site: each has a `SECURITY.md` and
`/.well-known/security.txt`.

## For maintainers

CI's "secrets" job scans the repository and its history with gitleaks, and the tests for email addresses that could
be a real person's (`scripts/check_fixtures.py`). A fix to the package reaches the sites only when a version is
released and each site takes it (`CONTRIBUTING.md`, "Releases").
