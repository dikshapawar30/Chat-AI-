// frontend/app/layout.tsx  (server component)
import "./globals.css";
import SupabaseProvider from "@/components/SupabaseProvider";
import InlineHeader from "@/components/InlineHeader"; // client component

export const metadata = {
  title: "Chat",
  description: "Chat app",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>
        {/* SupabaseProvider is a client component — it's fine to render it here */}
        <SupabaseProvider>
          <InlineHeader />
          <main>{children}</main>
        </SupabaseProvider>
      </body>
    </html>
  );
}
