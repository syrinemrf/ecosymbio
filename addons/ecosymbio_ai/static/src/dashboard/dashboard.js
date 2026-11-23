/** @odoo-module **/
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { loadBundle } from "@web/core/assets";
import { Component, onMounted, onPatched, onWillStart, onWillUnmount, useRef, useState } from "@odoo/owl";

const PERIODS = [
    { key: "30", label: "30 jours" },
    { key: "90", label: "90 jours" },
    { key: "365", label: "12 mois" },
    { key: "all", label: "Depuis le début" },
];
const GREEN = "#2e7d4f";
const GREEN_SOFT = "#a9d3b8";
const GREY = "#8a949e";
const AMBER = "#c27a1a";

function fmt(value, digits = 0) {
    return Number(value || 0).toLocaleString("fr-FR", { maximumFractionDigits: digits });
}

/** kg -> "850 kg" ou "12,4 t" */
export function formatMass(kg) {
    const v = Number(kg || 0);
    return Math.abs(v) >= 1000 ? `${fmt(v / 1000, 1)} t` : `${fmt(v)} kg`;
}

const MAP_W = 380;
const MAP_H = 560;

function norm(text) {
    return (text || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().trim();
}

export class EcoSymbioDashboard extends Component {
    static template = "ecosymbio_ai.Dashboard";

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.trendRef = useRef("trend");
        this.balanceRef = useRef("balance");
        this.charts = [];
        this.periods = PERIODS;
        this.state = useState({ period: "90", data: null, loading: true, geo: null, hover: null });
        onWillStart(async () => {
            await loadBundle("web.chartjs_lib");
            await this.load();
            try {
                const response = await fetch("/ecosymbio_ai/static/src/dashboard/tunisia_adm1.json");
                this.state.geo = await response.json();
            } catch {
                this.state.geo = null; // la carte est un plus : le reste du tableau de bord fonctionne sans
            }
        });
        onMounted(() => this.drawCharts());
        onPatched(() => this.drawCharts());
        onWillUnmount(() => this.destroyCharts());
    }

    async load() {
        this.state.loading = true;
        this.state.data = await this.orm.call("ecosymbio.dashboard", "get_data", [this.state.period]);
        this.state.loading = false;
    }

    async setPeriod(key) {
        this.state.period = key;
        await this.load();
    }

    print() {
        window.print();
    }

    openAction(xmlid) {
        this.action.doAction(xmlid);
    }

    mass(kg) {
        return formatMass(kg);
    }
    num(v, d = 0) {
        return fmt(v, d);
    }
    pct(v) {
        return v === null || v === undefined ? "n/d" : `${fmt(v * 100)} %`;
    }
    co2(kg) {
        return Math.abs(kg) >= 1000 ? `${fmt(kg / 1000, 1)} t CO₂e` : `${fmt(kg)} kg CO₂e`;
    }
    monthLabel(key) {
        const [y, m] = key.split("-");
        return new Date(Number(y), Number(m) - 1, 1).toLocaleDateString("fr-FR", { month: "short", year: "2-digit" });
    }
    barWidth(value, max) {
        return max ? Math.max(2, Math.round((100 * value) / max)) : 0;
    }

    /** Projection equirectangulaire corrigee de cos(latitude) vers un cadre SVG fixe. */
    get mapProjection() {
        const lonMin = 7.4, lonMax = 11.7, latMin = 30.1, latMax = 37.6;
        const k = Math.cos(((latMin + latMax) / 2) * Math.PI / 180);
        const scale = Math.min(MAP_W / ((lonMax - lonMin) * k), MAP_H / (latMax - latMin));
        return ([lon, lat]) => [(lon - lonMin) * k * scale, (latMax - lat) * scale];
    }
    get mapGovernorates() {
        const geo = this.state.geo, data = this.state.data;
        if (!geo || !data) {
            return [];
        }
        const project = this.mapProjection;
        const kgByGov = {};
        data.territories.forEach((t) => (kgByGov[norm(t.label)] = t.kg));
        const max = Math.max(0, ...Object.values(kgByGov));
        return geo.features.map((f) => {
            const d = f.polygons
                .map((poly) => poly.map((ring) => "M" + ring.map((pt) => project(pt).map((v) => v.toFixed(1)).join(",")).join("L") + "Z").join(""))
                .join("");
            const kg = kgByGov[norm(f.name)] || 0;
            const level = max ? kg / max : 0;
            return { name: f.name, d, kg, fill: kg ? `rgba(46,125,79,${(0.18 + 0.62 * level).toFixed(2)})` : "#eef1ef" };
        });
    }
    get mapSites() {
        const data = this.state.data;
        if (!data) {
            return [];
        }
        const project = this.mapProjection;
        return data.map.sites.map((s) => {
            const [x, y] = project([s.lon, s.lat]);
            return { ...s, x, y, r: 4 + Math.min(6, s.listings) };
        });
    }
    get mapFlows() {
        const data = this.state.data;
        if (!data) {
            return [];
        }
        const byId = Object.fromEntries(this.mapSites.map((s) => [s.id, s]));
        const maxKg = Math.max(1, ...data.map.flows.map((f) => f.kg));
        return data.map.flows
            .filter((f) => byId[f.from] && byId[f.to])
            .map((f) => {
                const a = byId[f.from], b = byId[f.to];
                const mx = (a.x + b.x) / 2, my = (a.y + b.y) / 2;
                const dx = b.x - a.x, dy = b.y - a.y;
                const bend = 0.18; // courbe legere pour que deux flux opposes ne se superposent pas
                const cx = mx - dy * bend, cy = my + dx * bend;
                return {
                    d: `M${a.x.toFixed(1)},${a.y.toFixed(1)} Q${cx.toFixed(1)},${cy.toFixed(1)} ${b.x.toFixed(1)},${b.y.toFixed(1)}`,
                    width: 1.5 + (3.5 * f.kg) / maxKg, status: f.status, kg: f.kg,
                    label: `${f.status === "realised" ? "Réalisé" : "Prévu"} : ${formatMass(f.kg)}`,
                };
            });
    }
    get hasRealised() {
        return this.state.data && this.state.data.realised.count > 0;
    }
    get materialMax() {
        const rows = this.state.data.by_material;
        return rows.length ? rows[0].kg : 0;
    }
    get territoryMax() {
        const rows = this.state.data.territories;
        return rows.length ? rows[0].kg : 0;
    }
    get funnelSteps() {
        const f = this.state.data.funnel;
        const rows = [
            { label: "Proposées par le moteur", value: f.proposed + f.interested + f.agreed + f.refused + f.expired },
            { label: "Intérêt exprimé ou accord", value: f.interested + f.agreed },
            { label: "Accord des deux parties", value: f.agreed },
        ];
        const max = rows[0].value;
        return rows.map((r) => ({ ...r, width: this.barWidth(r.value, max) }));
    }
    get reasonMax() {
        const e = this.state.data.engine;
        return e && e.reasons.length ? e.reasons[0].count : 0;
    }

    /** Phrases de synthèse, calculées uniquement à partir des chiffres affichés. */
    get insights() {
        const d = this.state.data;
        const out = [];
        const r = d.realised;
        if (r.count) {
            out.push(
                `${r.count} échange(s) réalisé(s) sur la période : ${formatMass(r.kg)} de matière détournée, ` +
                `soit environ ${this.co2(r.co2_typical)} évités (fourchette ${this.co2(r.co2_low)} à ${this.co2(r.co2_high)}).`
            );
            if (r.co2_missing) {
                out.push(
                    `${r.co2_missing} de ces échanges n'ont pas de facteur d'émission pour la matière évitée : ` +
                    "leur impact n'est pas estimé et n'est donc pas inclus dans le CO₂e ci-dessus."
                );
            }
        } else {
            out.push("Aucun échange n'est encore réalisé sur cette période : l'impact réalisé est donc nul, et non estimé.");
        }
        if (d.planned.count) {
            out.push(
                `${d.planned.count} échange(s) accepté(s) par les deux parties attendent leur réalisation ` +
                `(potentiel d'environ ${this.co2(d.planned.co2_typical)}, non comptabilisé comme réalisé).`
            );
        }
        const noTaker = d.balance.filter((b) => b.gap_kg > 0 && b.need_kg === 0).slice(0, 2);
        if (noTaker.length) {
            out.push(
                "Surplus publiés sans aucun besoin déclaré : " +
                noTaker.map((b) => `${b.label} (${formatMass(b.supply_kg)})`).join(", ") +
                ". Ce sont les débouchés à chercher en priorité."
            );
        }
        const noSupplier = d.balance.filter((b) => b.gap_kg < 0 && b.supply_kg === 0).slice(0, 2);
        if (noSupplier.length) {
            out.push(
                "Besoins déclarés sans aucun surplus en face : " +
                noSupplier.map((b) => `${b.label} (${formatMass(b.need_kg)})`).join(", ") +
                ". Ce sont les fournisseurs à recruter."
            );
        }
        if (d.funnel.agreement_rate !== null) {
            out.push(
                `Parmi les opportunités tranchées (accord ou refus), ${this.pct(d.funnel.agreement_rate)} ont abouti à un accord.`
            );
        }
        return out;
    }

    destroyCharts() {
        this.charts.forEach((c) => c.destroy());
        this.charts = [];
    }

    drawCharts() {
        this.destroyCharts();
        const d = this.state.data;
        if (!d || typeof Chart === "undefined") {
            return;
        }
        if (this.trendRef.el && d.monthly.some((m) => m.typical > 0)) {
            const labels = d.monthly.map((m) => this.monthLabel(m.month));
            this.charts.push(new Chart(this.trendRef.el, {
                data: {
                    labels,
                    datasets: [
                        { type: "bar", label: "Typique", data: d.monthly.map((m) => Math.round(m.typical)),
                          backgroundColor: GREEN, borderRadius: 3, order: 2 },
                        { type: "line", label: "Hypothèse haute", data: d.monthly.map((m) => (m.typical > 0 ? Math.round(m.high) : null)),
                          showLine: false, pointStyle: "triangle", pointRadius: 6, borderColor: GREEN_SOFT,
                          backgroundColor: GREEN_SOFT, order: 1 },
                        { type: "line", label: "Hypothèse basse", data: d.monthly.map((m) => (m.typical > 0 ? Math.round(m.low) : null)),
                          showLine: false, pointStyle: "rectRot", pointRadius: 5, borderColor: GREY,
                          backgroundColor: GREY, order: 1 },
                    ],
                },
                options: {
                    maintainAspectRatio: false,
                    plugins: { legend: { position: "bottom", labels: { boxWidth: 12 } } },
                    scales: { y: { beginAtZero: true, title: { display: true, text: "kg CO₂e évités" } } },
                },
            }));
        }
        if (this.balanceRef.el && d.balance.length) {
            this.charts.push(new Chart(this.balanceRef.el, {
                type: "bar",
                data: {
                    labels: d.balance.map((b) => b.label),
                    datasets: [
                        { label: "Surplus publiés (kg)", data: d.balance.map((b) => Math.round(b.supply_kg)),
                          backgroundColor: GREEN, borderRadius: 3 },
                        { label: "Besoins publiés (kg)", data: d.balance.map((b) => Math.round(b.need_kg)),
                          backgroundColor: AMBER, borderRadius: 3 },
                    ],
                },
                options: {
                    indexAxis: "y",
                    maintainAspectRatio: false,
                    plugins: { legend: { position: "bottom", labels: { boxWidth: 12 } } },
                    scales: { x: { beginAtZero: true } },
                },
            }));
        }
    }
}

registry.category("actions").add("ecosymbio_dashboard", EcoSymbioDashboard);
