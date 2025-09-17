// app/sign-up/page.tsx
"use client";
import { useState } from "react";
import { supabase } from "@/lib/supabaseClient";

export default function SignUpPage() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [message, setMessage] = useState("");
  const [loading, setLoading] = useState(false);

  async function handleSignUp(e: React.FormEvent) {
    e.preventDefault();
    setLoading(true);
    setMessage("");

    const { error } = await supabase.auth.signUp({
      email,
      password,
    });

    if (error) setMessage(error.message);
    else setMessage("Account created! Check your email to confirm.");
    setLoading(false);
  }

  const signUpWithGoogle = async () => {
    setLoading(true);
    setMessage("");
    try {
      const { error } = await supabase.auth.signInWithOAuth({
        provider: "google",
        options: {
          redirectTo: typeof window !== "undefined" ? window.location.origin + "/" : undefined,
        },
      });
      if (error) {
        setMessage(error.message);
        setLoading(false);
      } else {
        console.log("Google OAuth started");
      }
    } catch (err: any) {
      setMessage(err?.message || "Google sign up error");
      setLoading(false);
    }
  };

  return (
    <div className="flex justify-center items-center min-h-screen">
      <form onSubmit={handleSignUp} className="p-6 border rounded space-y-4 w-full max-w-md">
        <h1 className="text-xl font-bold">Sign Up</h1>

        <input
          type="email"
          placeholder="you@example.com"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          required
          className="w-full p-2 border rounded"
        />

        <input
          type="password"
          placeholder="Password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          required
          className="w-full p-2 border rounded"
        />

        <button type="submit" className="w-full p-2 bg-green-600 text-white rounded" disabled={loading}>
          {loading ? "Please wait..." : "Sign Up"}
        </button>

        <div className="text-center my-2 text-sm text-gray-500">or</div>

        <button
          type="button"
          onClick={signUpWithGoogle}
          className="w-full flex items-center justify-center gap-3 px-4 py-2 border rounded bg-white hover:bg-gray-100"
          disabled={loading}
        >
          <svg className="w-5 h-5" viewBox="0 0 533.5 544.3" xmlns="http://www.w3.org/2000/svg">
            <path fill="#4285F4" d="M533.5 278.4c0-18.6-1.6-37.1-4.8-54.7H272.1v103.6h146.1c-6.6 35.6-27.6 63.3-59.1 82.9v68h95.1c55.6-51.1 88.3-126.9 88.3-200z"/>
            <path fill="#34A853" d="M272.1 544.3c80.7 0 148.6-26.8 198-72.9l-95.1-68c-26.3 17.7-60 28.1-102.9 28.1-79 0-146-53.3-170.1-125.1H6.4v78.8C55 483 155.3 544.3 272.1 544.3z"/>
            <path fill="#FBBC05" d="M102 323.4c-9.9-29.6-9.9-61.6 0-91.2V153.4H6.4C-6.1 193.6-6.1 266.6 6.4 306.8l95.6 16.6z"/>
            <path fill="#EA4335" d="M272.1 107.7c43.7 0 82.9 15 113.8 44l85.6-85.6C417.4 20.2 345.9-0 272.1-0 155.3 0 55 61.3 6.4 153.4l95.6 78.8C126.1 160.9 193.1 107.7 272.1 107.7z"/>
          </svg>
          Continue with Google
        </button>

        {message && <p className="text-sm mt-2 text-center">{message}</p>}
      </form>
    </div>
  );
}
