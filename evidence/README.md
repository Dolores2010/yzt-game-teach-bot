# Evidence Set — WURI 2027, Ethics and Integrity

Applicant: Jiang Su, Dalian Neusoft University of Information.
Category: **Ethics and Integrity**.

This folder is not a product demo. It is the evidence set for one claim:

> **The AI produces evidence. The human holds the decision.**

Everything here exists to make that claim checkable — including the numbers that
argue against us.

- `evidence/` — 12 exhibits (9 interface screens, 3 diagrams), PNG, 16:9
- `report/Integrity_and_Ethics_Report_v1.1.pdf` — evaluation report, 7 pages, v1.1
- `video/` — demo video, 4 min 30 s, 1080p (see "Video" below)

## Exhibit index

| # | File | What you see | What it proves |
|---|------|--------------|----------------|
| 01 | `01_similarity_list.png` | A batch of 23 flagged pairs: risk level, composite / code / report similarity, status. Names and IDs blurred. | Similarity arrives as evidence a teacher can inspect, never as a verdict. |
| 02 | `02_similarity_graph.png` | The same batch as a relation graph — one submission linked to seven peers. | Clusters are invisible when submissions are read one at a time. |
| 03 | `03_grading_redflag.png` | Code containing only comments. Model proposes 0/10, the safety gate opens, the case is routed to the teacher. | A deterministic rule overrides the model, however confident it is. |
| 04 | `04_grading_verdict.png` | A proposal at 9/10, self-rated confidence 0.85, no red flag, marked auto-graded. Every criterion carries the line it was judged on. | Scoring is criterion-by-criterion and traceable to source. |
| 05 | `05_grading_verdict_gate.png` | The decision trail behind that proposal — rubric retrieval, static check, template difference, comparison, model call, decision — and the teacher's mark box, still empty. | The system proposes; the teacher signs. The trail can be replayed. |
| 06 | `06_rag_refusal.png` | A question outside the course material returns "not found in the provided material — please consult the instructor". | The assistant refuses rather than fabricates. |
| 07 | `07_patrol_trace_a.png` | One patrol run: 15 classes, 345 students scanned; 20 anomalies, 0 actions executed, 16 escalated. Nobody clicked anything. | Supervision runs on a schedule, not on demand. |
| 08 | `08_patrol_trace_b.png` | Each decision with its rule basis and execution result, including the actions the gate refused. | Autonomous operation stays inside a written boundary. |
| 09 | `09_patrol_trace_c.png` | The same run continued — detect, plan, gate, act — with reason and duration per step, plus the raw trace. | Every step can be re-opened and re-read, months later. |
| 10 | `10_integrity_control_map.png` | Integrity control map: which control sits where in the teaching workflow, and who decides at each point. | Integrity is designed into the process, not bolted on as a detector. |
| 11 | `11_architecture.png` | Three agents, the rule layer between them and the model, and the boundary that keeps student data on campus. | The privacy boundary is architectural, not a policy statement. |
| 12 | `12_process_flow.png` | Five stages from submission to final mark, with the human decision point marked. | The division of labour is explicit and auditable. |

## Notes for reviewers

**Interface language.** The system runs in Chinese for students and teachers, so
the screens are Chinese. Nothing has been retouched into English. The English
labels used in the application form name the regions to look at (similarity
report, safety gate, confidence, teacher's mark, decision log); the same terms
are used in the video subtitles.

**Redaction.** Student names and IDs are blurred in exhibit 01, and the peer list
panel of exhibit 02 was removed for the same reason. No grade, submission or
identity of a real student appears in this repository.

**What is not measured.** The report states plainly which claims the evidence
does *not* support — long-term effect on misconduct rates, transfer to other
courses, and student perception. See section 7 of the report.

**Against-interest numbers.** Teacher override rate 15.4% (2 of 13 auto-graded
submissions changed), MAE 0.108 against 8 human-marked papers. These are
reported because they are the reason the mark stays with the teacher.

## Video

4 min 30 s, 1080p, English subtitles. Sequence: similarity and red flags →
AI preliminary review → teacher's mark → decision log → patrol → refusal →
evaluation numbers.

If the file is under 25 MB it sits in `video/`. Otherwise it is attached to a
GitHub Release of this repository (Releases → v1.0 → Assets).

## Contact

Jiang Su — School of Software, Dalian Neusoft University of Information
