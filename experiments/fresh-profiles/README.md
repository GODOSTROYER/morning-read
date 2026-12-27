# Does the fixed ordering transfer to fresh synthetic profiles?

This is a separate stress test. The [two previous comparisons](../dev-fit/RESULTS.md) are closed. Keep their methods, outcomes and interpretation intact.

## Plan before the draw

- Use the generator and engine at `ee26a26e3d7e20103c7ac375f000850012c9e83a`. Take one balanced draw of 1,000 new cards. Derive the seed with `number("fresh-profiles", source_commit)`. Use the existing generator tables, a separate shuffled name list and the wide-card format. The schema uses local indices starting at `w0001`. They identify cards within this draw only. Never read the old wide cards, match to them by ID, or write the new people to a release file.
- Filter the shared files to the original fitting half of development. Only those profiles and their code labels contribute to refitting the original risk recipe. Exclude reserved, calibration and evaluation profiles. Leave the released model and thresholds in place.
- Use the same frozen public openings and the same reconstructed mornings. Present preferences directly from cards, as for the wide panel. This removes errors from parsing conversations. It is a favorable test of the baseline, whose training target is the code rule.
- Allocate once with the base checks. Before any send decision, compare the original order with the already fixed sum of search and title-aware skill ranks. Preserve every job and empty slot. Break final ties in the original order. No other method, selection, threshold change or second seed.
- The primary number is the paired difference in useful first choices per scheduled morning, counting empty places as zero. Useful means good by the original code scorer against the independent reference fields. Give the 95% interval by resampling whole paired person-weeks within each role family and experience band. This preserves the generator’s fixed mix. A panel cap would couple outcomes across people, so require it to be off. An interval containing zero is inconclusive.
- Publish how many first choices changed, how often those changes helped or hurt, the number of empty mornings, first choices marked plainly bad (a stated contradiction or more than a year short of all experience alternatives) and weekly gains, losses and ties. Show each experience band descriptively. Keep the same denominator within each row. Verify that all-slot quality is unchanged. Report the result in either direction.

## Scope

This asks whether the order still helps under the code definition of fit with exact preferences. It cannot reproduce the earlier model judgements or measure human preferences. Dates, postings and employers are shared with the earlier study. New capture dates and independently collected human judgements would answer different questions. No changes to the shuffled display, delivery decisions or original scores follow from this check.

With the pinned dependencies installed, run `uv run --offline python -m evals.dev_profiles` from the repository root. Only this directory's `reports/report.json` and `RESULTS.md` are written.
