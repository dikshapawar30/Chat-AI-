// frontend/app/components/SupabaseProvider.tsx
"use client";

import React, { ReactNode, createContext, useContext, useEffect, useState } from "react";
import { supabase } from "../lib/supabaseClient"; // components -> ../lib
import type { Session } from "@supabase/supabase-js";

type Context = { session: Session | null };
const SupabaseContext = createContext<Context>({ session: null });

export function useSupabaseSession() {
  return useContext(SupabaseContext);
}

export default function SupabaseProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<Session | null>(null);

  useEffect(() => {
    let mounted = true;

    // initial load (getSession returns { data: { session } })
    supabase.auth
      .getSession()
      .then(({ data }) => {
        if (!mounted) return;
        setSession(data.session ?? null);
        // console.log("initial session:", data.session);
      })
      .catch((err) => {
        console.error("Supabase getSession error:", err);
      });

    // onAuthStateChange callback signature: (event, session) => { ... }
    const authListener = supabase.auth.onAuthStateChange((_event, session) => {
      if (!mounted) return;
      // session here is Session | null (not { session: ... })
      setSession(session ?? null);
      // console.log("auth change", _event, session);
    });

    return () => {
      mounted = false;
      // unsubscribe safely (SDK returns { data: { subscription } } shape)
      try {
        authListener?.data?.subscription?.unsubscribe?.();
      } catch (e) {
        console.warn("Error unsubscribing auth listener:", e);
      }
    };
  }, []);

  return <SupabaseContext.Provider value={{ session }}>{children}</SupabaseContext.Provider>;
}

