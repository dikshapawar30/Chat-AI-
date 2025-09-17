// frontend/app/components/InlineHeader.tsx
"use client";

import React from "react";
import Link from "next/link";
import { useSupabaseSession } from "./SupabaseProvider"; // hook exported from your provider
import { supabase } from "../lib/supabaseClient"; // relative path from components -> ../lib

export default function InlineHeader() {
  const { session } = useSupabaseSession();

  async function signOut() {
    await supabase.auth.signOut();
  }

  return (
    <header className="w-full px-6 py-4 border-b bg-white/90">
      <div className="max-w-6xl mx-auto flex items-center justify-between">
        <Link href="/">
          <span className="font-semibold text-lg cursor-pointer">YourChatBot</span>
        </Link>

        <nav>
          <div className="flex items-center gap-4">
            <Link href="/chat">Chat</Link>

            {session ? (
              <div className="flex items-center gap-3">
                <div className="text-sm">{session.user?.email ?? "User"}</div>
                <button onClick={signOut} className="ml-2 px-3 py-1 border rounded text-sm">
                  Sign out
                </button>
              </div>
            ) : (
              <Link href="/sign-in" className="px-3 py-1 border rounded text-sm">
                Sign in
              </Link>
            )}
          </div>
        </nav>
      </div>
    </header>
  );
}
