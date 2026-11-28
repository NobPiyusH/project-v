# Imported script edit persistence — 27 November 2026

Saving an imported script line now updates both the current script and the imported plan in one transaction, preserving text and spoken state on future retries. The editor also refreshes its editable fields from the latest saved line when opened. Three prior Earth-rings edits remain in preference_event history, but were not restored to the live script. Backend restarted; the separately managed workflow worker was not restarted. The current worker should be restarted before relying on the new imported spoken-state handling.

Full suite: 1,368 passed, 2 skipped, two dependency deprecation warnings. Ruff and dashboard build passed. No paid API or GPU was used for the fix. Current Earth-rings script remains at the existing review hold.
