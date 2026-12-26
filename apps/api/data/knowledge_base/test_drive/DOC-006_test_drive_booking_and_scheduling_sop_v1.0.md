> **SYNTHETIC INTERNAL POLICY - FOR IDATENOPS TESTING ONLY**
> This is a fictional policy of Aarav Auto Exchange. It is not a real dealership policy, legal opinion, insurance contract, or government instruction.

**Document control**
- Document ID: DOC-006
- Version: 1.0
- Department: Retail Operations
- Owner: Booking Desk Manager
- Approval authority: Operations Director
- Effective date: 2026-03-01
- Review date: 2027-03-01
- Status: approved
- Scope: All Request intake, slot selection, confirmation, rescheduling and cancellation.

## 1. Purpose
Prevent duplicate or stale bookings. Every booking must be checked again at approval and vehicle handover.

## 2. Definitions
Open slot is a location time window. Resource conflict means the same vehicle or staff member is already committed to that slot. Proposal expiry means the approval window has passed.

## 3. Policy rules
1. Capture lead, requested vehicle, preferred time and contact channel. Do not treat a booking request as marketing permission.
2. Check slot_status is open and the slot belongs to the same retail location as the listing and assigned staff.
3. Check vehicle listing is available and inspection_status is passed. Confirm no active booking uses the same vehicle and slot.
4. Check assigned staff is active, at the same location and marked test-drive eligible. Confirm actual roster availability outside the current schema.
5. Agent proposals remain pending until a human approves them. Approval must re-read lead, permission, listing, inspection, slot, staff, expiry and conflict state inside one transaction.
6. If any checked state changes, mark the proposal stale or reject it. Do not create a booking from a stale snapshot.
7. Use the proposal idempotency key and booking unique keys to prevent replay. A duplicate request must return the existing result or a clear conflict, not create another booking.
8. Confirm the booking with the customer through a permitted channel. If contact permission is unknown, ask an authorised operator to resolve the permitted confirmation method.
9. Reschedule by cancelling or releasing the old slot and creating a new booking after full checks. Do not edit history to make a missed booking appear new.
10. Record cancellations and no-shows with timestamps and a reason. A no-show does not automatically permit repeated contact.

## 4. Operating procedure
1. C
2. r
3. e
4. a
5. t
6. e
7.  
8. o
9. r
10.  
11. l
12. o
13. c
14. a
15. t
16. e
17.  
18. t
19. h
20. e
21.  
22. l
23. e
24. a
25. d
26. .
27.  
28. V
29. e
30. r
31. i
32. f
33. y
34.  
35. t
36. h
37. e
38.  
39. c
40. u
41. s
42. t
43. o
44. m
45. e
46. r
47.  
48. r
49. e
50. q
51. u
52. e
53. s
54. t
55. .
56.  
57. S
58. e
59. l
60. e
61. c
62. t
63.  
64. a
65. n
66.  
67. o
68. p
69. e
70. n
71.  
72. s
73. l
74. o
75. t
76. .
77.  
78. S
79. e
80. l
81. e
82. c
83. t
84.  
85. a
86. n
87.  
88. a
89. v
90. a
91. i
92. l
93. a
94. b
95. l
96. e
97.  
98. i
99. n
100. s
101. p
102. e
103. c
104. t
105. e
106. d
107.  
108. l
109. i
110. s
111. t
112. i
113. n
114. g
115. .
116.  
117. S
118. e
119. l
120. e
121. c
122. t
123.  
124. e
125. l
126. i
127. g
128. i
129. b
130. l
131. e
132.  
133. s
134. t
135. a
136. f
137. f
138. .
139.  
140. S
141. u
142. b
143. m
144. i
145. t
146.  
147. a
148.  
149. p
150. r
151. o
152. p
153. o
154. s
155. a
156. l
157.  
158. f
159. o
160. r
161.  
162. h
163. u
164. m
165. a
166. n
167.  
168. r
169. e
170. v
171. i
172. e
173. w
174. .
175.  
176. A
177. t
178.  
179. a
180. p
181. p
182. r
183. o
184. v
185. a
186. l
187. ,
188.  
189. l
190. o
191. c
192. k
193.  
194. s
195. l
196. o
197. t
198. ,
199.  
200. l
201. i
202. s
203. t
204. i
205. n
206. g
207.  
208. a
209. n
210. d
211.  
212. s
213. t
214. a
215. f
216. f
217.  
218. r
219. o
220. w
221. s
222. ;
223.  
224. r
225. e
226. -
227. r
228. e
229. a
230. d
231.  
232. a
233. l
234. l
235.  
236. e
237. l
238. i
239. g
240. i
241. b
242. i
243. l
244. i
245. t
246. y
247.  
248. a
249. n
250. d
251.  
252. c
253. o
254. n
255. f
256. l
257. i
258. c
259. t
260. s
261. ;
262.  
263. i
264. n
265. s
266. e
267. r
268. t
269.  
270. b
271. o
272. o
273. k
274. i
275. n
276. g
277.  
278. a
279. n
280. d
281.  
282. a
283. u
284. d
285. i
286. t
287.  
288. r
289. e
290. c
291. o
292. r
293. d
294. ;
295.  
296. u
297. p
298. d
299. a
300. t
301. e
302.  
303. p
304. r
305. o
306. p
307. o
308. s
309. a
310. l
311. ;
312.  
313. c
314. o
315. m
316. m
317. i
318. t
319.  
320. o
321. n
322. l
323. y
324.  
325. i
326. f
327.  
328. e
329. v
330. e
331. r
332. y
333.  
334. c
335. h
336. e
337. c
338. k
339.  
340. p
341. a
342. s
343. s
344. e
345. s
346. .
347.  
348. T
349. h
350. e
351.  
352. s
353. c
354. h
355. e
356. m
357. a
358.  
359. c
360. o
361. m
362. m
363. e
364. n
365. t
366.  
367. c
368. o
369. n
370. t
371. a
372. i
373. n
374. s
375.  
376. t
377. r
378. a
379. n
380. s
381. a
382. c
383. t
384. i
385. o
386. n
387.  
388. g
389. u
390. i
391. d
392. a
393. n
394. c
395. e
396.  
397. f
398. o
399. r
400.  
401. t
402. h
403. i
404. s
405.  
406. p
407. r
408. o
409. c
410. e
411. s
412. s
413. .

## 5. Decision table
| Approval-time check | Required result |
|---|---|
| Proposal expired | Reject or mark expired. |
| Vehicle no longer available | Mark stale; do not book. |
| Slot closed or occupied | Mark stale; offer staff review. |
| Staff unavailable/ineligible | Do not book; reassign through staff. |
| Consent changed | Stop outbound confirmation; review request purpose. |
| All checks pass | Human may approve; service performs atomic booking. |

## 6. Exceptions and escalation
Booking Desk Manager handles slot disputes. Operations Director handles exceptional scheduling. No exception bypasses vehicle safety, insurance or licence checks. A manager cannot manually force a duplicate active vehicle-slot or staff-slot booking.

## 7. Evidence and recordkeeping
Keep booking code, lead, listing, staff, slot, origin, status, confirmation status, timestamps, cancellation/no-show reason and source proposal. Keep customer documents outside the MVP schema.

## 8. Examples for staff and Agent Savitar
Example: a proposal is approved after its vehicle became reserved. Revalidation must stop the booking. Example: the customer changes the date. The old slot is released and a new request is checked from scratch.

## 9. Related documents
DOC-001, DOC-005, DOC-012

## 10. Revision history
v1.0 approved 2026-03-01
