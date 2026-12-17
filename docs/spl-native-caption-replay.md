# Native caption replay (development only)

This is the paired, post-reveal Z1 replay against the original blind binder
and pinned Y2 regression. It is not a new held-out evaluation. The source-neutral
binder adds full-match table-caption envelopes only: a numbered heading with
fixed punctuation, a narrowly named title, and one trial token. Only the known
intent-to-treat parentheticals are permitted; arbitrary text is never stripped.
Trial evidence still requires the same native local name-to-NCT anchor, an
unambiguous matching table mention and the previous paragraph boundaries.

The Actions job checks the six-file scope, tests the old and new positive and
negative cases, fetches only the two previously approved fixed archives, checks
source UUIDs, versions and ZIP/XML SHA-256, then computes in a network namespace
with only loopback as a non-root identity. The old binder is exported and checked
against its exact historical Git blob. Archives are ephemeral and removed on
success or failure. Only approved metadata, hashes and scalar decision fields
are printed. Target truth is evaluator-only and never supplied to either binder.

Read caption-gate exits separately from exact links. Missing, rejected, and
abstaining cases are not successful links. Newly linked tables outside the
preset Z1 target list are unscored and do not establish precision gains. Y2 is
required to match over all emitted rows. This run measures source attribution,
not trial outcomes, accuracy of effect estimates, or clinical utility.
