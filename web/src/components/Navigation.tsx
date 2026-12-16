import { useEffect, useRef, useState } from "react";
import type { ReactElement } from "react";

import { Epigraph } from "./Epigraph";

export type TabId =
  | "dashboard"
  | "review"
  | "movements"
  | "budget"
  | "accounts"
  | "categories"
  | "import"
  | "statistics"
  | "charts"
  | "plan"
  | "portfolio"
  | "services"
  | "documents"
  | "receipt-items"
  | "stores"
  | "payees"
  | "offline"
  | "setup"
  | "guide";

interface Section {
  id: TabId;
  /** The full name: what a screen calls itself, and what a screen reader hears. */
  label: string;
  /** What fits in one of the bar's columns, which are five. */
  short: string;
  /** What the section holds, in the room a drawer has and the bar does not. */
  hint: string;
  /** In the bottom bar and at the head of the menus, or under Gestione. */
  inBar: boolean;
  Icon: () => ReactElement;
}

const SECTIONS: Section[] = [
  {
    id: "dashboard",
    label: "Dashboard",
    short: "Dashboard",
    hint: "Spese, entrate e patrimonio",
    inBar: true,
    Icon: ChartIcon,
  },
  {
    id: "review",
    label: "Da confermare",
    short: "Da confermare",
    hint: "Cosa aspetta una decisione",
    inBar: true,
    Icon: ClipboardIcon,
  },
  {
    id: "movements",
    label: "Movimenti",
    short: "Movimenti",
    hint: "Un mese di movimenti per volta",
    inBar: true,
    Icon: ListIcon,
  },
  {
    id: "budget",
    label: "Budget",
    short: "Budget",
    hint: "Quanto spendere in un mese, e in cosa",
    inBar: true,
    Icon: BudgetIcon,
  },
  {
    id: "accounts",
    label: "Conti",
    short: "Conti",
    hint: "Saldi, saldo di partenza e cestino",
    inBar: true,
    Icon: WalletIcon,
  },
  {
    id: "categories",
    label: "Categorie e regole",
    short: "Categorie",
    hint: "Le categorie, i tag e cosa ci finisce",
    inBar: false,
    Icon: RulesIcon,
  },
  {
    id: "import",
    label: "Importa",
    short: "Importa",
    hint: "Un estratto conto in CSV, con le colonne scelte a mano",
    inBar: false,
    Icon: ImportIcon,
  },
  {
    id: "statistics",
    label: "Statistiche",
    short: "Statistiche",
    hint: "Mediane e medie delle spese, categoria per categoria",
    inBar: false,
    Icon: StatisticsIcon,
  },
  {
    id: "charts",
    label: "Grafici",
    short: "Grafici",
    hint: "Una metrica, i filtri che vuoi, e la lente salvata come vista",
    inBar: false,
    Icon: ChartsIcon,
  },
  {
    id: "plan",
    label: "Piano",
    short: "Piano",
    hint: "Obiettivi, parametri fiscali e fondo pensione contro PAC",
    inBar: false,
    Icon: PlanIcon,
  },
  {
    id: "portfolio",
    label: "Portafoglio",
    short: "Portafoglio",
    hint: "Cosa possiedi, quanto vale a fine mese e come rende",
    inBar: false,
    Icon: PortfolioIcon,
  },
  {
    id: "services",
    label: "Servizi",
    short: "Servizi",
    hint: "Lezioni e sedute dal calendario, e quanto resta da pagare",
    inBar: false,
    Icon: ServicesIcon,
  },
  {
    id: "documents",
    label: "Documenti",
    short: "Documenti",
    hint: "Le fatture, le bollette e gli scontrini, e il pagamento che li salda",
    inBar: false,
    Icon: InvoicesIcon,
  },
  {
    id: "receipt-items",
    label: "Spesa per prodotto",
    short: "Prodotti",
    hint: "Cosa dicono gli scontrini: quanto costa un prodotto e se il prezzo sale",
    inBar: false,
    Icon: ReceiptItemsIcon,
  },
  {
    id: "stores",
    label: "Negozi",
    short: "Negozi",
    hint: "Dove conviene comprare: i negozi e i prodotti comprati in più di uno",
    inBar: false,
    Icon: StoresIcon,
  },
  {
    id: "payees",
    label: "Esercenti",
    short: "Esercenti",
    hint: "Chi ha ricevuto i soldi degli scontrini: negozi, fornitori, persone",
    inBar: false,
    Icon: PayeesIcon,
  },
  {
    id: "offline",
    label: "Offline",
    short: "Offline",
    hint: "La copia sul telefono e le modifiche da inviare",
    inBar: false,
    Icon: OfflineIcon,
  },
  {
    id: "setup",
    label: "Configurazione",
    short: "Configurazione",
    hint: "Primo setup, banche collegate e consensi da rinnovare",
    inBar: false,
    Icon: SetupIcon,
  },
  {
    id: "guide",
    label: "Guida",
    short: "Guida",
    hint: "Cosa vogliono dire i numeri e le parole dell'app",
    inBar: false,
    Icon: GuideIcon,
  },
];

