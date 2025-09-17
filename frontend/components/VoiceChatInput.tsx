// frontend/app/components/VoiceChatInput.tsx
"use client";

import React, { useEffect, useRef, useState } from "react";

type Props = {
  value: string;
  onChange: (v: string) => void;
  onSend: () => Promise<void> | void;
  voice?: string;
  rate?: number;
  pitch?: number;
};

export default function VoiceChatInput({
  value,
  onChange,
  onSend,
  voice,
  rate = 1,
  pitch = 1,
}: Props) {
  const [listening, setListening] = useState(false);
  const [supportedRecognition, setSupportedRecognition] = useState<boolean | null>(null);
  const [supportedSynthesis, setSupportedSynthesis] = useState<boolean | null>(null);

  const recognitionRef = useRef<any>(null);
  const utteranceRef = useRef<SpeechSynthesisUtterance | null>(null);

  useEffect(() => {
    // feature detection (use any to avoid TS DOM lib mismatch)
    const SpeechRecognition: any =
      (globalThis as any).SpeechRecognition || (globalThis as any).webkitSpeechRecognition || null;

    setSupportedRecognition(Boolean(SpeechRecognition));
    if (SpeechRecognition) {
      const r = new SpeechRecognition();
      r.continuous = false;
      r.interimResults = true;
      r.lang = "en-US";
      recognitionRef.current = r;
    } else {
      recognitionRef.current = null;
    }

    setSupportedSynthesis(Boolean((globalThis as any).speechSynthesis));

    return () => {
      // cleanup
      if (recognitionRef.current) {
        try {
          recognitionRef.current.onresult = null;
          recognitionRef.current.onend = null;
          recognitionRef.current.onerror = null;
        } catch (e) {
          // ignore
        }
      }
    };
  }, []);

  // Start recognition
  const startListening = () => {
    const r = recognitionRef.current;
    if (!r) {
      alert("Speech recognition is not supported in this browser.");
      return;
    }

    setListening(true);

    let interimTranscript = "";

    r.onresult = (event: any) => {
      // event.results is a SpeechRecognitionResultList
      let final = "";
      interimTranscript = "";

      for (let i = event.resultIndex; i < event.results.length; ++i) {
        const res = event.results[i];
        if (res.isFinal) {
          final += res[0].transcript;
        } else {
          interimTranscript += res[0].transcript;
        }
      }

      // update parent with final or interim transcript
      if (final) {
        onChange(final);
      } else if (interimTranscript) {
        onChange(interimTranscript);
      }
    };

    r.onerror = (ev: any) => {
      console.warn("Speech recognition error", ev);
      setListening(false);
      try {
        r.stop();
      } catch {
        /* ignore */
      }
    };

    r.onend = () => {
      // recognition ended — ensure listening state off
      setListening(false);
    };

    try {
      r.start();
    } catch (e) {
      console.warn("Could not start recognition:", e);
      setListening(false);
    }
  };

  const stopListening = () => {
    const r = recognitionRef.current;
    if (!r) return;
    try {
      r.stop();
    } catch (e) {
      /* ignore */
    } finally {
      setListening(false);
    }
  };

  // Text-to-speech helper
  const speakText = (text: string) => {
    if (!(globalThis as any).speechSynthesis) {
      alert("Speech synthesis not supported in this browser.");
      return;
    }

    // stop any current utterances
    try {
      (globalThis as any).speechSynthesis.cancel();
    } catch {}

    const u = new SpeechSynthesisUtterance(text);
    u.rate = rate;
    u.pitch = pitch;

    if (voice) {
      const voices = (globalThis as any).speechSynthesis.getVoices?.() || [];
      const match = voices.find((v: any) => v.name === voice || v.lang === voice);
      if (match) u.voice = match;
    }

    utteranceRef.current = u;
    (globalThis as any).speechSynthesis.speak(u);
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Enter") {
      e.preventDefault();
      onSend();
    }
  };

  return (
    <div className="w-full">
      <div className="flex gap-2 items-center">
        <input
          aria-label="Chat input"
          className="flex-1 p-2 border rounded-md bg-white dark:bg-[#40414F] text-gray-800 dark:text-[#D1D5DB]"
          type="text"
          value={value}
          onChange={(e) => onChange(e.target.value)}
          onKeyDown={handleKeyDown}
          placeholder="Type your question or press the mic to speak..."
        />

        <button
          type="button"
          onClick={() => (listening ? stopListening() : startListening())}
          title={supportedRecognition ? (listening ? "Stop recording" : "Record using mic") : "Speech Recognition not supported"}
          className={`p-2 rounded-md border ${listening ? "bg-red-500 text-white" : "bg-white dark:bg-[#3b3b3b]"}`}
        >
          {listening ? "■" : "🎤"}
        </button>

        <button
          type="button"
          onClick={() => onSend()}
          title="Send"
          className="px-3 py-2 bg-green-600 text-white rounded-md"
        >
          Send
        </button>
      </div>

      <div className="mt-2 flex items-center gap-3 text-sm text-gray-500">
        <button
          type="button"
          onClick={() => {
            // speak input text if nothing else
            if (!value) {
              alert("No text to play");
              return;
            }
            speakText(value);
          }}
          disabled={!supportedSynthesis}
          className="px-2 py-1 border rounded-md"
        >
          🔊 Play
        </button>

        <div>
          {supportedRecognition === null
            ? "Checking mic..."
            : supportedRecognition
            ? listening
              ? "Listening..."
              : "Tap mic to speak"
            : "Mic not supported"}
        </div>
      </div>
    </div>
  );
}
