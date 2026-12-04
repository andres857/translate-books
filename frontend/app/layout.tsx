import type { Metadata } from "next";
import { Inter } from "next/font/google";
import { connection } from "next/server";
import { cookies } from "next/headers";
import { getServerSession } from "@/lib/server/session";
import { parseTheme } from "@/lib/theme";
import { AppShell } from "./components/app-shell";
import "./tokens.css";
import "./globals.css";

// Inter es la primera familia de --font-family-body; next/font la sirve desde el propio sitio
const font = Inter({ subsets: ["latin"], display: "swap" });

export const metadata: Metadata = {
  // cada segmento pone su título («Usuarios» → «Usuarios · AstroBooks»); la portada es la lista de libros
  title: { default: "Libros · AstroBooks", template: "%s · AstroBooks" },
  description: "Traduce libros PDF del inglés al español conservando su diseño",
};

export default async function RootLayout({ children }: { children: React.ReactNode }) {
  // renderizado por solicitud: Next aplica a sus scripts el nonce de la CSP que pone proxy.ts
  await connection();
  // la sesión se resuelve aquí: la primera respuesta ya trae la barra lateral y la vista (sin «Cargando…»)
  const session = await getServerSession();
  const theme = parseTheme((await cookies()).get("appearance")?.value);
  return (
    <html lang="es" data-theme={theme}>
      <body className={font.className}>
        <AppShell initial={session} initialTheme={theme}>{children}</AppShell>
      </body>
    </html>
  );
}
