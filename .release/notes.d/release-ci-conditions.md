## Release CI

- A job that runs after the publishing job (a Homebrew tap update, `finalize`) needs its own `if:` when the signing
  job can be skipped. GitHub skips a job whose ancestor was skipped, at any depth, so without it those jobs never run
  in a repository that has no `[signing]`. `vlr help ci` shows the condition.
- The signing job of this repository runs on a GitHub-hosted runner, straight from the tag's checkout.
