# Content Intelligence Agent — Product Specification

## 1. Product Vision
**Content Intelligence Agent** transforms one long-form creator video into an actionable, timestamped editorial report and short-form-ready clips:
> *"Turn one long-form video into intelligently analysed, short-form-ready content."*

### Initial Target Audience
Instagram and YouTube creators publishing long-form videos (interviews, tutorials, podcasts, commentary) who want to identify what to cut, what to highlight, and which self-contained moments should become short-form Reels/Shorts. Broad multi-segment expansion comes after Milestone 1 works reliably.

---

## 2. Core User Workflow
1. Creator creates a project and uploads a long-form video.
2. System streams/validates the upload (magic bytes, `ffprobe`, size/duration caps).
3. Background pipeline extracts metadata, audio, and thumbnails with stage progress.
4. Transcription engine produces a timestamped transcript (with speaker labels where supported).
5. Content intelligence identifies topics, transitions, key takeaways, and a structured summary.
6. Content filtering flags unnecessary/weak sections (with timestamps and explicit rationale).
7. Clip intelligence detects candidate short-form clips and evaluates each across 7 explainable signals.
8. Caption generator creates hooks, Instagram captions, YouTube Shorts titles, descriptions, hashtags, and CTAs.
9. Creator reviews, adjusts boundaries, and approves recommendations.
10. Editing engine renders approved trims/subtitles/9:16 exports non-destructively via FFmpeg.

---

## 3. Product Modules
| Module | Responsibility |
| --- | --- |
| **A. Video Ingestion** | Streamed/chunked upload, magic-byte + `ffprobe` validation, size/duration limits, UUID storage keys, project association |
| **B. Media Processing** | FFmpeg metadata extraction, 16 kHz mono audio extraction, thumbnails, background ARQ jobs, progress & recovery |
| **C. Transcription** | Replaceable `TranscriptionProvider` (`faster-whisper` in Phase 5), timestamped segments, speaker labels, transcript review |
| **D. Content Intelligence** | Topic segmentation, topic transitions, important moments, contextual analysis, summary |
| **E. Content Filtering** | Flagging redundant/irrelevant discussions, excessive pauses, repeated statements, weak intros/outros—with timestamps & rationale |
| **F. Clip Intelligence** | Self-contained clip discovery, context checks, 7-signal explainable evaluation, ranking |
| **G. Caption Generation** | Multiple hooks, IG captions, YT Shorts titles, descriptions, hashtags, CTAs, tone variants |
| **H. Editing Engine** | Non-destructive timestamp trimming, subtitle burn-in, 9:16 vertical export, preview, user-approved FFmpeg rendering |
| **I. SaaS Infrastructure** | Auth, accounts, workspaces/permissions, usage limits, analytics, billing/deployment (later phases) |

---

## 4. Intelligence & Quality Principles
1. **Context Preservation:** Never flag a statement as unnecessary solely because of filler words, pauses, or unusual grammar. Evaluate semantic contribution to surrounding context.
2. **Explainable Clip Evaluation (No Virality Guarantees):**
   Every candidate clip is scored independently across seven transparent signals, each accompanied by a plain-language rationale and timestamp evidence:
   - `hook_strength` — clarity and curiosity pull in the opening seconds.
   - `context_completeness` — intelligibility without watching earlier video sections.
   - `standalone_value` — distinct takeaway, insight, or narrative payoff.
   - `information_density` — ratio of meaningful points to filler/repetition.
   - `storytelling_quality` — coherent arc (setup → development → payoff).
   - `opening_and_ending_quality` — clean entry/exit boundaries without abrupt mid-thought cuts.
   - `duration_suitability` — alignment with target short-form length (e.g., 20–60s).
   Composite ranking aggregates these weighted signals transparently and is **never** presented as a guaranteed viral prediction.
3. **Human-in-the-Loop Editing:** Source videos are immutable; cuts and exports require explicit user approval.

---

## 5. First Major Milestone (Milestone 1)
A user uploads a video and receives a reviewable, timestamped intelligence report containing:
- Timestamped transcript.
- Main topics and key moments.
- Unnecessary or repetitive sections (with rationale + timestamps).
- Ranked short-form clip recommendations with 7-signal explainable breakdowns.

**Explicitly excluded from Milestone 1:** Subscriptions/monetisation, social platform publishing integrations, and multi-team enterprise permissions.