const MAIN_SECTIONS = SECTIONS.filter((section) => section.inBar);
const MANAGE_SECTIONS = SECTIONS.filter((section) => !section.inBar);

interface SectionNavProps {
  active: TabId;
  reviewCount: number;
  onChange: (tab: TabId) => void;
}

/** The release this bundle was built from; a build from the checkout says `dev`. */
const BUNDLE_VERSION = import.meta.env.VITE_APP_VERSION || "dev";

/**
 * Which release is on screen. The bundle is read from disk while the server
 * keeps running its own code, so the two can differ, and then both are named.
 */
function AppVersion({ serverVersion }: { serverVersion: string | null }) {
  const differs = serverVersion !== null && serverVersion !== BUNDLE_VERSION;
  return (
    <p className="appversion">
      AmonHen {BUNDLE_VERSION}
      {differs ? ` · server ${serverVersion}` : ""}
    </p>
  );
}

interface NavProps extends SectionNavProps {
  /** A sync in flight: the button says so and refuses a second tap. */
  syncing: boolean;
  /** Asks the server for data now; the answer arrives as a toast. */
  onSync: () => void;
  /** The release `/api/health` names, null until it answers. */
  serverVersion: string | null;
}

function menuLabel(section: Section, reviewCount: number): string {
  if (section.id === "review" && reviewCount > 0) {
    return `${section.label}: ${reviewCount} da gestire`;
  }
  return section.label;
}

/** What closes the rail and the drawer: the inscription, then the release. */
function AppFoot({ serverVersion }: { serverVersion: string | null }) {
  return (
    <div className="appfoot">
      <Epigraph />
      <AppVersion serverVersion={serverVersion} />
    </div>
  );
}

function GuideIcon() {
  return (
    <svg
      className="navicon"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      <circle cx="12" cy="12" r="8.5" />
      <path d="M9.6 9.5a2.5 2.5 0 1 1 3.6 2.2c-.8.4-1.2 1-1.2 1.8" />
      <path d="M12 16.8h.01" />
    </svg>
  );
}

function ImportIcon() {
  return (
    <svg
      className="navicon"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      <path d="M12 15V4" />
      <path d="m8 8 4-4 4 4" />
      <path d="M5 14v4a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-4" />
    </svg>
  );
}

function StatisticsIcon() {
  return (
    <svg
      className="navicon"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M4 18c3 0 3.5-11 8-11s5 11 8 11" />
      <path d="M12 7v11" />
    </svg>
  );
}

function PlanIcon() {
  return (
    <svg
      className="navicon"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M5 21V4" />
      <path d="M5 4h12l-2.5 4L17 12H5" />
    </svg>
  );
}

/** Un cartellino con il buco: il nome di chi ha ricevuto i soldi. */
function PayeesIcon() {
  return (
    <svg
      className="navicon"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M20.6 13.4L12.4 21.6a2 2 0 0 1-2.8 0l-7.2-7.2V4h10.4l7.8 7.6a1.3 1.3 0 0 1 0 1.8z" />
      <circle cx="8.2" cy="8.2" r="1.4" />
    </svg>
  );
}

/** Una tenda da negozio: due negozi che si guardano in faccia. */
function StoresIcon() {
  return (
    <svg
      className="navicon"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M4 9l1.5-4h13L20 9" />
      <path d="M4 9a2.7 2.7 0 0 0 5.3 0 2.7 2.7 0 0 0 5.4 0A2.7 2.7 0 0 0 20 9" />
      <path d="M5 9v11h14V9" />
      <path d="M10 20v-6h4v6" />
    </svg>
  );
}

/** Tre colonne di altezze diverse: un prodotto che si compra, e il suo prezzo nel tempo. */
function ReceiptItemsIcon() {
  return (
    <svg
      className="navicon"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M4 20h4v-6H4zM10 20h4V9h-4zM16 20h4V4h-4z" />
    </svg>
  );
}

function InvoicesIcon() {
  return (
    <svg
      className="navicon"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M6 3h9l3 3v15l-3-2-3 2-3-2-3 2V3Z" />
      <path d="M9 8h6M9 12h6M9 16h3" />
    </svg>
  );
}

