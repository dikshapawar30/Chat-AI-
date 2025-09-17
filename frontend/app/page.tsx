// "use client";

// import { useState } from "react";

// type Source = {
//   filename: string;
//   page?: number | null;
//   sheet?: string | null;
// };

// type QA = {
//   question: string;
//   answer: string;
//   sources?: Source[];
// };

// const API_BASE =
//   process.env.NEXT_PUBLIC_API_BASE?.replace(/\/$/, "") || "http://localhost:8000";

// export default function Home() {
//   const [file, setFile] = useState<File | null>(null);
//   const [question, setQuestion] = useState("");
//   const [qaList, setQaList] = useState<QA[]>([]);
//   const [loadingAsk, setLoadingAsk] = useState(false);
//   const [loadingUpload, setLoadingUpload] = useState(false);

//   const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
//     if (e.target.files?.[0]) setFile(e.target.files[0]);
//   };

//   const handleNewChatReset = async () => {
//     await fetch(`${API_BASE}/reset`, { method: "POST" });
//     setQaList([]);
//     setFile(null);
//     alert("New session started. Index cleared.");
//   };

//   const handleUpload = async () => {
//     if (!file) return alert("Please choose a file first.");
//     setLoadingUpload(true);
//     try {
//       const fd = new FormData();
//       fd.append("files", file);

//       const res = await fetch(`${API_BASE}/upload`, {
//         method: "POST",
//         body: fd,
//       });

//       console.log("Upload → status:", res.status);

//       let data;
//       try {
//         data = await res.json();
//       } catch (e) {
//         console.error("❌ Failed to parse JSON from backend:", e);
//         const text = await res.text();
//         console.error("Raw backend response:", text);
//         alert("Backend did not return valid JSON. Check logs.");
//         return;
//       }

//       console.log("✅ Upload response:", data);

//       if (!res.ok) {
//         alert(`Upload failed ${res.status}: ${data?.detail || "Unknown error"}`);
//         return;
//       }

//       if (data.total_chunks === 0) {
//         alert(
//           "Uploaded, but no chunks extracted (maybe empty or image-only PDF without OCR)."
//         );
//       } else {
//         alert(`Uploaded ${file.name} → ${data.total_chunks} chunks indexed.`);
//       }
//     } catch (e) {
//       console.error("❌ Upload error:", e);
//       alert("Upload failed. Could not reach backend.");
//     } finally {
//       setLoadingUpload(false);
//     }
//   };

//   const handleAsk = async () => {
//     console.log("1")
//     const q = question.trim();
//     console.log("2")

//     if (!q) return;
//     console.log("1")

//     setLoadingAsk(true);
//     console.log("1")

//     try {
//     console.log("1")

//       const resp = await fetch(`${API_BASE}/chat`, {
//         method: "POST",
//         headers: { "Content-Type": "application/json" },
//         body: JSON.stringify({ question: q }),
//       });
//       console.log("1")

//       console.log("Ask → status:", resp.status);

//       let data;
//       try {
//         data = await resp.json();
//       } catch (e) {
//         console.error("❌ Failed to parse JSON from backend:", e);
//         const text = await resp.text();
//         console.error("Raw backend response:", text);
//         alert("Backend did not return valid JSON. Check logs.");
//         return;
//       }

//       console.log("✅ Ask response:", data);

//       if (!resp.ok) {
//         alert(`Backend error ${resp.status}: ${data?.detail || "Unknown error"}`);
//         return;
//       }

//       setQaList((prev) => [
//         ...prev,
//         {
//           question: q,
//           answer: data.answer || "No answer.",
//           sources: data.sources || [],
//         },
//       ]);
//       setQuestion("");
//     } catch (err) {
//       console.error("❌ Network error:", err);
//       alert("Ask failed. Could not reach backend.");
//     } finally {
//       setLoadingAsk(false);
//     }
//   };

//   const handleEnter = (e: React.KeyboardEvent<HTMLInputElement>) => {
//     if (!loadingAsk && e.key === "Enter") handleAsk();
//   };

