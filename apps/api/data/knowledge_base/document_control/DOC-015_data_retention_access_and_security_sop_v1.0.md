> **SYNTHETIC INTERNAL POLICY - FOR IDATENOPS TESTING ONLY**
> This is a fictional policy of Aarav Auto Exchange. It is not a real dealership policy, legal opinion, insurance contract, or government instruction.

**Document control**
- Document ID: DOC-015
- Version: 1.0
- Department: Information Security
- Owner: Security Lead
- Approval authority: Technology and Operations Director
- Effective date: 2026-03-01
- Review date: 2027-03-01
- Status: approved
- Scope: All Access controls, secure handling, retention, backups, incidents and third-party access.

## 1. Purpose
Protect customer and business data through least privilege, safe storage and clear incident response.

## 2. Definitions
Least privilege means access only to what a role needs. Security incident means suspected loss, unauthorised access, alteration or disclosure. Legal hold means a direction to preserve records for a dispute or investigation.

## 3. Policy rules
1. Grant access by role and location. Remove access promptly when staff leave or change roles. Review privileged access at least quarterly.
2. Use unique user accounts and approved authentication. Shared operator accounts are not allowed in production. Local demo accounts must never contain real customer data.
3. Do not store credentials in source files, SQL seed scripts, policy documents or evaluation data. Use environment variables and a secret store.
4. Encrypt data in transit and at rest where supported by the deployed environment. Restrict database and Chroma directories to the service account.
5. Back up MySQL and policy source files on an approved schedule. Test restore procedures. Protect backup copies to the same standard as live data.
6. Retention periods must be set by record type and approved by the Privacy Lead and legal adviser. Suspend routine deletion when a legal hold applies.
7. When retention ends, delete or irreversibly anonymise records using an approved process and retain a deletion record where required. The current MVP does not implement automated retention or secure deletion.
8. Third-party access requires a written purpose, minimum fields, approved security terms and a named owner. Revoke access when the purpose ends.
9. Report suspected incidents immediately. Security Lead contains access, preserves logs, assesses impact and coordinates required notices under applicable law.
10. Never place production secrets or real personal data in agent prompts, traces, vector stores used for testing, or synthetic evaluation fixtures.

## 4. Operating procedure
1. A
2. c
3. c
4. e
5. s
6. s
7.  
8. o
9. w
10. n
11. e
12. r
13.  
14. s
15. u
16. b
17. m
18. i
19. t
20. s
21.  
22. r
23. e
24. q
25. u
26. e
27. s
28. t
29. .
30.  
31. M
32. a
33. n
34. a
35. g
36. e
37. r
38.  
39. c
40. o
41. n
42. f
43. i
44. r
45. m
46. s
47.  
48. r
49. o
50. l
51. e
52.  
53. a
54. n
55. d
56.  
57. n
58. e
59. e
60. d
61. .
62.  
63. S
64. e
65. c
66. u
67. r
68. i
69. t
70. y
71.  
72. g
73. r
74. a
75. n
76. t
77. s
78.  
79. m
80. i
81. n
82. i
83. m
84. u
85. m
86.  
87. a
88. c
89. c
90. e
91. s
92. s
93.  
94. a
95. n
96. d
97.  
98. r
99. e
100. c
101. o
102. r
103. d
104. s
105.  
106. a
107. p
108. p
109. r
110. o
111. v
112. a
113. l
114. .
115.  
116. O
117. n
118.  
119. r
120. o
121. l
122. e
123.  
124. c
125. h
126. a
127. n
128. g
129. e
130. ,
131.  
132. a
133. c
134. c
135. e
136. s
137. s
138.  
139. i
140. s
141.  
142. r
143. e
144. v
145. i
146. e
147. w
148. e
149. d
150. .
151.  
152. O
153. n
154.  
155. i
156. n
157. c
158. i
159. d
160. e
161. n
162. t
163. ,
164.  
165. s
166. t
167. o
168. p
169.  
170. e
171. x
172. p
173. o
174. s
175. u
176. r
177. e
178. ,
179.  
180. p
181. r
182. e
183. s
184. e
185. r
186. v
187. e
188.  
189. l
190. o
191. g
192. s
193. ,
194.  
195. n
196. o
197. t
198. i
199. f
200. y
201.  
202. S
203. e
204. c
205. u
206. r
207. i
208. t
209. y
210.  
211. L
212. e
213. a
214. d
215. ,
216.  
217. a
218. s
219. s
220. e
221. s
222. s
223.  
224. s
225. c
226. o
227. p
228. e
229.  
230. a
231. n
232. d
233.  
234. f
235. o
236. l
237. l
238. o
239. w
240.  
241. l
242. e
243. g
244. a
245. l
246.  
247. r
248. e
249. s
250. p
251. o
252. n
253. s
254. e
255.  
256. s
257. t
258. e
259. p
260. s
261. .

## 5. Decision table
| Event | Required response |
|---|---|
| Staff leaves | Disable access and review owned tasks. |
| Wrong-recipient message | Report and contain immediately. |
| Suspected data exposure | Notify Security Lead; preserve evidence. |
| Backup restore | Use approved isolated test environment. |
| Retention deadline with legal hold | Preserve until hold is lifted. |

## 6. Exceptions and escalation
Technology and Operations Director approves security exceptions. No manager may approve shared credentials, public database exposure or storing real identity documents in test prompts.

## 7. Evidence and recordkeeping
Keep access request, approver, role, timestamps, review date, incident reference and backup test outcome. The MVP schema does not include users, roles, retention schedules, access reviews or incident case tables.

## 8. Examples for staff and Agent Savitar
Example: a developer needs to debug a synthetic lead. Use the demo database. Do not copy production rows into a local prompt. Example: a backup contains a record under legal hold. Do not delete it under the normal cleanup schedule.

## 9. Related documents
DOC-002, DOC-013, DOC-014

## 10. Revision history
v1.0 approved 2026-03-01
