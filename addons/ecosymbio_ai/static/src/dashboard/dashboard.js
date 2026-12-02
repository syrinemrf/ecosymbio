/** @odoo-module **/
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { loadBundle } from "@web/core/assets";
import { Component, onMounted, onPatched, onWillStart, onWillUnmount, useRef, useState } from "@odoo/owl";

const PERIODS = [
    { key: "30", label: "30 j" },
    { key: "90", label: "90 j" },
    { key: "365", label: "12 mois" },
    { key: "all", label: "Tout" },
];
const TABS = [
    { key: "overview", label: "Vue d'ensemble", icon: "fa-leaf" },
    { key: "actions", label: "Actions", icon: "fa-bolt" },
    { key: "resilience", label: "Résilience", icon: "fa-shield" },
    { key: "flows", label: "Flux et territoires", icon: "fa-map-o" },
    { key: "engine", label: "Moteur", icon: "fa-cogs" },
];
const GREEN = "#2e7d4f";
const GREEN_SOFT = "#a9d3b8";
const GREY = "#8a949e";
const AMBER = "#c27a1a";
const RED = "#b3402f";
const PALETTE = ["#2e7d4f", "#4f9d69", "#7fbf8e", "#b5dbbd", "#c27a1a", "#e0a95a", "#5b7fa6", "#9db4cc", "#8a949e"];

function fmt(value, digits = 0) {
    return Number(value || 0).toLocaleString("fr-FR", { maximumFractionDigits: digits });
}

/** kg -> "850 kg" ou "12,4 t" */
export function formatMass(kg) {
    const v = Number(kg || 0);
    return Math.abs(v) >= 1000 ? `${fmt(v / 1000, 1)} t` : `${fmt(v)} kg`;
}

function axisMass(v) {
    return Math.abs(v) >= 1000 ? `${fmt(v / 1000)} t` : `${fmt(v)} kg`;
}

const MAP_W = 380;
const MAP_H = 560;

