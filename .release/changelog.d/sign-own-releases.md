- Sign this project's own releases: [signing] with the release-signing key 8AFA8F425EA5D71E; the sign job runs on a
  GitHub-hosted runner.
- Release workflow: the Homebrew tap and finalize jobs state their own conditions, so they run when the sign job
  is skipped. vlr help ci documents this for other workflows.
