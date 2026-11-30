import { useCallback, useEffect, useState } from "react";

import { api, errorMessage, isAbortError } from "../api";
import { CustomChart } from "../components/Charts";
import type { CustomChartKind } from "../components/Charts";
import { Help } from "../components/Help";
import { PeriodRange } from "../components/PeriodRange";
import type { Period } from "../components/PeriodRange";
import { formatAmount, lastMonths, toAmount } from "../format";
import type {
  Account,
  Category,
  ChartGranularity,
  ChartGrouping,
  ChartMetric,
  ChartPayload,
  ChartSpec,
  SavedChart,
  Tag,
} from "../types";

/** What a chart can measure. `net` and `liquidity` are one line and no categories. */
const METRICS: Array<{ id: ChartMetric; label: string }> = [
  { id: "spending", label: "Spese" },
  { id: "income", label: "Entrate" },
  { id: "net", label: "Netto" },
  { id: "liquidity", label: "Liquidità" },
];

/** The lenses each metric can be cut by: a category does not describe money in. */
const GROUPINGS: Record<ChartMetric, ChartGrouping[]> = {
  spending: ["total", "category", "account", "tag"],
  income: ["total", "account"],
  net: ["total"],
  liquidity: ["total"],
};

const GROUPING_LABELS: Record<ChartGrouping, string> = {
  total: "Totale",
  category: "Per categoria",
  account: "Per conto",
  tag: "Per tag",
};

const GRANULARITIES: Array<{ id: ChartGranularity; label: string }> = [
  { id: "day", label: "Giorno" },
  { id: "week", label: "Settimana" },
  { id: "month", label: "Mese" },
];

const KINDS: Array<{ id: CustomChartKind; label: string }> = [
  { id: "line", label: "Linea" },
  { id: "bar", label: "Barre" },
  { id: "area", label: "Area" },
];

/** Quanti nomi mostra un filtro prima di chiedere di allargarlo. */
const FILTER_PAGE = 12;

/** Un filtro è un elenco di nomi: si cerca e si pagina, non si legge tutto. */
function ChipFilter({
  id,
  label,
  names,
  chosen,
  onChange,
}: {
  id: string;
  label: string;
  names: string[];
  chosen: string[];
  onChange: (chosen: string[]) => void;
}) {
  const [query, setQuery] = useState("");
  const [all, setAll] = useState(false);
  const text = query.trim().toLocaleLowerCase();
  const matches = names.filter((name) => name.toLocaleLowerCase().includes(text));
  const shown = all ? matches : matches.slice(0, FILTER_PAGE);
  const hidden = matches.length - shown.length;

  const toggle = (name: string) =>
    onChange(chosen.includes(name) ? chosen.filter((item) => item !== name) : [...chosen, name]);

  return (
    <div className="chip-filter">
      <div className="chip-filter__head">
        <p className="chip-filter__label">{label}</p>
        {chosen.length > 0 ? (
          <button type="button" className="chip chip--toggle" onClick={() => onChange([])}>
            Nessuno
          </button>
        ) : null}
      </div>
      <input
        className="input"
        type="search"
        value={query}
        placeholder={`Cerca fra ${names.length} ${label.toLocaleLowerCase()}`}
        aria-label={`Cerca ${label.toLocaleLowerCase()}`}
        onChange={(event) => setQuery(event.target.value)}
      />
      <div className="filters__chips" role="group" aria-label={label}>
        {shown.map((name) => (
          <button
            key={`${id}-${name}`}
            type="button"
            className={chosen.includes(name) ? "chip chip--toggle chip--on" : "chip chip--toggle"}
            aria-pressed={chosen.includes(name)}
            onClick={() => toggle(name)}
          >
            {name}
          </button>
        ))}
        {hidden > 0 ? (
          <button type="button" className="chip chip--toggle" onClick={() => setAll(true)}>
            e altre {hidden}
          </button>
        ) : null}
      </div>
    </div>
  );
}

