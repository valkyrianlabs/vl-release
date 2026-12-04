## Release CI

- Every publishing job now runs after the signing job: this repository's APT publication waits for `sign` as the
  GitHub release already did. `vlr help ci` describes the order and gives the condition, which accepts a skipped
  signing job only in a repository without `[signing]`. `vlr publish-deb` and `vlr publish-npm` do not read the
  signature, so the job order is what places them after it.
