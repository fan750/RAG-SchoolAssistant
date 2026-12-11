--------------------------- MODULE KnowledgeEntry ---------------------------
EXTENDS Naturals, FiniteSets

CONSTANT MaxVersions
ASSUME MaxVersions \in Nat /\ MaxVersions >= 2

VARIABLES phase, current, pending, versions, approved, snapshots,
          indexed, answerPlace, answerTime, notice, reviewCount

vars == <<phase, current, pending, versions, approved, snapshots,
          indexed, answerPlace, answerTime, notice, reviewCount>>

Live == {"Published", "ChangePending"}

\* One URL, initially captured successfully; version 0 means no version.
\* Version 1/2/3 stands for place A/B/C; the time is unchanged in this scenario.
Init ==
    /\ phase = "FirstReview"
    /\ current = 0
    /\ pending = 1
    /\ versions = {1}
    /\ approved = {}
    /\ snapshots = {1}
    /\ indexed = {}
    /\ answerPlace = 0
    /\ answerTime = FALSE
    /\ notice = "None"
    /\ reviewCount = 0

\* Successful human review AND publication/index activation is one logical event.
\* Infrastructure failures do not complete this event.
PublishReviewedVersion ==
    /\ phase \in {"FirstReview", "ChangePending"}
    /\ pending # 0
    /\ phase' = "Published"
    /\ current' = pending
    /\ pending' = 0
    /\ approved' = approved \cup {pending}
    /\ indexed' = {pending}
    /\ answerPlace' = pending
    /\ answerTime' = TRUE
    /\ notice' = "None"
    /\ reviewCount' = reviewCount + 1
    /\ UNCHANGED <<versions, snapshots>>

\* Serial updates only. Superseding an already-pending version is out of scope.
DiscoverChangedContent ==
    /\ phase = "Published"
    /\ current < MaxVersions
    /\ phase' = "ChangePending"
    /\ pending' = current + 1
    /\ versions' = versions \cup {current + 1}
    /\ snapshots' = snapshots \cup {current + 1}
    /\ answerPlace' = 0
    /\ notice' = "PendingChange"
    /\ UNCHANGED <<current, approved, indexed, answerTime, reviewCount>>

\* Re-fetching the same captured content (including the pending one) is idempotent.
ObserveSameContent ==
    /\ phase \in {"FirstReview", "Published", "ChangePending"}
    /\ UNCHANGED vars

\* Task failures are logged outside this entry-lifecycle projection.
CollectionFailed ==
    /\ phase \in {"FirstReview", "Published", "ChangePending"}
    /\ UNCHANGED vars

ExtractionFailedOrManualFill ==
    /\ phase \in {"FirstReview", "ChangePending"}
    /\ UNCHANGED vars

PublicationFailed ==
    /\ phase \in {"FirstReview", "ChangePending"}
    /\ UNCHANGED vars

\* Rejecting a pending new version is intentionally not modeled. The modeling
\* guide leaves "when does the old location become confirmable again after an
\* administrator rejects the pending version" as an open rule. Adding a
\* RejectPendingVersion transition here would invent that rule; ChangePending
\* therefore persists until publish, expire, or withdraw.

\* Expire abstracts "validity earlier than today; daily job has run" (AC-10a).
Expire ==
    /\ phase \in Live
    /\ phase' = "Expired"
    /\ indexed' = {}
    /\ answerPlace' = 0
    /\ answerTime' = FALSE
    /\ notice' = "Expired"
    /\ UNCHANGED <<current, pending, versions, approved, snapshots, reviewCount>>

Withdraw ==
    /\ phase \in Live
    /\ phase' = "Withdrawn"
    /\ indexed' = {}
    /\ answerPlace' = 0
    /\ answerTime' = FALSE
    /\ notice' = "Withdrawn"
    /\ UNCHANGED <<current, pending, versions, approved, snapshots, reviewCount>>

\* Retained archival states, not physical deletion or a business "final state".
ArchiveWait ==
    /\ phase \in {"Expired", "Withdrawn"}
    /\ UNCHANGED vars

Next == PublishReviewedVersion \/ DiscoverChangedContent \/ ObserveSameContent
        \/ CollectionFailed \/ ExtractionFailedOrManualFill \/ PublicationFailed
        \/ Expire \/ Withdraw \/ ArchiveWait

TypeOK ==
    /\ phase \in {"FirstReview", "Published", "ChangePending", "Expired", "Withdrawn"}
    /\ current \in 0..MaxVersions
    /\ pending \in 0..MaxVersions
    /\ versions \subseteq 1..MaxVersions
    /\ approved \subseteq 1..MaxVersions
    /\ snapshots \subseteq 1..MaxVersions
    /\ indexed \subseteq 1..MaxVersions
    /\ answerPlace \in 0..MaxVersions
    /\ answerTime \in BOOLEAN
    /\ notice \in {"None", "PendingChange", "Expired", "Withdrawn"}
    /\ reviewCount \in 0..MaxVersions

OnlyApprovedIndexed == indexed \subseteq approved

OnlyCurrentIndexed ==
    /\ indexed \subseteq {current}
    /\ Cardinality(indexed) <= 1

NoPendingVersionIndexed == pending # 0 => pending \notin indexed

FirstReviewIsInvisible ==
    phase = "FirstReview" =>
        current = 0 /\ indexed = {} /\ answerPlace = 0 /\ ~answerTime

PendingChangeHasNoLocation ==
    phase = "ChangePending" =>
        answerPlace = 0 /\ notice = "PendingChange" /\ answerTime

PublicFactsHavePublishedEvidence ==
    /\ (answerPlace # 0 => phase = "Published" /\ answerPlace \in indexed)
    /\ (answerTime => current \in indexed)

PublishedVersionIsUniqueAndLatest ==
    phase = "Published" =>
        /\ indexed = {current}
        /\ answerPlace = current
        /\ pending = 0
        /\ current \in approved
        /\ \A v \in approved : v <= current

RemovedContentIsNotDefaultEvidence ==
    phase \in {"Expired", "Withdrawn"} =>
        indexed = {} /\ answerPlace = 0 /\ ~answerTime

\* AC-10b/AC-13c: expired and withdrawn entries keep a status notice that the
\* read side can show on an explicit historical query. This model checks the
\* retained status flag, not the UI prompt or the historical-query path.
ExpiredOrWithdrawnHasNotice ==
    /\ (phase = "Expired" => notice = "Expired")
    /\ (phase = "Withdrawn" => notice = "Withdrawn")

AllVersionsAndSnapshotsRetained ==
    /\ versions = 1..(IF pending = 0 THEN current ELSE pending)
    /\ snapshots = versions
    /\ approved \subseteq versions
    /\ current # 0 => current \in versions

EveryApprovalHasReviewRecord == reviewCount = Cardinality(approved)
=============================================================================
