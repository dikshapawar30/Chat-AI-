// "use client";
// import { useState } from "react";
// import { supabase } from "@/lib/supabaseClient";
// import { useRouter } from "next/navigation";

// export default function SignInPage() {
//   const [email, setEmail] = useState("");
//   const [message, setMessage] = useState("");
//   const router = useRouter();

//   async function handleSignIn(e: React.FormEvent) {
//     e.preventDefault();

//     const { error } = await supabase.auth.signInWithOtp({
//       email,
//     });

//     if (error) {
//       setMessage(error.message);
//     } else {
//       setMessage("Magic link sent! Check your email.");
//     }
//   }

//   return (
//     <div className="flex justify-center items-center min-h-screen">
//       <form onSubmit={handleSignIn} className="p-6 border rounded space-y-4">
//         <h1 className="text-xl font-bold">Sign In</h1>
//         <input
//           type="email"
//           placeholder="you@example.com"
//           value={email}
//           onChange={(e) => setEmail(e.target.value)}
//           required
//           className="w-full p-2 border rounded"
//         />
//         <button
//           type="submit"
//           className="w-full p-2 bg-blue-600 text-white rounded"
//         >
//           Send Magic Link
//         </button>
//         {message && <p className="text-sm mt-2">{message}</p>}
//       </form>
//     </div>
//   );
// }

"use client";
import { useState } from "react";
import { supabase } from "@/lib/supabaseClient";
import { useRouter } from "next/navigation";

export default function SignInPage() {
  const [email, setEmail] = useState("");
  const [message, setMessage] = useState("");
  const [loading, setLoading] = useState(false);
  const router = useRouter();

  // ---------- Email Magic Link ----------
  async function handleSignIn(e: React.FormEvent) {
    e.preventDefault();
    setLoading(true);
    setMessage("");

    const { error } = await supabase.auth.signInWithOtp({ email });

    if (error) setMessage(error.message);
    else setMessage("Magic link sent! Check your email.");

    setLoading(false);
  }

  // ---------- Google OAuth ----------
  async function handleGoogleSignIn() {
    setLoading(true);
    setMessage("");

    const { error } = await supabase.auth.signInWithOAuth({
      provider: "google",
      options: {
        redirectTo: window.location.origin, // must match Supabase + Google settings
      },
    });

    if (error) {
      setMessage(error.message);
      setLoading(false);
    }
    // no else needed: user will be redirected to Google → back to your app
  }

  return (
    <div className="flex justify-center items-center min-h-screen">
      <form
        onSubmit={handleSignIn}
        className="p-6 border rounded space-y-4 w-full max-w-md"
      >
        <h1 className="text-xl font-bold">Sign In</h1>

        {/* Email input */}
        <input
          type="email"
          placeholder="you@example.com"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          required
          className="w-full p-2 border rounded"
        />

        {/* Magic link button */}
        <button
          type="submit"
          disabled={loading}
          className="w-full p-2 bg-blue-600 text-white rounded"
        >
          {loading ? "Please wait..." : "Send Magic Link"}
        </button>

        {/* Divider */}
        <div className="text-center my-2 text-sm text-gray-500">or</div>

        {/* Google button */}
        <button
          type="button"
          onClick={handleGoogleSignIn}
          disabled={loading}
          className="w-full flex items-center justify-center gap-3 px-4 py-2 border rounded bg-white text-black hover:bg-gray-100"
        >
          <svg
            className="w-5 h-5"
            viewBox="0 0 533.5 544.3"
            xmlns="http://www.w3.org/2000/svg"
          >
            <path
              fill="#4285F4"
              d="M533.5 278.4c0-18.6-1.6-37.1-4.8-54.7H272.1v103.6h146.1c-6.6 35.6-27.6 63.3-59.1 82.9v68h95.1c55.6-51.1 88.3-126.9 88.3-200z"
            />
            <path
              fill="#34A853"
              d="M272.1 544.3c80.7 0 148.6-26.8 198-72.9l-95.1-68c-26.3 17.7-60 28.1-102.9 28.1-79 0-146-53.3-170.1-125.1H6.4v78.8C55 483 155.3 544.3 272.1 544.3z"
            />
            <path
              fill="#FBBC05"
              d="M102 323.4c-9.9-29.6-9.9-61.6 0-91.2V153.4H6.4C-6.1 193.6-6.1 266.6 6.4 306.8l95.6 16.6z"
            />
            <path
              fill="#EA4335"
              d="M272.1 107.7c43.7 0 82.9 15 113.8 44l85.6-85.6C417.4 20.2 345.9-0 272.1-0 155.3 0 55 61.3 6.4 153.4l95.6 78.8C126.1 160.9 193.1 107.7 272.1 107.7z"
            />
          </svg>
          Continue with Google
        </button>

        {/* Message */}
        {message && <p className="text-sm mt-2 text-center">{message}</p>}
      </form>
    </div>
  );
}
