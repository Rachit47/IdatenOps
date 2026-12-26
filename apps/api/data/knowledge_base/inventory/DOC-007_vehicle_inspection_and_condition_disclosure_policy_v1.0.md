> **SYNTHETIC INTERNAL POLICY - FOR IDATENOPS TESTING ONLY**
> This is a fictional policy of Aarav Auto Exchange. It is not a real dealership policy, legal opinion, insurance contract, or government instruction.

**Document control**
- Document ID: DOC-007
- Version: 1.0
- Department: Vehicle Operations
- Owner: Inspection Manager
- Approval authority: Operations Director
- Effective date: 2026-03-01
- Review date: 2027-03-01
- Status: approved
- Scope: All Inspection, condition grading, safety holds and disclosure to prospective buyers.

## 1. Purpose
Ensure vehicle descriptions are based on recorded checks and known facts. Sales staff must not hide defects or guess about vehicle history.

## 2. Definitions
Inspection status is the workflow state in MySQL. Condition grade is a broad internal label. A passed inspection does not mean a vehicle has no defects or carries a warranty.

## 3. Policy rules
1. Every acquired vehicle must receive an inspection by an authorised inspector before it is advertised as ready for sale.
2. Inspect brakes, tyres, steering, lights, glass, body panels, engine/transmission operation, warning lamps, battery/charging system where relevant, safety equipment and visible leaks. Use the approved workshop checklist.
3. Record odometer reading from the vehicle display and note any discrepancy with available service or inspection records. Never alter a reading to make the vehicle appear less used.
4. Review available service records, ownership papers, accident/repair disclosures and known defects. Mark unknown history as unknown; do not describe it as clean.
5. Use inspection_status passed only after all mandatory checks are signed off. needs_review is a hold, not a soft pass. failed blocks sale listing and test-drive release until a new inspection clears the issue.
6. Disclose known defects, repair work, missing records, replaced parts and limitations in writing before the customer commits. Escalate safety-related defects immediately.
7. If new damage or a warning appears after inspection, suspend the listing and test-drive eligibility pending reinspection.
8. Do not infer warranty cover from a grade or advertisement. Warranty terms must be approved and stated in a separate written document.

## 4. Operating procedure
1. I
2. n
3. s
4. p
5. e
6. c
7. t
8. o
9. r
10.  
11. r
12. e
13. c
14. o
15. r
16. d
17. s
18.  
19. c
20. h
21. e
22. c
23. k
24. l
25. i
26. s
27. t
28.  
29. a
30. n
31. d
32.  
33. e
34. v
35. i
36. d
37. e
38. n
39. c
40. e
41. .
42.  
43. I
44. n
45. s
46. p
47. e
48. c
49. t
50. i
51. o
52. n
53.  
54. M
55. a
56. n
57. a
58. g
59. e
60. r
61.  
62. r
63. e
64. v
65. i
66. e
67. w
68. s
69.  
70. e
71. x
72. c
73. e
74. p
75. t
76. i
77. o
78. n
79. s
80. .
81.  
82. L
83. i
84. s
85. t
86. i
87. n
88. g
89.  
90. s
91. t
92. a
93. f
94. f
95.  
96. u
97. s
98. e
99.  
100. o
101. n
102. l
103. y
104.  
105. t
106. h
107. e
108.  
109. s
110. i
111. g
112. n
113. e
114. d
115.  
116. i
117. n
118. s
119. p
120. e
121. c
122. t
123. i
124. o
125. n
126.  
127. r
128. e
129. p
130. o
131. r
132. t
133. .
134.  
135. I
136. f
137.  
138. c
139. o
140. n
141. d
142. i
143. t
144. i
145. o
146. n
147.  
148. c
149. h
150. a
151. n
152. g
153. e
154. s
155. ,
156.  
157. s
158. t
159. a
160. f
161. f
162.  
163. p
164. l
165. a
166. c
167. e
168.  
169. t
170. h
171. e
172.  
173. l
174. i
175. s
176. t
177. i
178. n
179. g
180.  
181. o
182. n
183.  
184. h
185. o
186. l
187. d
188.  
189. a
190. n
191. d
192.  
193. r
194. e
195. q
196. u
197. e
198. s
199. t
200.  
201. a
202.  
203. n
204. e
205. w
206.  
207. i
208. n
209. s
210. p
211. e
212. c
213. t
214. i
215. o
216. n
217. .
218.  
219. S
220. a
221. l
222. e
223. s
224.  
225. s
226. t
227. a
228. f
229. f
230.  
231. s
232. h
233. a
234. r
235. e
236.  
237. t
238. h
239. e
240.  
241. a
242. p
243. p
244. r
245. o
246. v
247. e
248. d
249.  
250. d
251. i
252. s
253. c
254. l
255. o
256. s
257. u
258. r
259. e
260.  
261. s
262. u
263. m
264. m
265. a
266. r
267. y
268.  
269. a
270. n
271. d
272.  
273. r
274. e
275. c
276. o
277. r
278. d
279.  
280. t
281. h
282. a
283. t
284.  
285. i
286. t
287.  
288. w
289. a
290. s
291.  
292. p
293. r
294. o
295. v
296. i
297. d
298. e
299. d
300. .

## 5. Decision table
| Inspection state | Listing/test-drive treatment |
|---|---|
| passed | May be considered, subject to all other checks. |
| not_started / in_progress | Not ready for customer test drive. |
| needs_review | Hold; inspector review required. |
| failed | Block listing and test-drive until reinspection. |

## 6. Exceptions and escalation
Only Inspection Manager can clear an inspection hold after new evidence. Sales managers cannot change inspection_status to meet a booking target.

## 7. Evidence and recordkeeping
Keep inspection report reference, inspector, date, odometer, defects, repair evidence and disclosure version in the approved workshop system. The current schema stores only status, grade and odometer; it does not hold the full checklist.

## 8. Examples for staff and Agent Savitar
Example: listing is available but inspection is needs_review. It is not a test-drive candidate. Example: the customer asks whether a car had an accident and records are incomplete. Say history is not confirmed and escalate.

## 9. Related documents
DOC-005, DOC-008, DOC-011

## 10. Revision history
v1.0 approved 2026-03-01

## 11. Consumer protection reference

The Consumer Protection Act, 2019 is a central law intended to protect consumer interests. Its provisions and applicable rules should guide truthful descriptions, fair handling and complaint escalation. The Department of Consumer Affairs lists the Act and related notifications. Staff must refer legal disputes to the authorised legal adviser. This document is an internal control, not a statement of every legal duty.
