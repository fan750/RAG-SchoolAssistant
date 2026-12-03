------------------------------ MODULE QATurn ------------------------------
EXTENDS Naturals, FiniteSets

VARIABLES phase, evidence, pendingChange, validated, output, retries, result, help
vars == <<phase, evidence, pendingChange, validated, output, retries, result, help>>
Fields == {"Time", "Place"}
Terminal == {"Complete", "Partial", "PartialPending", "PendingOnly", "Refused"}

\* A logged-in user's one turn asks both time and place.
\* evidence abstracts the CURRENT published, valid, authorized sources.
\* The pending-change control signal is metadata, not draft content as evidence.
Init ==
    /\ phase = "Retrieve"
    /\ evidence = {}
    /\ pendingChange = FALSE
    /\ validated = {}
    /\ output = {}
    /\ retries = 0
    /\ result = "None"
    /\ help = FALSE

RetrieveAndVerify ==
    /\ phase = "Retrieve"
    /\ \E p \in BOOLEAN, e \in SUBSET Fields:
        /\ (p => "Place" \notin e)
        /\ pendingChange' = p
        /\ evidence' = e
        /\ phase' = IF e = {} THEN "Resolve" ELSE "Validate"
    /\ UNCHANGED <<validated, output, retries, result, help>>

\* valid citations may cover some, all, or none of the available evidence.
ValidateDraft ==
    /\ phase = "Validate"
    /\ \E checked \in SUBSET evidence:
        /\ validated' = checked
        /\ phase' = IF checked = evidence THEN "Resolve" ELSE "Repair"
    /\ UNCHANGED <<evidence, pendingChange, output, retries, result, help>>

\* Correct once; preserve previously validated facts even if the rest fail.
RepairOnce ==
    /\ phase = "Repair"
    /\ retries = 0
    /\ \E repaired \in SUBSET evidence:
        validated' = validated \cup repaired
    /\ retries' = 1
    /\ phase' = "Resolve"
    /\ UNCHANGED <<evidence, pendingChange, output, result, help>>

ReturnResult ==
    /\ phase = "Resolve"
    /\ output' = validated
    /\ result' = IF validated = Fields THEN "Complete"
                  ELSE IF validated # {} THEN
                    IF pendingChange THEN "PartialPending" ELSE "Partial"
                  ELSE IF pendingChange THEN "PendingOnly" ELSE "Refused"
    /\ help' = (validated = {} /\ ~pendingChange)
    /\ phase' = "Done"
    /\ UNCHANGED <<evidence, pendingChange, validated, retries>>

Done == phase = "Done" /\ UNCHANGED vars
Next == RetrieveAndVerify \/ ValidateDraft \/ RepairOnce \/ ReturnResult \/ Done

TypeOK ==
    /\ phase \in {"Retrieve", "Validate", "Repair", "Resolve", "Done"}
    /\ evidence \subseteq Fields
    /\ validated \subseteq Fields
    /\ output \subseteq Fields
    /\ pendingChange \in BOOLEAN
    /\ retries \in 0..1
    /\ result \in Terminal \cup {"None"}
    /\ help \in BOOLEAN

FinalFactsHaveCitations == phase = "Done" => output = validated /\ output \subseteq evidence
NoLocationDuringPending == pendingChange => "Place" \notin evidence \cup validated \cup output
OnlyOneCorrection == retries <= 1
NoPrematureFacts == phase # "Done" => output = {} /\ result = "None" /\ ~help
RefuseExactlyWhenNothingKnown ==
    phase = "Done" => ((result = "Refused") <=> (output = {} /\ ~pendingChange))
RefusalHasHelp == phase = "Done" => (help <=> result = "Refused")
PendingPromptIsNotRefusal ==
    phase = "Done" /\ output = {} /\ pendingChange => result = "PendingOnly" /\ ~help
KnownFactsArePreserved == phase = "Done" => validated \subseteq output
OutcomeMatchesFacts ==
    phase = "Done" =>
        /\ ((result = "Complete") <=> output = Fields)
        /\ ((result = "Partial") <=> output # {} /\ output # Fields /\ ~pendingChange)
        /\ ((result = "PartialPending") <=> output # {} /\ pendingChange)
=============================================================================
