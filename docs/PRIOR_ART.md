# PRIOR ART

Checked 25 December 2026. This project builds on ideas that others published. Descriptions come from READMEs, documentation and keyword scans of public default branches. None of the code was run, and any result mentioned is its author's own claim. Please open an issue if something here is wrong.

## 1. Projects whose ideas this build uses

Thank you to the authors.

| Project | Idea used here |
|---|---|
| [MatchBench](https://github.com/aadi-harale/matchbench-ai) | Replaying a stored decision exactly, changing one input, and reporting a paired bootstrap interval |
| [MatchEval](https://github.com/rishikamediratta/MatchEval) | Comparing two matching strategies with a pass or fail |
| [MatchGuard](https://github.com/hemanthnelli1/elip-matchguard) | Trying a rule before using it |
| [Shortlist Replay](https://github.com/ThankiShivam/shortlist-replay) and [Elip Intelligence Lab](https://github.com/DevChiniwala/elip-intelligence-lab) | Showing what a preference change does to a list |
| [EvidenceGuard](https://github.com/ArtiMhaske34/EvidenceGuard) | Quoted evidence, abstention and error bars; its careful result that adaptive questions gained little |
| [Vela](https://github.com/vinithwade/elip) and [Kith](https://github.com/anand9125/elip.yc/blob/main/README.md) | Mornings on which nothing is sent |
| [elip-typed-fields](https://github.com/UditSinghChauhan/elip-typed-fields) | Typed fields with quotes and a "check first" state |
| [elip-fit-check](https://github.com/Lavnish-1/elip-fit-check) | Three-state requirements with quotes |
| [elip-fit](https://github.com/krish-arya/elip-fit) | Reasons that must quote the posting |
| [verified-picks](https://github.com/goyalayush-tech/verified-picks), [elip-stale-check](https://github.com/ssaarthakk/elip-stale-check) and [jobs-engine](https://github.com/Ishan-5/jobs-engine) | Rechecking postings against their source; closure rules |
| [elip-eligibility-check](https://github.com/HemantAgarwal23/elip-eligibility-check) | Hard rules before ranking |
| [eliplayer](https://github.com/Varshith-06/eliplayer) | Limits that carry into the next morning |
| [Scoutwell](https://github.com/jaiswal-naman/scoutwell) | Hard rules, quotes and campaign replay together |

## 2. Adjacent projects and data

| Work | Relation |
|---|---|
| [The Network](https://github.com/eliza-research/thenetwork) | A simulated hiring market with launch gates, seat limits and a bias audit. Shows launch gates for matching |
| [Vouchsafe Sequential Matching Problem](https://github.com/RomeoJulietLove/The-Sequential-Matching-Problem) | A public matching simulator. Entrants found that withholding weak pairs lowered the score. A caution: silence has a cost, so coverage is always shown |
| [MatchLab](https://github.com/anjaliy11/MatchLab) | Off-policy estimators, calibration and exposure measures. A pointer for later work once send probabilities vary |
| [MODE](https://github.com/CyberAgentAILab/mode) | Allocation methods for a two-sided market. A reference for the panel cap |
| [JTH](https://github.com/Aunsiels/JTH) and an independent [follow-up](https://github.com/fvidalf/jth-recsys) | Real recruiting processes and benchmarks. Behind the optional outcome adapter |

## 3. Methods

| Method | Source |
|---|---|
| Conformal risk control | [Angelopoulos et al.](https://arxiv.org/abs/2208.02814) |
| Risk control for unwanted recommendations | [De Toni et al., RecSys 2025](https://arxiv.org/abs/2507.16829) |
| Prediction-powered inference with power tuning | [PPI++](https://arxiv.org/abs/2311.01453) |
| Deciding when a recommender should not act | [RecSys 2026](https://dl.acm.org/doi/10.1145/3773078.3841277) |
| Filtering poor matches from job emails | [Indeed, RecSys 2024](https://dl.acm.org/doi/fullHtml/10.1145/3640457.3688043) |
| LLM reranking with mixed results by job family | [51job, December 2026](https://arxiv.org/pdf/2612.04106) |

## 4. What this build is

This build combines known ideas; see the methods above. Its check of stated risk uses synthetic people and model grading until human labels exist, so it is not a check against real hiring outcomes.

## 5. Rules for using others' work

- Link and credit any idea taken from a specific project.
- Copy code only if the licence allows it, and record the file, commit and licence here. Version 1 plans to copy none.
- Describe each project by what it does well. Do not rank projects or list what they lack.
