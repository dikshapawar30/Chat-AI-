"use client";
import { supabase } from "@/lib/supabaseClient";

export default function LoginButton() {
  const handleGoogle = async () => {
    await supabase.auth.signInWithOAuth({
      provider: "google",
      options: { redirectTo: window.location.origin }
    });
  };

  return (
    <button onClick={handleGoogle} className="px-3 py-2 bg-indigo-600 text-white rounded">
      Login with Google
    </button>
  );
}
