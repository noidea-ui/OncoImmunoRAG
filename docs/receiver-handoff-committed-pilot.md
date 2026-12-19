# Synthetic receiver pilot: committed assignment and neutral assessment packet

This developer-only dry run extends the existing pilot allocation and blind-flow
checks. Those already had disjoint families, balance, coded answers, operational
timer states and a locked grading phase. This adds a check on what had not been
bound: the complete allocation reconciled *after* scores were locked. The old
flow remains unchanged. This branch is not a participant interface or a new
clinical/evidence evaluator.

1. Before exposure/grading, an independent trusted operator validates and
   records the assignment commitment offline, keeping the complete mapping and
   record separately from the assessor. The commitment includes the exact
   synthetic allocation, aliases, allowed response options and declared deadline.
   Canonical input order does not change it.
2. An administrative wrapper verifies the commitment, reads the existing clock
   output and projects the strict task menu. It sends task token, opaque
   submission token and coded choice, sorted by token, without timer/condition,
   packet or private row IDs. The assessor receives an independent key separately.
   Allowed choices can be wrong, so projection does not mark them as exact.
3. After the assessor locks grades, the administrative wrapper verifies any
   reconciliation assignment against the original commitment, then uses only
   the captured original mapping. Only offline fixture output is printed by CI.

Aliases in the fixture were fixed independently of conditions and are not an
ID allocator; a real custodian would need opaque counterbalanced IDs independent
of arm and a separately authenticated, time-recorded commitment before exposure.
The code cannot establish custody or stop a person who replaces both the
original plan and the independently kept record, or someone using the old API
instead. The projection is not a sandbox for untrusted callers. Packet themes
can still be identifiable from task and source choices, and chosen answers,
missing submissions or outside knowledge can correlate with conditions. Equal
bytes given identical fictional choices are not a measured blinding guarantee.
Participants would see their assigned interface. No UI, recruitment or source
access, privacy/auth system, real clock or real assessor is provided.

The test preserves exact, wrong-scope, unsupported, false abstention, correct
abstention, timeout, non-start and fault as distinct labels. It reports both
assigned and adjudicable totals (equal in this fixture). Exactly 120 seconds
is timely, 120 seconds plus 1 ms is not. Grade labels come from a four-task
fictional key, not from projection; the existing flow handles clock and
aggregate bookkeeping. Abstention reason, task-item delivery, carryover,
human equivalence of work inputs and time savings are not tested. No medical
or participant data, live sources, or real performance claims.
