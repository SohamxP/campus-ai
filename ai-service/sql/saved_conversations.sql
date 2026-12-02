-- Additive, opt-in saved conversations. No direct browser access.
CREATE TABLE IF NOT EXISTS public.saved_conversations (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    course_id uuid NOT NULL REFERENCES public.courses(id) ON DELETE CASCADE,
    title text NOT NULL DEFAULT 'New conversation' CHECK (length(title) BETWEEN 1 AND 120),
    turns jsonb NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(turns) = 'array' AND jsonb_array_length(turns) <= 50),
    revision integer NOT NULL DEFAULT 0 CHECK (revision >= 0 AND revision <= 50),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS saved_conversations_course_updated_idx
    ON public.saved_conversations(course_id, updated_at DESC, id);
ALTER TABLE public.saved_conversations ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE public.saved_conversations FROM PUBLIC, anon, authenticated;
