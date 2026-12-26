# RAG Evaluation Guide

## Dataset
`evaluation_datasets/policy_retrieval_questions.json` contains 90 questions. Each row has:
- `query_id` and `question`
- `expected_document_ids`
- `expected_sections`
- `expected_answer_points`
- `expected_abstention`
- `reason`

## Required evaluation flow
1. Ingest all 17 policy versions through the existing `POST /api/policies` route.
2. Verify each document row, chunk count, content hash and Chroma vector count.
3. Approve only the reviewed current versions using the separate activation SQL.
4. Run each question through the actual policy retrieval service.
5. Record top-k results, document code, version, section, similarity score and whether MySQL marked the document current.
6. Compare the retrieved evidence with the expected document and section.
7. Check whether the answer includes the expected key points.
8. Check whether the agent abstains for the four deliberately unanswerable questions.

## Suggested metrics
- Document hit rate at k: expected document appears in top k.
- Section hit rate at k: expected section appears in top k.
- Version correctness: retrieved evidence is approved and effective for the scenario date.
- Answer support rate: each answer claim is backed by retrieved text.
- Abstention accuracy: no answer is produced when the corpus lacks the fact.
- Stale-policy leakage: a superseded or future draft is used as current evidence. Target: zero.

## Important limits
The current implementation indexes chunks in Chroma but checks policy approval and effective dates in MySQL. Chroma metadata does not include owner, department, scope or legal reference IDs. The manifest carries those extra fields. Do not assume the vector store filters by them.

The question set has been prepared, not executed. No retrieval score or RAG quality claim is made until you run the evaluation against your local MySQL, embedding model and Chroma setup.
