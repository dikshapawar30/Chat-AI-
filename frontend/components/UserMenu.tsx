"use client";
import { useSupabaseSession } from "./SupabaseProvider";
import { supabase } from "@/lib/supabaseClient";

export default function UserMenu() {
  const { session } = useSupabaseSession();

  const handleSignOut = async () => {
    await supabase.auth.signOut();
  };

  if (!session?.user) return null;

  const user = session.user;
  const email = user.email ?? user.user_metadata?.email;

  return (
    <div className="flex items-center gap-3">
      {user.user_metadata?.avatar_url && (
        <img src={user.user_metadata.avatar_url} alt="avatar" className="w-8 h-8 rounded-full" />
      )}
      <div className="text-sm">{email ?? user.user_metadata?.full_name ?? "User"}</div>
      <button onClick={handleSignOut} className="px-2 py-1 text-sm border rounded">Sign out</button>
    </div>
  );
}
