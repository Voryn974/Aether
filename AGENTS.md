# Working on Aether

Use a dedicated code review agent for every new feature when working in a Codex session with agent support. Keep the reviewer independent of the implementation. A specialist can help with an unfamiliar platform or feature, and multiple agents can cover separate areas in parallel. Assign each change to one owner.

- Give the reviewer the relevant diff, expected behavior, affected editions, and testing constraints. Include navigation, accessibility, privacy, data ownership, failure recovery, upgrades, packaging and integration with existing features.
- Reproduce significant findings with a minimal regression test. Ask the reviewer to check the fix and any subsequent changes affecting the feature. Review the integrated version too.
- Record the scope, outcomes and remaining device checks in [the review record](.github/feature-reviews.md). If independent review is unavailable, say so and leave the item pending.
- Update the changelog and the relevant help. Run the applicable unit, interface and clean-export checks for Base and Full. Keep tests, credentials and personal data out of downloads.
- Respect local-only and isolated operation. Use temporary profiles and synthetic examples for checks. Never contact real accounts, send messages, make trades, or charge a provider as part of a test.

Publishing stays separate from review. Use the documented manual release procedure for an authorized release. Do not label a change independently audited on the strength of an AI code review.