function ServicesIcon() {
  return (
    <svg
      className="navicon"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <rect x="4" y="5" width="16" height="15" rx="1.5" />
      <path d="M4 10h16M9 3v4M15 3v4" />
      <path d="m9.5 15 2 2 3.5-3.5" />
    </svg>
  );
}

function PortfolioIcon() {
  return (
    <svg
      className="navicon"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M4 9h16v10a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1Z" />
      <path d="M9 9V6a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v3" />
    </svg>
  );
}

function SetupIcon() {
  return (
    <svg
      className="navicon"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      <path d="M4 7h5M13 7h7M4 17h3M11 17h9" />
      <circle cx="11" cy="7" r="2" />
      <circle cx="9" cy="17" r="2" />
    </svg>
  );
}

function ClipboardIcon() {
  return (
    <svg
      className="navicon"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      <path d="M9 4h6a1 1 0 0 1 1 1v1H8V5a1 1 0 0 1 1-1Z" />
      <path d="M16 5h2a1 1 0 0 1 1 1v14a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1h2" />
      <path d="m9 13 2 2 4-4" />
    </svg>
  );
}

function OfflineIcon() {
  return (
    <svg
      className="navicon"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      <path d="M12 4v10m0 0-4-4m4 4 4-4M5 19h14" />
    </svg>
  );
}

function ListIcon() {
  return (
    <svg
      className="navicon"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      <path d="M4 7h16M4 12h16M4 17h10" />
    </svg>
  );
}

function ChartIcon() {
  return (
    <svg
      className="navicon"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      <path d="M4 20V4" />
      <path d="M4 20h16" />
      <path d="M8 16v-5M12.5 16V7M17 16v-3" />
    </svg>
  );
}

function ChartsIcon() {
  return (
    <svg
      className="navicon"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      <path d="M4 19h16" />
      <path d="M5 15l4-5 3.5 3L19 6" />
      <circle cx="19" cy="6" r="1.4" />
    </svg>
  );
}

function WalletIcon() {
  return (
    <svg
      className="navicon"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      <path d="M4 8a2 2 0 0 1 2-2h11a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V8Z" />
      <path d="M4 10h16" />
      <path d="M15 14h2" />
    </svg>
  );
}

function BudgetIcon() {
  return (
    <svg
      className="navicon"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      <rect x="4" y="5" width="16" height="15" rx="2" />
      <path d="M4 10h16M9 3v4M15 3v4" />
      <path d="M8 14h4M8 17h7" />
    </svg>
  );
}

function RulesIcon() {
  return (
    <svg
      className="navicon"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      <path d="M10 6h10M10 12h10M10 18h10" />
      <path d="m3 6 1.5 1.5L7 5M3 12l1.5 1.5L7 11M3 18l1.5 1.5L7 17" />
    </svg>
  );
}

function BarsIcon() {
  return (
    <svg
      className="navicon"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      aria-hidden="true"
      focusable="false"
    >
      <path d="M4 7h16M4 12h16M4 17h16" />
    </svg>
  );
}

function CloseIcon() {
  return (
    <svg
      className="navicon"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      aria-hidden="true"
      focusable="false"
    >
      <path d="m6 6 12 12M18 6 6 18" />
    </svg>
  );
}

/**
 * Il rail: la stessa lista di sezioni, in piedi, per una finestra larga.
 *
 * Dieci nomi per esteso in 248 px, che è il posto che la barra in basso non ha.
 * Non è una seconda lista: è la terza forma della stessa, e la voce è quella del
 * cassetto (`navitem`) senza il suggerimento, che il rail può permettersi di
 * omettere solo perché il nome per esteso è già lì. Sopra i 1024 prende il posto
 * della barra in basso; sotto non esiste — è `.apprail` a essere spento, e la
 * forma visibile gliela dà la sezione del desktop in fondo al foglio.
 */
function AppRail({
  active,
  reviewCount,
  onChange,
  serverVersion,
}: SectionNavProps & { serverVersion: string | null }) {
  const item = (section: Section) => (
    <button
      key={section.id}
      type="button"
      className="navitem"
      aria-current={active === section.id ? "page" : undefined}
      aria-label={menuLabel(section, reviewCount)}
      onClick={() => onChange(section.id)}
    >
      <section.Icon />
      <span className="navitem__label">{section.label}</span>
      {section.id === "review" && reviewCount > 0 ? (
        <span className="navitem__count" aria-hidden="true">
          {reviewCount}
        </span>
      ) : null}
    </button>
  );
  return (
    <nav className="apprail" aria-label="Sezioni">
      {MAIN_SECTIONS.map(item)}
      <p className="navgroup">Gestione</p>
      {MANAGE_SECTIONS.map(item)}
      <AppFoot serverVersion={serverVersion} />
    </nav>
  );
}

