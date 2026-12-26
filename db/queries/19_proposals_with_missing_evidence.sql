-- Finds proposals without evidence references or policy citations.
-- Expected: Seeded proposals carry references. Any result needs review.
USE IdatenOps;
SELECT action_proposal_id,lead_id,title FROM action_proposals WHERE evidence_refs IS NULL OR JSON_LENGTH(evidence_refs)=0 OR policy_citations IS NULL OR JSON_LENGTH(policy_citations)=0;
