- Release workflow: publish-apt needs the sign job and runs only after it succeeded (or was skipped in a
  repository without [signing]). vlr help ci shows the condition for every publishing job.
