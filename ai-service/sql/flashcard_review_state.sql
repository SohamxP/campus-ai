-- Additive, backend-only review state. Apply before enabling due-card review.
-- Existing flashcards and quiz history are unchanged.
CREATE TABLE IF NOT EXISTS public.flashcard_review_state (
    flashcard_id uuid PRIMARY KEY REFERENCES public.flashcards(id) ON DELETE CASCADE,
    due_at timestamptz NOT NULL,
    interval_minutes integer NOT NULL CHECK (interval_minutes BETWEEN 10 AND 525600),
    ease numeric(4,2) NOT NULL CHECK (ease BETWEEN 1.30 AND 3.00),
    repetitions integer NOT NULL CHECK (repetitions >= 0),
    lapses integer NOT NULL CHECK (lapses >= 0),
    version integer NOT NULL CHECK (version >= 1),
    last_rating text NOT NULL CHECK (last_rating IN ('again','hard','good','easy')),
    last_reviewed_at timestamptz NOT NULL,
    last_request_id uuid NOT NULL
);
ALTER TABLE public.flashcard_review_state ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE public.flashcard_review_state FROM PUBLIC, anon, authenticated;
-- No direct client policies: the existing authorized backend is the only access path.
