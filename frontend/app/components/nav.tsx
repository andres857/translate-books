"use client";

/* Barra lateral (handoff nav-2): secciones plegables con título pequeño y enlaces de 32 px con icono + texto. */
import { Fragment, useEffect, useState, type ComponentType, type SVGProps } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { getMethodSettings, methodLabel, SETTINGS_EVENT } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { themeCookie, type Theme } from "@/lib/theme";
import {
  IconBook, IconChevron, IconCloud, IconFlask, IconHistory, IconKey, IconLayers, IconLogout, IconSettings, IconText,
  IconUsers,
} from "./art";

type Item = {
  href: string; label: string; short: string; Icon: ComponentType<SVGProps<SVGSVGElement>>; match: (p: string) => boolean;
  children?: Item[]; // subitems, sangrados debajo del item
};

// dos secciones: Libros (la vista principal) arriba y Administración debajo (solo admin; el servidor también
// lo exige); Prompts e Historial cuelgan de Playground
const SECTIONS: { id: string; title: string; adminOnly?: boolean; items: Item[] }[] = [
  {
    id: "books",
    title: "Libros",
    items: [
      { href: "/", label: "Libros", short: "Libros", Icon: IconLayers,
        match: (p) => p === "/" || p === "/admin" || p.startsWith("/jobs") || p.startsWith("/admin/jobs") },
    ],
  },
  {
    id: "admin",
    title: "Administración",
    adminOnly: true,
    items: [
      { href: "/admin/playground", label: "Playground", short: "Probar", Icon: IconFlask,
        match: (p) => p.startsWith("/admin/playground") && !p.startsWith("/admin/playground/history"),
        children: [
          { href: "/admin/prompts", label: "Prompts", short: "Prompts", Icon: IconText,
            match: (p) => p.startsWith("/admin/prompts") },
          { href: "/admin/playground/history", label: "Historial", short: "Historial", Icon: IconHistory,
            match: (p) => p.startsWith("/admin/playground/history") },
        ] },
      { href: "/admin/settings", label: "Configuración", short: "Ajustes", Icon: IconSettings,
        match: (p) => p.startsWith("/admin/settings") || p.startsWith("/settings") },
      { href: "/admin/users", label: "Usuarios", short: "Usuarios", Icon: IconUsers,
        match: (p) => p.startsWith("/admin/users") },
    ],
  },
];

function NavLink({ item, on }: { item: Item; on: boolean }) {
  const { href, label, short, Icon } = item;
  return (
    <Link href={href} className="sidenav-link" data-selected={on} aria-current={on ? "page" : undefined}>
      <span className="sidenav-icon"><Icon width={16} height={16} /></span>
      <span className="sidenav-text">{label}</span>
      <span className="sidenav-short" aria-hidden="true">{short}</span>
    </Link>
  );
}

export function SideNav({ initialTheme }: { initialTheme: Theme }) {
  const pathname = usePathname() ?? "/";
  const { state, isAdmin, signOut } = useAuth();
  const [open, setOpen] = useState<Record<string, boolean>>({ books: true, admin: true });
  const [method, setMethod] = useState<{ label: string; provider: string } | null>(null);
  const [theme, setTheme] = useState<Theme>(initialTheme);

  function toggleTheme() {
    const next: Theme = theme === "dark" ? "light" : "dark";
    document.cookie = themeCookie(next);
    document.documentElement.dataset.theme = next;
    setTheme(next);
  }

  useEffect(() => {
    const load = () =>
      getMethodSettings()
        .then((s) => setMethod({ label: methodLabel(s), provider: s.provider }))
        .catch(() => setMethod(null));
    load();
    window.addEventListener(SETTINGS_EVENT, load);
    return () => window.removeEventListener(SETTINGS_EVENT, load);
  }, []);

  return (
    <nav className="sidenav" aria-label="Secciones">
      <Link href="/" className="brand sidenav-brand" aria-label="AstroBooks, inicio">
        <IconBook width={22} height={22} />
        <span>AstroBooks</span>
      </Link>
      <div className="sidenav-body">
        {SECTIONS.filter((sec) => isAdmin || !sec.adminOnly).map((sec) => {
          const expanded = open[sec.id] !== false;
          return (
            <section key={sec.id} className="sidenav-section" aria-labelledby={`nav-${sec.id}`}>
              <div className="sidenav-heading">
                <button
                  id={`nav-${sec.id}`}
                  type="button"
                  aria-expanded={expanded}
                  aria-controls={`nav-${sec.id}-list`}
                  onClick={() => setOpen((o) => ({ ...o, [sec.id]: !expanded }))}
                >
                  <IconChevron width={12} height={12} className={expanded ? "" : "closed"} />
                  {sec.title}
                </button>
              </div>
              <div id={`nav-${sec.id}-list`} className="sidenav-list" hidden={!expanded}>
                {sec.items.map((item) => (
                  <Fragment key={item.href}>
                    <NavLink item={item} on={item.match(pathname)} />
                    {item.children && (
                      <div className="sidenav-sub" role="group" aria-label={`Dentro de ${item.label}`}>
                        {item.children.map((c) => <NavLink key={c.href} item={c} on={c.match(pathname)} />)}
                      </div>
                    )}
                  </Fragment>
                ))}
              </div>
            </section>
          );
        })}
      </div>
      {isAdmin ? (
        <Link href="/admin/settings" className="sidenav-foot" title="Método de traducción activo">
          <span className="sidenav-icon"><IconCloud width={16} height={16} /></span>
          <span className="sidenav-text">
            <span className="sidenav-caption">Método activo</span>
            {method?.label ?? "Sin conexión con el servidor"}
          </span>
        </Link>
      ) : (
        <div className="sidenav-foot" title="Método de traducción activo">
          <span className="sidenav-icon"><IconCloud width={16} height={16} /></span>
          <span className="sidenav-text">
            <span className="sidenav-caption">Método activo</span>
            {method?.label ?? "Sin conexión con el servidor"}
          </span>
        </div>
      )}
      {state && (
        <div className="sidenav-account" aria-label="Tu cuenta">
          <span className="sidenav-text">
            <span className="sidenav-caption">{isAdmin ? "Administrador" : "Usuario"}</span>
            <span className="sidenav-account-name" title={state.user.email}>{state.user.name}</span>
          </span>
          <button type="button" className="btn ghost theme-toggle" onClick={toggleTheme}
            title={theme === "dark" ? "Activar modo claro" : "Activar modo oscuro"}
            aria-label={theme === "dark" ? "Activar modo claro" : "Activar modo oscuro"}>
            <span aria-hidden="true">{theme === "dark" ? "☀" : "☾"}</span>
          </button>
          <Link href="/change-password" className="btn ghost" title="Cambiar contraseña" aria-label="Cambiar contraseña">
            <IconKey />
          </Link>
          <button type="button" className="btn ghost" title="Cerrar sesión" aria-label="Cerrar sesión"
            onClick={() => void signOut()}>
            <IconLogout />
          </button>
        </div>
      )}
    </nav>
  );
}