//   return (
//     <div className="flex h-screen bg-[#F7F7F8] dark:bg-[#202123]">
//       {/* Sidebar */}
//       <aside className="w-[260px] flex flex-col border-r border-gray-300 dark:border-gray-700">
//         <div className="flex items-center justify-between p-4 border-b border-gray-300 dark:border-gray-700">
//           <div className="text-xl font-bold text-[#343541] dark:text-[#ECECEC]">
//             CHAT AI+
//           </div>
//           <button
//             onClick={handleNewChatReset}
//             className="flex items-center justify-center p-2 rounded-md hover:bg-gray-200 dark:hover:bg-gray-700"
//             title="Start New Chat (reset index)"
//           >
//             +
//           </button>
//         </div>

//         <div className="p-4">
//           <button
//             onClick={handleNewChatReset}
//             className="w-full flex items-center justify-center bg-[#6366F1] text-white py-2 rounded-md hover:bg-[#5850EC] transition-colors"
//           >
//             New chat (reset)
//           </button>
//         </div>

//         <div className="flex-1 overflow-y-auto px-4 py-2 text-sm text-gray-700 dark:text-gray-300">
//           <div className="flex justify-between items-center mb-2">
//             <p className="text-xs font-semibold uppercase text-gray-500 dark:text-gray-400">
//               Your conversations
//             </p>
//             <button
//               onClick={() => setQaList([])}
//               className="text-xs text-[#6366F1] hover:underline"
//             >
//               Clear All
//             </button>
//           </div>
//           <ul className="space-y-2">
//             <li className="flex justify-between items-center p-2 rounded-md hover:bg-gray-200 dark:hover:bg-gray-700 cursor-pointer">
//               Document Chat
//             </li>
//           </ul>
//         </div>

//         <div className="p-4 border-t border-gray-300 dark:border-gray-700">
//           <div className="text-xs text-gray-500">
//             Latest uploads are used. Old sessions won’t leak answers.
//           </div>
//         </div>
//       </aside>

//       {/* Main */}
//       <main className="flex-1 flex flex-col">
//         {/* Header */}
//         <header className="flex items-center justify-between p-4 border-b border-gray-300 dark:border-gray-700 bg-white dark:bg-[#343541]">
//           <div className="text-lg font-bold text-gray-800 dark:text-[#ECECEC]">
//             Welcome to CHAT AI
//           </div>
//           <div className="flex items-center space-x-2">
//             <input
//               type="file"
//               accept=".pdf,.docx,.txt,.csv,.xls,.xlsx"
//               onChange={handleFileChange}
//               className="hidden"
//               id="file-upload"
//             />
//             <label
//               htmlFor="file-upload"
//               className="flex items-center justify-center p-2 rounded-md hover:bg-gray-200 dark:hover:bg-gray-700 cursor-pointer text-gray-700 dark:text-gray-300"
//             >
//               {file ? file.name : "Upload Doc"}
//             </label>
//             <button
//               onClick={handleUpload}
//               disabled={loadingUpload || !file}
//               className="p-2 rounded-md hover:bg-gray-200 dark:hover:bg-gray-700 text-gray-700 dark:text-gray-300 disabled:opacity-50"
//             >
//               {loadingUpload ? "..." : "Go"}
//             </button>
//           </div>
//         </header>

//         {/* Chat */}
//         <div className="flex-1 overflow-y-auto p-4 space-y-4 bg-[#F7F7F8] dark:bg-[#343541]">
//           {qaList.length === 0 ? (
//             <div className="text-center text-gray-500 dark:text-gray-400 mt-20">
//               <h2 className="mt-4 text-lg font-bold">Ask anything</h2>
//               <p className="text-sm text-gray-600 dark:text-gray-500">
//                 Upload a doc and start asking
//               </p>
//             </div>
//           ) : (
//             qaList.map((qa, idx) => {
//               const isFallback = qa.answer?.startsWith("⚠️");
//               return (
//                 <div key={idx} className="space-y-4">
//                   {/* User bubble */}
//                   <div className="flex justify-end">
//                     <div className="bg-[#6366F1] text-white p-3 rounded-lg max-w-[70%]">
//                       <p className="font-semibold mb-1">You</p>
//                       <p>{qa.question}</p>
//                     </div>
//                   </div>