function norm(text) {
    return (text || "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase().trim();
}

export class EcoSymbioDashboard extends Component {
    static template = "ecosymbio_ai.Dashboard";

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.refs = {
            trend: useRef("trend"), donut: useRef("donut"), status: useRef("status"), critical: useRef("critical"),
            materials: useRef("materials"), balance: useRef("balance"), funnel: useRef("funnel"),
            reasons: useRef("reasons"), sim: useRef("sim"),
        };
        this.charts = [];
        this.periods = PERIODS;
        this.tabs = TABS;
        this.state = useState({
            period: "365", tab: "overview", data: null, loading: true, geo: null,
            sim: null, simId: "", simLoading: false, openAction: null, showAllRisks: false,
        });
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

    setTab(key) {
        this.state.tab = key;
    }

    print() {
        window.print();
    }

    openAction(xmlid) {
        this.action.doAction(xmlid);
    }

    /** Ouvre exactement les enregistrements qui justifient une action recommandee. */
    openRecords(item) {
        this.action.doAction({
            type: "ir.actions.act_window",
            name: item.title,
            res_model: item.model,
            domain: item.domain,
            views: [[false, "list"], [false, "form"]],
            target: "current",
        });
    }

    toggleAction(index) {
        this.state.openAction = this.state.openAction === index ? null : index;
    }

    toggleRisks() {
        this.state.showAllRisks = !this.state.showAllRisks;
    }

    async simulate(ev) {
        const id = ev.target.value;
        this.state.simId = id;
        this.state.sim = null;
        if (!id) {
            return;
        }
        this.state.simLoading = true;
        this.state.sim = await this.orm.call("ecosymbio.resilience", "simulate_failure", [Number(id)]);
        this.state.simLoading = false;
    }

    // ------------------------------------------------------------ formats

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
    levelLabel(level) {
        return { high: "Priorité haute", medium: "À traiter", info: "Information" }[level] || level;
    }
    levelIcon(level) {
        return { high: "fa-exclamation-circle", medium: "fa-clock-o", info: "fa-info-circle" }[level] || "fa-circle";
    }
    statusClass(status) {
        return { secure: "eco-ok", backed: "eco-warn", fragile: "eco-bad" }[status] || "";
    }
    /** Anneau SVG d'une part (0..1) : rayon 34, circonference ~213,6. */
    ringDash(share) {
        const c = 2 * Math.PI * 34;
        const v = share === null || share === undefined ? 0 : Math.max(0, Math.min(1, share));
        return `${(v * c).toFixed(1)} ${c.toFixed(1)}`;
    }

    // ------------------------------------------------------------ donnees derivees

    get highCount() {
        return this.state.data.actions.filter((x) => x.level === "high").length;
    }
    get topActions() {
        return this.state.data.actions.slice(0, 3);
    }
    get risks() {
        const rows = this.state.data.resilience.at_risk;
        return this.state.showAllRisks ? rows : rows.slice(0, 4);
    }
    /** Trois phrases au plus : l'essentiel ; le detail est dans les onglets. */
    get headlines() {
        const d = this.state.data;
        const out = [];
        const r = d.realised;
        out.push(r.count
            ? { icon: "fa-recycle", text: `${r.count} échanges réalisés ont détourné ${formatMass(r.kg)} de matière du déchet.` }
            : { icon: "fa-recycle", text: "Aucun échange réalisé sur la période : l'impact réalisé est nul, et non estimé." });
        const res = d.resilience;
        if (res && res.supply.n) {
            out.push({ icon: "fa-shield", text: `${res.supply.fragile} flux d'approvisionnement sur ${res.supply.n} dépendent d'un seul fournisseur, sans secours.` });
        }
        if (d.pipeline && d.pipeline.count) {
            out.push({ icon: "fa-hourglass-half", text: `${d.pipeline.count} opportunités attendent une réponse : environ ${this.co2(d.pipeline.co2_typical)} en jeu.` });
        }
        return out;
    }
    get hasRealised() {
        return this.state.data && this.state.data.realised.count > 0;
    }
    get funnelSteps() {
        const f = this.state.data.funnel;
        return [
            { label: "Proposées", value: f.proposed + f.interested + f.agreed + f.refused + f.expired },
            { label: "Intérêt ou accord", value: f.interested + f.agreed },
            { label: "Accord des deux parties", value: f.agreed },
        ];
    }
    get territoryMax() {
        const rows = this.state.data.territories;
        return rows.length ? rows[0].kg : 0;
    }

    // ------------------------------------------------------------ carte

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

    // ------------------------------------------------------------ graphiques (onglet visible seulement)

    destroyCharts() {
        this.charts.forEach((c) => c.destroy());
        this.charts = [];
    }

    chart(ref, config) {
        if (ref.el) {
            this.charts.push(new Chart(ref.el, config));
        }
    }

    drawCharts() {
        this.destroyCharts();
        const d = this.state.data;
        if (!d || typeof Chart === "undefined") {
            return;
        }
        Chart.defaults.color = "#4d5c54";
        const legend = { position: "bottom", labels: { boxWidth: 10, usePointStyle: true } };
        const grid = { color: "#eef1ef" };

        if (d.monthly.some((m) => m.typical !== 0)) {
            this.chart(this.refs.trend, {
                data: {
                    labels: d.monthly.map((m) => this.monthLabel(m.month)),
                    datasets: [
                        { type: "line", label: "Fourchette (basse à haute)", data: d.monthly.map((m) => Math.round(m.high)),
                          borderColor: "transparent", backgroundColor: "rgba(46,125,79,0.13)", fill: "+1", pointRadius: 0, tension: 0.35 },
                        { type: "line", label: "_low", data: d.monthly.map((m) => Math.round(m.low)),
                          borderColor: "transparent", backgroundColor: "transparent", pointRadius: 0, tension: 0.35 },
                        { type: "bar", label: "Valeur typique", data: d.monthly.map((m) => Math.round(m.typical)),
                          backgroundColor: GREEN, borderRadius: 6, maxBarThickness: 26 },
                    ],
                },
                options: {
                    maintainAspectRatio: false,
                    plugins: {
                        legend: { ...legend, labels: { ...legend.labels, filter: (i) => i.text !== "_low" } },
                        tooltip: { filter: (i) => i.dataset.label !== "_low",
                                   callbacks: { label: (c) => `${c.dataset.label} : ${axisMass(c.raw)} CO₂e` } },
                    },
                    scales: { x: { grid: { display: false } },
                              y: { beginAtZero: true, grid, ticks: { callback: axisMass } } },
                },
            });
        }
        const positive = d.by_material.filter((m) => m.co2 > 0).sort((a, b) => b.co2 - a.co2);
        if (positive.length) {
            this.chart(this.refs.donut, {
                type: "doughnut",
                data: { labels: positive.map((m) => m.label),
                        datasets: [{ data: positive.map((m) => Math.round(m.co2)), backgroundColor: PALETTE,
                                     borderWidth: 2, borderColor: "#fff" }] },
                options: { maintainAspectRatio: false, cutout: "64%",
                           plugins: { legend: { position: "right", labels: { boxWidth: 10, usePointStyle: true } },
                                      tooltip: { callbacks: { label: (c) => `${c.label} : ${this.co2(c.raw)}` } } } },
            });
        }
        const st = d.resilience.supply.by_status || {};
        if ((st.secure || 0) + (st.backed || 0) + (st.fragile || 0) > 0) {
            this.chart(this.refs.status, {
                type: "doughnut",
                data: { labels: ["Diversifié", "Secours disponible", "Fragile"],
                        datasets: [{ data: [st.secure, st.backed, st.fragile].map((v) => Math.round(v || 0)),
                                     backgroundColor: [GREEN, AMBER, RED], borderWidth: 2, borderColor: "#fff" }] },
                options: { maintainAspectRatio: false, cutout: "62%",
                           plugins: { legend, tooltip: { callbacks: { label: (c) => `${c.label} : ${formatMass(c.raw)}` } } } },
            });
        }
        const crit = d.resilience.critical;
        if (crit.length) {
            this.chart(this.refs.critical, {
                type: "bar",
                data: { labels: crit.map((c) => c.label),
                        datasets: [{ label: "CO₂e évité en jeu", data: crit.map((c) => Math.round(c.co2)),
                                     backgroundColor: RED, borderRadius: 6, maxBarThickness: 18 }] },
                options: { indexAxis: "y", maintainAspectRatio: false,
                           plugins: { legend: { display: false },
                                      tooltip: { callbacks: { label: (c) => `${this.co2(c.raw)} · ${formatMass(crit[c.dataIndex].kg)} sur 12 mois · ${crit[c.dataIndex].role_label}` } } },
                           scales: { x: { beginAtZero: true, grid, ticks: { callback: axisMass } },
                                     y: { grid: { display: false }, ticks: { font: { size: 11 } } } } },
            });
        }
        const sim = this.state.sim;
        if (sim && sim.rows.length) {
            this.chart(this.refs.sim, {
                type: "bar",
                data: { labels: ["Approvisionnements", "Débouchés"],
                        datasets: [
                            { label: "Repris par un secours", data: [sim.supply_recovered_kg, sim.outlet_recovered_kg],
                              backgroundColor: GREEN, borderRadius: 4 },
                            { label: "Perdu", data: [sim.supply_lost_kg - sim.supply_recovered_kg, sim.outlet_lost_kg - sim.outlet_recovered_kg],
                              backgroundColor: RED, borderRadius: 4 },
                        ] },
                options: { indexAxis: "y", maintainAspectRatio: false, plugins: { legend },
                           scales: { x: { stacked: true, ticks: { callback: axisMass } }, y: { stacked: true, grid: { display: false } } } },
            });
        }
        if (d.by_material.length) {
            this.chart(this.refs.materials, {
                type: "bar",
                data: { labels: d.by_material.map((m) => m.label),
                        datasets: [{ label: "Masse détournée", data: d.by_material.map((m) => Math.round(m.kg)),
                                     backgroundColor: GREEN, borderRadius: 6, maxBarThickness: 18 }] },
                options: { indexAxis: "y", maintainAspectRatio: false,
                           plugins: { legend: { display: false }, tooltip: { callbacks: { label: (c) => formatMass(c.raw) } } },
                           scales: { x: { ticks: { callback: axisMass }, grid }, y: { grid: { display: false } } } },
            });
        }
        if (d.balance.length) {
            this.chart(this.refs.balance, {
                type: "bar",
                data: { labels: d.balance.map((b) => b.label),
                        datasets: [
                            { label: "Surplus publiés", data: d.balance.map((b) => Math.round(b.supply_kg)), backgroundColor: GREEN, borderRadius: 4 },
                            { label: "Besoins publiés", data: d.balance.map((b) => Math.round(b.need_kg)), backgroundColor: AMBER, borderRadius: 4 },
                        ] },
                options: { indexAxis: "y", maintainAspectRatio: false, plugins: { legend },
                           scales: { x: { beginAtZero: true, ticks: { callback: axisMass }, grid }, y: { grid: { display: false } } } },
            });
        }
        const steps = this.funnelSteps;
        if (steps[0].value) {
            this.chart(this.refs.funnel, {
                type: "bar",
                data: { labels: steps.map((s) => s.label),
                        datasets: [{ data: steps.map((s) => s.value), backgroundColor: [GREEN_SOFT, "#6fae82", GREEN], borderRadius: 6 }] },
                options: { indexAxis: "y", maintainAspectRatio: false, plugins: { legend: { display: false } },
                           scales: { x: { beginAtZero: true, grid }, y: { grid: { display: false } } } },
            });
        }
        if (d.engine && d.engine.reasons.length) {
            this.chart(this.refs.reasons, {
                type: "bar",
                data: { labels: d.engine.reasons.map((r) => r.label),
                        datasets: [{ data: d.engine.reasons.map((r) => r.count), backgroundColor: GREY, borderRadius: 4, maxBarThickness: 18 }] },
                options: { indexAxis: "y", maintainAspectRatio: false, plugins: { legend: { display: false } },
                           scales: { x: { beginAtZero: true, grid }, y: { grid: { display: false } } } },
            });
        }
    }
}

registry.category("actions").add("ecosymbio_dashboard", EcoSymbioDashboard);
