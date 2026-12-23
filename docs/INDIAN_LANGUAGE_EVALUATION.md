# Consent-Based Indian Language Evaluation Protocol

**Date:** 2026-12-24  
**Purpose:** Measure real transcription, code-switching, clip usefulness, and subtitle rendering quality on Indian audio/video **before** spending money on extra ASR APIs or launching paid tiers.  
**Legal Rule (Mandatory):** Use **ONLY** (a) self-recorded internal clips, (b) Creative Commons / openly licensed media with attribution logged, or (c) creator-contributed clips with signed/written opt-in consent. Never scrape copyrighted YouTube/Instagram videos without permission.

---

## 1. Minimum Viable Test Corpus (Phase 1 Pilot — 12 Clips, ~35–45 Min Total)

Keep the pilot small, fast, and cheap to re-run whenever we change models (`faster-whisper` `base` vs `small` vs Gemini Audio vs Sarvam Saaras):

| ID | Language / Mix | Domain / Scenario | Accent / Audio Profile | Duration |
| --- | --- | --- | --- | :---: |
| `IN-01` | Indian English | Tech/coding explainer | Clear mic, mild Indian accent | 3 min |
| `IN-02` | Hinglish (Hindi-EN) | Creator tutorial / Reels talk | Casual home room, fast pace | 3 min |
| `IN-03` | Hinglish (Hindi-EN) | 2-speaker podcast excerpt | Conversational overlap + Indian proper nouns | 4 min |
| `IN-04` | Pure Hindi (Devanagari) | Educational / UPSC / news explainer | Clear studio or lav mic | 3 min |
| `IN-05` | Hinglish (STEM/EdTech) | JEE/NEET/coding formula explanation | Mixed English terms + numbers/symbols | 4 min |
| `IN-06` | Hindi (Noisy / Mobile) | Street/office mic, background fan/traffic | Low-SNR realistic creator audio | 2 min |
| `IN-07` | Tanglish (Tamil-EN) | Tech or creator commentary | Chennai/TN natural pace | 3 min |
| `IN-08` | Tenglish (Telugu-EN) | Education or business talk | Hyderabad/AP natural pace | 3 min |
| `IN-09` | Bengali (or Banglish) | Storytelling / interview | Clean mic | 3 min |
| `IN-10` | Marathi (or Hinglish-MR) | Local business / creator explainer | Clean mic | 3 min |
| `IN-11` | Kannada / Malayalam | Regional explainer (pick 1 in pilot) | Clean mic | 3 min |
| `IN-12` | Gujarati (or Edge Case) | Rapid speech + proper nouns / brand names | Clean mic | 3 min |

*Consent log required per file (stored privately outside Git):* `clip_id`, `source_type` (`self_recorded` | `cc_by` | `creator_consent`), `license_or_consent_ref`, `speaker_region`, `date_recorded`, `retention_expiry`.

---

## 2. Evaluation Dimensions & Pass Targets

| Dimension | How Measured | Initial Pilot Target |
| --- | --- | --- |
| **1. Transcription Accuracy (WER / CER)** | Compare raw output against human-corrected gold transcript (normalize punctuation & whitespace; measure CER for Indic scripts). | Clean EN/HI/Hinglish: **WER ≤ 12%**<br>Regional pilot: **WER ≤ 18%** (baseline) |
| **2. Code-Switching Handling** | Flag switched spans (e.g., English noun inside Hindi clause). Score whether words stay intact without garbled phonetics or dropped words. | **≥ 85%** switched terms accurate & readable |
| **3. Proper Nouns & Exam/Tech Vocabulary** | Check a fixed list of 10+ terms per clip (cities, Indian names, brands, `NEET`, `UPI`, `GST`, `Python`, formulas). | **≥ 85%** exact or unambiguous spelling |
| **4. Timestamp Accuracy** | Measure start/end drift on 10 random cue boundaries per clip against waveform/manual check. | **≤ 350 ms** median drift; 0 overlapping/negative cues |
| **5. Transliteration / Translation Quality** | Dual human check when rendering Romanized Hinglish ↔ Devanagari or localized publishing copy. | **≥ 4.0 / 5.0** naturalness (no cringe literalism) |
| **6. Clip Usefulness & Context Safety** | Human reviewer rates top-3 clips from Phase 7: complete thought? No mid-sentence or mid-formula cuts? | **≥ 75%** usable with ≤ 5s manual trim |
| **7. Subtitle Rendering Inspection (`libass`)** | Inspect exported 9:16 720p MP4 frames visually across Latin, Devanagari, Tamil, Telugu, Bengali, Marathi, Kannada/Malayalam, Gujarati. | **0** tofu boxes (`□□□`), **0** broken matras/conjuncts, legible safe margins |
| **8. Unit Cost & Latency** | Record wall-clock runtime, peak RAM, and actual USD/INR cost per processed minute in `cost_ledger_events`. | Total processing cost supports **≥ 65%** gross margin on target INR plan |

---

## 3. Human Review Rubric (1–5 Scale per Clip)

Reviewers score each clip independently without seeing which ASR/LLM provider generated it (blind A/B):

- **5 — Publish-ready:** Accurate words, proper names, and script; natural pacing; zero broken glyphs; clip starts/ends cleanly.
- **4 — Minor tweak:** 1–2 small spelling or timing tweaks (< 10 seconds to fix); full meaning preserved.
- **3 — Usable with edits:** Several awkward transliterations or name errors, or boundary needs a 3–6 second trim.
- **2 — Heavy rewrite:** Frequent mis-heard code-switched phrases, missing context, or misleading cut.
- **1 — Unusable:** Wrong language/script, broken `libass` glyph rendering (`□□□`), or completely cut-off thought.

---

## 4. Execution Sequence (Lowest Cost First)

1. **Baseline Run (Zero new API spend):** Run `IN-01` through `IN-12` in staging with `faster-whisper` `base` (CPU `int8`) + `gemini-2.5-flash`. Capture WER, rendering screenshots, and actual cost/minute.
2. **Font & Shaping Check:** Export one 15-second 9:16 subtitle test per script **before and after** adding Noto Indic fonts to `worker*.Dockerfile`. Inspect rendered PNG frames manually for Devanagari/Tamil/Telugu/Bengali conjuncts.
3. **Selective Upgrade Decision Gate:**
   - If `faster-whisper` `base` fails Hinglish/regional targets (`WER > 15%`), test `faster-whisper` `small` first (still free CPU/RAM).
   - If `small` still fails on Hinglish/Tanglish/Tenglish/regional scripts, benchmark **1 paid Indic ASR adapter** (e.g., Sarvam Saaras or Gemini Audio) on the *same* 12-clip corpus and compare WER gain vs incremental ₹/hour cost.
4. **No Production Audio Retained Indefinitely:** Delete temporary raw test files from staging R2 after scoring or when consent expiry triggers.