/**
 * The hamburger, and the drawer it opens.
 *
 * A phone switches sections from the bottom bar in one tap, and the drawer is
 * the other half of that: it names the sections in full and says what is inside
 * them, so a section you have not opened before is not a guess. A wide window
 * has neither — the rail above does both jobs, because nine full names fit in
 * 248 px and there is no reason to keep a pill floating in the middle of a
 * window. All three call the same `onChange`, and the sections are declared once
 * above.
 *
 * The top bar also carries the one control that is not a section: asking Enable
 * Banking for the data now, instead of waiting for the scheduled pass.
 */
export function Navigation({
  active,
  reviewCount,
  onChange,
  syncing,
  onSync,
  serverVersion,
}: NavProps) {
  const [open, setOpen] = useState(false);
  const menuButton = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    // Focus lands inside the drawer, so a keyboard or a screen reader walks the
    // sections instead of the screen behind them; Escape closes it.
    panel.current?.focus();
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") close(true);
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open]);

  function close(returnFocus = false) {
    setOpen(false);
    if (returnFocus) menuButton.current?.focus();
  }

  const drawerItem = (section: Section) => (
    <li key={section.id}>
      <button
        type="button"
        className="navitem"
        aria-current={active === section.id ? "page" : undefined}
        aria-label={menuLabel(section, reviewCount)}
        onClick={() => {
          onChange(section.id);
          close(true);
        }}
      >
        <section.Icon />
        <span className="navitem__text">
          <span className="navitem__label">{section.label}</span>
          <span className="navitem__hint">{section.hint}</span>
        </span>
        {section.id === "review" && reviewCount > 0 ? (
          <span className="navitem__count" aria-hidden="true">
            {reviewCount}
          </span>
        ) : null}
      </button>
    </li>
  );

  return (
    <>
      <AppRail
        active={active}
        reviewCount={reviewCount}
        onChange={onChange}
        serverVersion={serverVersion}
      />

      <header className="appbar">
        <div className="appbar__inner">
          <button
            ref={menuButton}
            type="button"
            className="appbar__menu"
            aria-label="Sezioni"
            aria-expanded={open}
            aria-controls="nav-drawer"
            onClick={() => setOpen(true)}
          >
            <BarsIcon />
          </button>
          <span className="appbar__brand">AmonHen</span>
          <button
            type="button"
            className="button appbar__sync"
            onClick={onSync}
            disabled={syncing}
            aria-busy={syncing}
          >
            {syncing ? "Sincronizzo…" : "Sincronizza"}
          </button>
        </div>
      </header>

      <div className={open ? "drawer drawer--open" : "drawer"}>
        <div className="drawer__backdrop" onClick={() => close(true)} />
        <div
          id="nav-drawer"
          ref={panel}
          className="drawer__panel"
          role="dialog"
          aria-modal="true"
          aria-label="Sezioni"
          /* Shut, the panel is off-screen and inert: nothing in it takes a tap or a
             tab stop, and focus can land in it the moment it opens. */
          inert={!open}
          tabIndex={-1}
        >
          <div className="drawer__head">
            <p className="drawer__title">Sezioni</p>
            <button
              type="button"
              className="drawer__close"
              aria-label="Chiudi il menu"
              onClick={() => close(true)}
            >
              <CloseIcon />
            </button>
          </div>
          <ul className="drawer__list">
            {MAIN_SECTIONS.map(drawerItem)}
            <li>
              <p className="navgroup">Gestione</p>
            </li>
            {MANAGE_SECTIONS.map(drawerItem)}
          </ul>
          <AppFoot serverVersion={serverVersion} />
        </div>
      </div>
    </>
  );
}

export function TabBar({ active, reviewCount, onChange }: SectionNavProps) {
  return (
    <nav className="tabbar" aria-label="Sezioni">
      {MAIN_SECTIONS.map((section) => (
        <button
          key={section.id}
          type="button"
          className="tabbar__item"
          aria-current={active === section.id ? "page" : undefined}
          aria-label={menuLabel(section, reviewCount)}
          onClick={() => onChange(section.id)}
        >
          <section.Icon />
          <span className="tabbar__label">{section.short}</span>
          {section.id === "review" && reviewCount > 0 ? (
            <span className="tabbar__badge" aria-hidden="true">
              {reviewCount}
            </span>
          ) : null}
        </button>
      ))}
    </nav>
  );
}
