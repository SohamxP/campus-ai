# Adaptive Study and Flashcard Review

Adaptive quizzes are optional. Recommendations use recent first attempts on distinct questions, with smoothing and a minimum evidence threshold. Targeted slots focus on weaker topics while retaining general questions; missing course sources fall back to general slots. Difficulty is heuristic, not calibrated by a student-outcome study.

The optional due-card queue uses an SM-2-inspired schedule. Again, Hard, Good and Easy ratings update the next review time, with bounded ease and intervals. It does not need another model request.

The [additive review-state migration](../sql/flashcard_review_state.sql) enables persistent review state. Until applied, review endpoints return 503. Course ownership is checked, direct client grants are restricted, and a row lock, expected revision and request identifier protect updates and immediate retries.

Tests cover cold start, missing evidence, ownership, allocation and concurrent review updates. The scheduler is not evidence of improved retention or learning outcomes.