//                   {/* AI bubble */}
//                   <div className="flex items-start">
//                     <div
//                       className={`p-3 rounded-lg max-w-[70%] ${
//                         isFallback
//                           ? "bg-yellow-100 text-yellow-800 dark:bg-yellow-900 dark:text-yellow-200"
//                           : "bg-gray-200 dark:bg-[#40414F] text-gray-800 dark:text-[#D1D5DB]"
//                       }`}
//                     >
//                       <p className="font-semibold mb-1">CHAT A.I+</p>
//                       <p style={{ whiteSpace: "pre-wrap" }}>{qa.answer}</p>

//                       {!isFallback && qa.sources && qa.sources.length > 0 && (
//                         <div className="mt-3 text-xs">
//                           <p className="font-semibold">Sources:</p>
//                           <ul className="list-disc list-inside">
//                             {qa.sources.map((s, i) => (
//                               <li key={i}>
//                                 {s.filename}
//                                 {typeof s.page === "number" && s.page
//                                   ? ` — Page ${s.page}`
//                                   : s.sheet
//                                   ? ` — Sheet: ${s.sheet}`
//                                   : ""}
//                               </li>
//                             ))}
//                           </ul>
//                         </div>
//                       )}
//                     </div>
//                   </div>
//                 </div>
//               );
//             })
//           )}
//         </div>

//         {/* Input */}
//         <div className="p-4 bg-white dark:bg-[#343541] border-t border-gray-300 dark:border-gray-700">
//           <div className="relative flex items-center">
//             <input
//               type="text"
//               value={question}
//               onChange={(e) => setQuestion(e.target.value)}
//               onKeyDown={handleEnter}
//               placeholder="What's in your mind?..."
//               className="flex-1 border border-gray-300 dark:border-gray-700 rounded-md py-2 pl-4 pr-10 bg-white dark:bg-[#40414F] text-gray-800 dark:text-[#D1D5DB] focus:outline-none focus:ring-2 focus:ring-[#6366F1]"
//               disabled={loadingAsk}
//             />
//             <button
//               onClick={handleAsk}
//               disabled={loadingAsk}
//               className="absolute right-3 text-gray-500 hover:text-gray-700 dark:hover:text-gray-300"
//               title="Send"
//             >
//               ➤
//             </button>
//           </div>
//         </div>
//       </main>
//     </div>
//   );
// }

"use client";

import { useState } from "react";
import { SignedIn, SignedOut, SignInButton } from "@clerk/nextjs";

type Source = {
  filename: string;
  page?: number | null;
  sheet?: string | null;
};

type QA = {
  question: string;
  answer: string;
  sources?: Source[];
};

const API_BASE =
  process.env.NEXT_PUBLIC_API_BASE?.replace(/\/$/, "") || "http://localhost:8000";

