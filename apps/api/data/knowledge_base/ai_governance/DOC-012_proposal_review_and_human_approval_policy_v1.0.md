> **SYNTHETIC INTERNAL POLICY - FOR IDATENOPS TESTING ONLY**
> This is a fictional policy of Aarav Auto Exchange. It is not a real dealership policy, legal opinion, insurance contract, or government instruction.

**Document control**
- Document ID: DOC-012
- Version: 1.0
- Department: Sales Governance
- Owner: AI Operations Manager
- Approval authority: Sales Operations Director
- Effective date: 2026-03-01
- Review date: 2027-03-01
- Status: approved
- Scope: All Human review and safe execution of Agent Savitar action proposals.

## 1. Purpose
Agent Savitar may recommend an internal follow-up task or test-drive booking. It may not execute either action without human approval and fresh validation.

## 2. Definitions
Proposal is a suggested action with evidence and expiry. Reviewer is an authorised human. Revalidation is the final read of current business state before execution. Idempotency key is the unique key used to prevent replay.

## 3. Policy rules
1. Every proposal must name one supported action type: create_follow_up_task or book_test_drive. Unsupported action types are rejected.
2. Proposal must include a clear title, task instructions, lead reference, evidence references, policy citations and expiry. Missing evidence is a reason to reject or request review.
3. Reviewer must be authorised for the action and must not rely only on the model summary. Open source records and policy sections.
4. Before approval, re-read current lead stage, latest activities, current contact permission, task queue, assigned staff, listing, inspection status, slot, staff eligibility and proposal expiry as applicable.
5. For a follow-up task, verify that the task remains useful and that contact is permitted before any later customer-facing action.
6. For a test-drive booking, lock slot, listing and salesperson rows; revalidate all conditions inside one transaction; insert booking and audit record; update proposal status; commit only on full success.
7. If any material state changed, mark the proposal stale or reject it. Do not edit evidence to make the proposal pass.
8. Approval and execution must be idempotent. A repeated approval request must not create a second task or booking.
9. Rejected proposals require a reason. Expired proposals cannot be approved. Reopening requires a new run and proposal.
10. No AI output is an approval. No agent may send customer messages, alter source records, approve its own proposal or bypass an audit event.

## 4. Operating procedure
1. R
2. e
3. v
4. i
5. e
6. w
7. e
8. r
9.  
10. o
11. p
12. e
13. n
14. s
15.  
16. p
17. r
18. o
19. p
20. o
21. s
22. a
23. l
24. .
25.  
26. C
27. o
28. n
29. f
30. i
31. r
32. m
33. s
34.  
35. r
36. o
37. l
38. e
39.  
40. a
41. u
42. t
43. h
44. o
45. r
46. i
47. t
48. y
49. .
50.  
51. R
52. e
53. a
54. d
55. s
56.  
57. l
58. e
59. a
60. d
61.  
62. a
63. n
64. d
65.  
66. a
67. c
68. t
69. i
70. v
71. i
72. t
73. y
74.  
75. e
76. v
77. i
78. d
79. e
80. n
81. c
82. e
83. .
84.  
85. C
86. h
87. e
88. c
89. k
90. s
91.  
92. c
93. u
94. r
95. r
96. e
97. n
98. t
99.  
100. p
101. e
102. r
103. m
104. i
105. s
106. s
107. i
108. o
109. n
110.  
111. a
112. n
113. d
114.  
115. r
116. e
117. l
118. e
119. v
120. a
121. n
122. t
123.  
124. i
125. n
126. v
127. e
128. n
129. t
130. o
131. r
132. y
133. /
134. s
135. t
136. a
137. f
138. f
139. /
140. s
141. l
142. o
143. t
144.  
145. d
146. a
147. t
148. a
149. .
150.  
151. R
152. e
153. a
154. d
155. s
156.  
157. e
158. f
159. f
160. e
161. c
162. t
163. i
164. v
165. e
166.  
167. p
168. o
169. l
170. i
171. c
172. y
173.  
174. v
175. e
176. r
177. s
178. i
179. o
180. n
181. .
182.  
183. A
184. p
185. p
186. r
187. o
188. v
189. e
190. s
191.  
192. o
193. r
194.  
195. r
196. e
197. j
198. e
199. c
200. t
201. s
202.  
203. w
204. i
205. t
206. h
207.  
208. a
209.  
210. n
211. o
212. t
213. e
214. .
215.  
216. T
217. h
218. e
219.  
220. s
221. e
222. r
223. v
224. i
225. c
226. e
227.  
228. p
229. e
230. r
231. f
232. o
233. r
234. m
235. s
236.  
237. a
238. t
239. o
240. m
241. i
242. c
243.  
244. r
245. e
246. v
247. a
248. l
249. i
250. d
251. a
252. t
253. i
254. o
255. n
256.  
257. a
258. n
259. d
260.  
261. e
262. x
263. e
264. c
265. u
266. t
267. i
268. o
269. n
270. .
271.  
272. A
273. u
274. d
275. i
276. t
277.  
278. o
279. u
280. t
281. c
282. o
283. m
284. e
285.  
286. i
287. s
288.  
289. s
290. t
291. o
292. r
293. e
294. d
295. .

## 5. Decision table
| Proposal condition | Reviewer decision |
|---|---|
| Missing evidence | Reject or request more evidence. |
| Expired | Reject; create a new proposal if still needed. |
| Changed customer intent | Mark stale. |
| Permission blocked/unknown | Do not approve outbound contact. |
| Vehicle/slot/staff changed | Mark stale or reject. |
| All checks pass | Human may approve; service executes once. |

## 6. Exceptions and escalation
Sales Manager may approve routine follow-up proposals. Location Manager approves test-drive bookings and exceptions. Operations Director reviews high-risk or disputed proposals. No reviewer may waive legal, consent, safety or insurer requirements.

## 7. Evidence and recordkeeping
Keep proposal status, reviewer, decision time, note, evidence_refs, policy_citations, idempotency key and audit event. Never treat an LLM trace as the only proof of approval.

## 8. Examples for staff and Agent Savitar
Example: vehicle was available at proposal time but is reserved before approval. Mark stale. Example: the same approval request arrives twice. Return the first result and do not duplicate the task or booking.

## 9. Related documents
DOC-001, DOC-005, DOC-006, DOC-013, DOC-014

## 10. Revision history
v1.0 approved 2026-03-01
