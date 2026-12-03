import type { Metadata } from "next";

import "./globals.css";
import { AuthProvider } from "@/lib/auth";
import { Shell } from "@/components/shell";

export const metadata: Metadata = {
  title: "ProcuraOS — procurement with a memory",
  description:
    "Request, source, compare, approve, order, receive and reconcile — with the audit trail to prove it.",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en">
      <body>
        <AuthProvider>
          <Shell>{children}</Shell>
        </AuthProvider>
      </body>
    </html>
  );
}