export default function Home() {
  const [file, setFile] = useState<File | null>(null);
  const [question, setQuestion] = useState("");
  const [qaList, setQaList] = useState<QA[]>([]);
  const [loadingAsk, setLoadingAsk] = useState(false);
  const [loadingUpload, setLoadingUpload] = useState(false);

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files?.[0]) setFile(e.target.files[0]);
  };

  const handleNewChatReset = async () => {
    await fetch(`${API_BASE}/reset`, { method: "POST" });
    setQaList([]);
    setFile(null);
    alert("New session started. Index cleared.");
  };

  const handleUpload = async () => {
    if (!file) return alert("Please choose a file first.");
    setLoadingUpload(true);
    try {
      const fd = new FormData();
      fd.append("files", file);

      const res = await fetch(`${API_BASE}/upload`, {
        method: "POST",
        body: fd,
      });

      console.log("Upload → status:", res.status);

      let data;
      try {
        data = await res.json();
      } catch (e) {
        console.error("❌ Failed to parse JSON from backend:", e);
        const text = await res.text();
        console.error("Raw backend response:", text);
        alert("Backend did not return valid JSON. Check logs.");
        return;
      }

      console.log("✅ Upload response:", data);

      if (!res.ok) {
        alert(`Upload failed ${res.status}: ${data?.detail || "Unknown error"}`);
        return;
      }

      if (data.total_chunks === 0) {
        alert(
          "Uploaded, but no chunks extracted (maybe empty or image-only PDF without OCR)."
        );
      } else {
        alert(`Uploaded ${file.name} → ${data.total_chunks} chunks indexed.`);
      }
    } catch (e) {
      console.error("❌ Upload error:", e);
      alert("Upload failed. Could not reach backend.");
    } finally {
      setLoadingUpload(false);
    }
  };

  const handleAsk = async () => {
    const q = question.trim();
    if (!q) return;

    setLoadingAsk(true);

    try {
      const resp = await fetch(`${API_BASE}/chat`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: q }),
      });

      console.log("Ask → status:", resp.status);

      let data;
      try {
        data = await resp.json();
      } catch (e) {
        console.error("❌ Failed to parse JSON from backend:", e);
        const text = await resp.text();
        console.error("Raw backend response:", text);
        alert("Backend did not return valid JSON. Check logs.");
        return;
      }

      console.log("✅ Ask response:", data);

      if (!resp.ok) {
        alert(`Backend error ${resp.status}: ${data?.detail || "Unknown error"}`);
        return;
      }

      setQaList((prev) => [
        ...prev,
        {
          question: q,
          answer: data.answer || "No answer.",
          sources: data.sources || [],
        },
      ]);
      setQuestion("");
    } catch (err) {
      console.error("❌ Network error:", err);
      alert("Ask failed. Could not reach backend.");
    } finally {
      setLoadingAsk(false);
    }
  };

  const handleEnter = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (!loadingAsk && e.key === "Enter") handleAsk();
  };

  return (
    <div className="flex h-screen bg-[#F7F7F8] dark:bg-[#202123]">
      {/* If signed out → show welcome + Sign In */}
      <SignedOut>
        <div className="m-auto text-center">
          <h2 className="text-2xl font-bold mb-4">Welcome to CHAT AI+</h2>
          <p className="mb-6">Please sign in to continue.</p>
          <SignInButton mode="modal">
            <button className="bg-indigo-600 text-white px-4 py-2 rounded-md hover:bg-indigo-500">
              Sign In
            </button>
          </SignInButton>
        </div>
      </SignedOut>

      {/* If signed in → show full chat UI */}
      <SignedIn>
        {/* Sidebar */}
        <aside className="w-[260px] flex flex-col border-r border-gray-300 dark:border-gray-700">
          <div className="flex items-center justify-between p-4 border-b border-gray-300 dark:border-gray-700">
            <div className="text-xl font-bold text-[#343541] dark:text-[#ECECEC]">
              CHAT AI+
            </div>
            <button
              onClick={handleNewChatReset}
              className="flex items-center justify-center p-2 rounded-md hover:bg-gray-200 dark:hover:bg-gray-700"
              title="Start New Chat (reset index)"
            >
              +
            </button>
          </div>

          <div className="p-4">
            <button
              onClick={handleNewChatReset}
              className="w-full flex items-center justify-center bg-[#6366F1] text-white py-2 rounded-md hover:bg-[#5850EC] transition-colors"
            >
              New chat (reset)
            </button>
          </div>

          <div className="flex-1 overflow-y-auto px-4 py-2 text-sm text-gray-700 dark:text-gray-300">
            <div className="flex justify-between items-center mb-2">
              <p className="text-xs font-semibold uppercase text-gray-500 dark:text-gray-400">
                Your conversations
              </p>
              <button
                onClick={() => setQaList([])}
                className="text-xs text-[#6366F1] hover:underline"
              >
                Clear All
              </button>
            </div>
            <ul className="space-y-2">
              <li className="flex justify-between items-center p-2 rounded-md hover:bg-gray-200 dark:hover:bg-gray-700 cursor-pointer">
                Document Chat
              </li>
            </ul>
          </div>

          <div className="p-4 border-t border-gray-300 dark:border-gray-700">
            <div className="text-xs text-gray-500">
              Latest uploads are used. Old sessions won’t leak answers.
            </div>
          </div>
        </aside>

        {/* Main */}
        <main className="flex-1 flex flex-col">
          {/* Header */}
          <header className="flex items-center justify-between p-4 border-b border-gray-300 dark:border-gray-700 bg-white dark:bg-[#343541]">
            <div className="text-lg font-bold text-gray-800 dark:text-[#ECECEC]">
              Welcome to CHAT AI
            </div>
            <div className="flex items-center space-x-2">
              <input
                type="file"
                accept=".pdf,.docx,.txt,.csv,.xls,.xlsx"
                onChange={handleFileChange}
                className="hidden"
                id="file-upload"
              />
              <label
                htmlFor="file-upload"
                className="flex items-center justify-center p-2 rounded-md hover:bg-gray-200 dark:hover:bg-gray-700 cursor-pointer text-gray-700 dark:text-gray-300"
              >
                {file ? file.name : "Upload Doc"}
              </label>
              <button
                onClick={handleUpload}
                disabled={loadingUpload || !file}
                className="p-2 rounded-md hover:bg-gray-200 dark:hover:bg-gray-700 text-gray-700 dark:text-gray-300 disabled:opacity-50"
              >
                {loadingUpload ? "..." : "Go"}
              </button>
            </div>
          </header>

          {/* Chat */}
          <div className="flex-1 overflow-y-auto p-4 space-y-4 bg-[#F7F7F8] dark:bg-[#343541]">
            {qaList.length === 0 ? (
              <div className="text-center text-gray-500 dark:text-gray-400 mt-20">
                <h2 className="mt-4 text-lg font-bold">Ask anything</h2>
                <p className="text-sm text-gray-600 dark:text-gray-500">
                  Upload a doc and start asking
                </p>
              </div>
            ) : (
              qaList.map((qa, idx) => {
                const isFallback = qa.answer?.startsWith("⚠️");
                return (
                  <div key={idx} className="space-y-4">
                    {/* User bubble */}
                    <div className="flex justify-end">
                      <div className="bg-[#6366F1] text-white p-3 rounded-lg max-w-[70%]">
                        <p className="font-semibold mb-1">You</p>
                        <p>{qa.question}</p>
                      </div>
                    </div>

                    {/* AI bubble */}
                    <div className="flex items-start">
                      <div
                        className={`p-3 rounded-lg max-w-[70%] ${
                          isFallback
                            ? "bg-yellow-100 text-yellow-800 dark:bg-yellow-900 dark:text-yellow-200"
                            : "bg-gray-200 dark:bg-[#40414F] text-gray-800 dark:text-[#D1D5DB]"
                        }`}
                      >
                        <p className="font-semibold mb-1">CHAT A.I+</p>
                        <p style={{ whiteSpace: "pre-wrap" }}>{qa.answer}</p>

                        {!isFallback && qa.sources && qa.sources.length > 0 && (
                          <div className="mt-3 text-xs">
                            <p className="font-semibold">Sources:</p>
                            <ul className="list-disc list-inside">
                              {qa.sources.map((s, i) => (
                                <li key={i}>
                                  {s.filename}
                                  {typeof s.page === "number" && s.page
                                    ? ` — Page ${s.page}`
                                    : s.sheet
                                    ? ` — Sheet: ${s.sheet}`
                                    : ""}
                                </li>
                              ))}
                            </ul>
                          </div>
                        )}
                      </div>
                    </div>
                  </div>
                );
              })
            )}
          </div>

          {/* Input */}
          <div className="p-4 bg-white dark:bg-[#343541] border-t border-gray-300 dark:border-gray-700">
            <div className="relative flex items-center">
              <input
                type="text"
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
                onKeyDown={handleEnter}
                placeholder="What's in your mind?..."
                className="flex-1 border border-gray-300 dark:border-gray-700 rounded-md py-2 pl-4 pr-10 bg-white dark:bg-[#40414F] text-gray-800 dark:text-[#D1D5DB] focus:outline-none focus:ring-2 focus:ring-[#6366F1]"
                disabled={loadingAsk}
              />
              <button
                onClick={handleAsk}
                disabled={loadingAsk}
                className="absolute right-3 text-gray-500 hover:text-gray-700 dark:hover:text-gray-300"
                title="Send"
              >
                ➤
              </button>
            </div>
          </div>
        </main>
      </SignedIn>
    </div>
  );
}