interface CustomChartsScreenProps {
  /** Bumped after a sync: the numbers are read again. */
  refreshToken: number;
}

/** Desiderata 5.21: a chart built by hand, and the views that keep one. */
export function CustomChartsScreen({ refreshToken }: CustomChartsScreenProps) {
  const [spec, setSpec] = useState<ChartSpec>(() => ({
    metric: "spending",
    grouping: "total",
    granularity: "month",
    ...lastMonths(12),
    accounts: [],
    categories: [],
    tags: [],
  }));
  const [kind, setKind] = useState<CustomChartKind>("bar");
  const [payload, setPayload] = useState<ChartPayload | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [categories, setCategories] = useState<Category[]>([]);
  const [tags, setTags] = useState<Tag[]>([]);
  const [views, setViews] = useState<SavedChart[]>([]);
  const [viewName, setViewName] = useState("");
  const [notice, setNotice] = useState<string | null>(null);

  const change = (patch: Partial<ChartSpec>) => setSpec((current) => ({ ...current, ...patch }));

  // Le opzioni dei filtri: i conti reali e i nomi che le spese possono avere.
  useEffect(() => {
    const controller = new AbortController();
    void api
      .accounts(controller.signal)
      .then((rows) => setAccounts(rows.filter((row) => row.type === "real")))
      .catch(() => undefined);
    void api.categories(controller.signal).then(setCategories).catch(() => undefined);
    void api.tags(controller.signal).then(setTags).catch(() => undefined);
    void api.chartViews(controller.signal).then(setViews).catch(() => undefined);
    return () => controller.abort();
  }, [refreshToken]);

  useEffect(() => {
    const controller = new AbortController();
    setError(null);
    void api
      .chart(spec, controller.signal)
      .then(setPayload)
      .catch((failure) => {
        if (!isAbortError(failure)) setError(errorMessage(failure));
      });
    return () => controller.abort();
  }, [spec, refreshToken]);

  const period: Period = { from: spec.from, to: spec.to };

  const save = useCallback(async () => {
    setBusy(true);
    setError(null);
    try {
      const result = await api.saveChartView(viewName.trim(), spec);
      setViews(await api.chartViews());
      setNotice(
        result.replaced
          ? `«${result.view.name}» sostituita con questa lente`
          : `Vista «${result.view.name}» salvata`,
      );
      setViewName("");
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      setBusy(false);
    }
  }, [spec, viewName]);

  const open = (view: SavedChart) => {
    setSpec(view.spec);
    setNotice(`Aperta «${view.name}»: le cifre sono quelle di oggi`);
  };

  const remove = async (view: SavedChart) => {
    setError(null);
    try {
      await api.deleteChartView(view.id);
      setViews(await api.chartViews());
      setNotice(`Vista «${view.name}» tolta`);
    } catch (failure) {
      setError(errorMessage(failure));
    }
  };

  const filtering = spec.metric === "spending";

  return (
    <section className="screen">
      <header className="screen__header">
        <div>
          <h1 className="screen__title">Grafici</h1>
          <p className="screen__subtitle">
            Una metrica, i filtri che vuoi, e la forma che la rende leggibile.
          </p>
        </div>
        <Help topic="charts" label="come leggere i grafici" />
      </header>

      <section className="panel">
        <h2 className="section-title">Cosa misura</h2>
        <div className="filters__chips" role="group" aria-label="Cosa misura">
          {METRICS.map((metric) => (
            <button
              key={metric.id}
              type="button"
              className={spec.metric === metric.id ? "chip chip--toggle chip--on" : "chip chip--toggle"}
              aria-pressed={spec.metric === metric.id}
              onClick={() => {
                const allowed = GROUPINGS[metric.id];
                change({
                  metric: metric.id,
                  grouping: allowed.includes(spec.grouping) ? spec.grouping : "total",
                });
              }}
            >
              {metric.label}
            </button>
          ))}
        </div>

        <h2 className="section-title">Come si divide</h2>
        <div className="filters__chips" role="group" aria-label="Come si divide">
          {GROUPINGS[spec.metric].map((grouping) => (
            <button
              key={grouping}
              type="button"
              className={spec.grouping === grouping ? "chip chip--toggle chip--on" : "chip chip--toggle"}
              aria-pressed={spec.grouping === grouping}
              onClick={() => change({ grouping })}
            >
              {GROUPING_LABELS[grouping]}
            </button>
          ))}
        </div>

        <h2 className="section-title">Ogni quanto</h2>
        <div className="filters__chips" role="group" aria-label="Ogni quanto">
          {GRANULARITIES.map((granularity) => (
            <button
              key={granularity.id}
              type="button"
              className={
                spec.granularity === granularity.id ? "chip chip--toggle chip--on" : "chip chip--toggle"
              }
              aria-pressed={spec.granularity === granularity.id}
              onClick={() => change({ granularity: granularity.id })}
            >
              {granularity.label}
            </button>
          ))}
        </div>

        <h2 className="section-title">Il periodo</h2>
        <PeriodRange
          // Riapre una vista con le sue date: il campo si rimonta sul periodo nuovo.
          key={`${spec.from}-${spec.to}`}
          id="charts"
          period={period}
          onChange={(next) => change(next)}
        />
        {payload !== null ? <p className="chart-note">Letto {payload.period.text}.</p> : null}
      </section>

      <section className="panel">
        <h2 className="section-title">
          Filtri <Help topic="charts" label="cosa restringono" />
        </h2>
        <ChipFilter
          id="accounts"
          label="Conti"
          names={accounts.map((account) => account.name)}
          chosen={spec.accounts}
          onChange={(chosen) => change({ accounts: chosen })}
        />
        {filtering ? (
          <>
            <ChipFilter
              id="categories"
              label="Categorie"
              names={categories.map((category) => category.name)}
              chosen={spec.categories}
              onChange={(chosen) => change({ categories: chosen })}
            />
            <ChipFilter
              id="tags"
              label="Tag"
              names={tags.map((tag) => tag.name)}
              chosen={spec.tags}
              onChange={(chosen) => change({ tags: chosen })}
            />
          </>
        ) : (
          <p className="chart-note">
            Categorie e tag restringono le spese: {METRICS.find((m) => m.id === spec.metric)?.label}{" "}
            non si divide per categoria, e {spec.metric === "liquidity" ? "un saldo" : "un&apos;entrata"}{" "}
            non ha un tag. I conti valgono sempre.
          </p>
        )}
      </section>

      {error !== null ? (
        <div className="state state--error" role="alert">
          <p>{error}</p>
        </div>
      ) : null}
      {notice !== null ? (
        <p className="state" role="status">
          {notice}
        </p>
      ) : null}

      {payload === null && error === null ? (
        <p className="state" aria-busy="true">
          Calcolo…
        </p>
      ) : null}

      {payload !== null && payload.buckets.length === 0 ? (
        <p className="state">Nessun movimento nel periodo scelto.</p>
      ) : null}

      {payload !== null && payload.buckets.length > 0 && payload.series.length === 0 ? (
        <p className="state">
          Nessun movimento con questi filtri: il periodo non è vuoto, è vuoto ciò che resta
          dopo averli applicati.
        </p>
      ) : null}

      {payload !== null && payload.buckets.length > 0 ? (
        <section className="panel">
          <h2 className="section-title">
            {METRICS.find((metric) => metric.id === payload.metric)?.label} ·{" "}
            {GROUPING_LABELS[payload.grouping]} · {payload.period.text}
          </h2>
          <div className="filters__chips" role="group" aria-label="Come si disegna">
            {KINDS.map((option) => (
              <button
                key={option.id}
                type="button"
                className={kind === option.id ? "chip chip--toggle chip--on" : "chip chip--toggle"}
                aria-pressed={kind === option.id}
                onClick={() => setKind(option.id)}
              >
                {option.label}
              </button>
            ))}
          </div>
          <CustomChart payload={payload} kind={kind} />
          {payload.covered.first !== null &&
          payload.covered.first > payload.period.from ? (
            <p className="chart-note">
              Il ledger comincia il {payload.covered.first.split("-").reverse().join("/")}: prima
              non c&apos;è storia da disegnare.
            </p>
          ) : null}
          {payload.collapsed > 0 ? (
            <p className="chart-note">
              Le {payload.collapsed} voci più piccole sono sommate in «Altre»: un grafico con
              trenta linee non si legge.
            </p>
          ) : null}
          {payload.metric === "spending" &&
          payload.series.some((series) => toAmount(series.total) < 0) ? (
            <p className="chart-note">
              Una serie negativa non è una spesa: i contributi abbassano le spese del conto che li
              riceve, e la loro riga porta il segno invece di sparire dal grafico.
            </p>
          ) : null}
          {payload.overlapping ? (
            <p className="chart-note">
              Un tag non è una partizione: un movimento con due tag conta in due serie, quindi le
              serie sommate fanno più del totale.
            </p>
          ) : null}
          {payload.metric === "liquidity" ? (
            <p className="chart-note">
              Ogni punto è l&apos;ultimo saldo che una banca ha dichiarato in quel periodo, portato
              avanti: un saldo non si ricostruisce, e dove non è stato osservato resta vuoto.
            </p>
          ) : null}
        </section>
      ) : null}

      {payload !== null ? (
        <section className="panel">
          <h2 className="section-title">Le serie</h2>
          <ul className="chart-legend">
            {payload.series.map((series) => (
              <li className="chart-legend__row" key={series.name === "" ? "total" : series.name}>
                <span className="chart-legend__name">
                  {series.name === ""
                    ? METRICS.find((metric) => metric.id === payload.metric)?.label
                    : series.name}
                </span>
                <span className="chart-legend__value">{formatAmount(series.total)}</span>
              </li>
            ))}
          </ul>
          <p className="chart-note">
            {payload.metric === "liquidity"
              ? "Accanto a ogni serie l'ultimo saldo osservato nella finestra, non la somma dei punti: un saldo non si somma."
              : "Il totale di ogni serie sul periodo, non la somma dei punti: è il numero che il grafico disegna."}
          </p>
        </section>
      ) : null}

      <section className="panel">
        <h2 className="section-title">Le viste salvate</h2>
        <p className="chart-note">
          Una vista è la lente, non le cifre: riaperla ricalcola i numeri sul ledger di oggi.
        </p>
        <form
          className="sheet__new"
          onSubmit={(event) => {
            event.preventDefault();
            void save();
          }}
        >
          <label className="sheet__new-label" htmlFor="chart-view-name">
            Salva questa lente con un nome
          </label>
          <div className="sheet__new-row">
            <input
              id="chart-view-name"
              className="input"
              type="text"
              value={viewName}
              placeholder="Es. Spese per categoria, ultimi due anni"
              onChange={(event) => setViewName(event.target.value)}
            />
            <button type="submit" className="button" disabled={busy || viewName.trim() === ""}>
              {busy ? "Salvo…" : "Salva"}
            </button>
          </div>
        </form>

        {views.length === 0 ? (
          <p className="state">Nessuna vista salvata.</p>
        ) : (
          <ul className="views">
            {views.map((view) => (
              <li className="views__row" key={view.id}>
                <button type="button" className="views__name" onClick={() => open(view)}>
                  <span>{view.name}</span>
                  <span className="views__lens">
                    {METRICS.find((metric) => metric.id === view.spec.metric)?.label} ·{" "}
                    {GROUPING_LABELS[view.spec.grouping]} · dai {view.spec.from.split("-").reverse().join("/")}{" "}
                    al {view.spec.to.split("-").reverse().join("/")}
                  </span>
                </button>
                <button
                  type="button"
                  className="button button--ghost"
                  aria-label={`Togli la vista ${view.name}`}
                  onClick={() => void remove(view)}
                >
                  ✕
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>
    </section>
  );
}
