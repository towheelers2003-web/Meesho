import { createClient } from '@supabase/supabase-js';

// Names are deliberately NOT the plain NEXT_PUBLIC_SUPABASE_* ones: the Vercel
// Supabase integration overwrites those at build time with its own project.
export const supabase = createClient(
  process.env.NEXT_PUBLIC_MEESHO_SUPABASE_URL,
  process.env.NEXT_PUBLIC_MEESHO_SUPABASE_ANON_KEY
);
