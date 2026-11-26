/** @odoo-module **/
/**
 * Helpigo – Week Navigator  (Odoo 17 / OWL)
 *
 * Renders a sticky week-navigation bar on:
 *   • helpigo.visit                      → vista de visitas
 *   • helpigo.competitor.price.weekly    → reporte de precios de competencia
 *
 * Uses action.doAction() to reload with the selected week's domain —
 * this avoids the "accumulating filters" bug caused by SearchModel internals.
 */

import { Component, useState, xml } from "@odoo/owl";
import { patch }                    from "@web/core/utils/patch";
import { ControlPanel }             from "@web/search/control_panel/control_panel";
import { useService }               from "@web/core/utils/hooks";

// ─── date helpers ────────────────────────────────────────────────────────────

function getMonday(d) {
    const r = new Date(d);
    const day = r.getDay();
    r.setDate(r.getDate() + (day === 0 ? -6 : 1 - day));
    r.setHours(0, 0, 0, 0);
    return r;
}

function addDays(d, n) {
    const r = new Date(d);
    r.setDate(r.getDate() + n);
    return r;
}

function toISO(d) { return d.toISOString().slice(0, 10); }

const MONTHS = ["Ene","Feb","Mar","Abr","May","Jun",
                "Jul","Ago","Sep","Oct","Nov","Dic"];
function fmtDate(d) { return `${d.getDate()} ${MONTHS[d.getMonth()]}`; }

// ─── Per-model configuration ─────────────────────────────────────────────────

const MODEL_CONFIG = {
    "helpigo.visit": {
        storageKey   : "hg_visit_week_monday",
        actionName   : "Ejecucion de Visitas",
        views        : [[false, "kanban"], [false, "tree"], [false, "map"], [false, "form"]],
        context      : { search_default_group_day: 1 },
        domainField  : "start_time",
    },
    "helpigo.competitor.price.weekly": {
        storageKey   : "hg_competitor_week_monday",
        actionName   : "Precios de Competencia",
        views        : [[false, "kanban"], [false, "tree"]],
        context      : {},
        domainField  : "start_time",   // en el SQL view ya es DATE_TRUNC('week',…)
    },
};

// ─── Component ──────────────────────────────────────────────────────────────

class HgWeekNav extends Component {
    // OWL 3 / Odoo 18: ControlPanel passes searchModel (and potentially other
    // keys) to all its registered child components. Declaring them as optional
    // keeps strict prop-validation happy without changing any behaviour —
    // the component still reads the model via this.env.searchModel internally.
    static props = {
        searchModel : { optional: true },
        display     : { optional: true },
        class       : { optional: true },
        "*"         : { optional: true }, // forward-compat: accept future keys
    };

    static template = xml`
<div class="hg_week_nav_bar d-flex align-items-center gap-2 px-3 py-1">
    <i class="fa fa-calendar-o text-primary"/>
    <span class="text-muted fw-bold me-1"
          style="font-size:11px;letter-spacing:.5px;text-transform:uppercase;">
        Semana
    </span>

    <button class="btn btn-sm btn-outline-secondary" t-on-click="prev"
            title="Semana anterior" t-att-disabled="loading">
        <i class="fa fa-chevron-left"/>
    </button>

    <span class="px-3 py-1 rounded-3 fw-semibold text-center"
          style="min-width:190px;background:#eef2ff;color:#4154f1;font-size:13px;">
        <t t-esc="weekLabel"/>
    </span>

    <button class="btn btn-sm btn-outline-secondary" t-on-click="next"
            title="Semana siguiente" t-att-disabled="loading">
        <i class="fa fa-chevron-right"/>
    </button>

    <t t-if="!isCurrentWeek">
        <button class="btn btn-sm btn-primary ms-1" t-on-click="goToday"
                t-att-disabled="loading">
            <i class="fa fa-home me-1"/>Hoy
        </button>
    </t>
</div>`;

    setup() {
        this.actionService = useService("action");

        // Determine which model we are showing
        this._cfg = MODEL_CONFIG[this.env.searchModel?.resModel] || MODEL_CONFIG["helpigo.visit"];

        // Restore the last selected week from localStorage.
        // doAction() causes a full component remount, so without this the
        // navigator would always reset to the current week on each click.
        const saved = localStorage.getItem(this._cfg.storageKey);
        let monday;
        if (saved) {
            // Parse as LOCAL date (not UTC) to avoid timezone offset issues
            const [y, m, d] = saved.split("-").map(Number);
            monday = new Date(y, m - 1, d);
        } else {
            monday = getMonday(new Date());
        }

        this.state = useState({ monday, loading: false });
    }

    get weekLabel() {
        return `${fmtDate(this.state.monday)} – ${fmtDate(addDays(this.state.monday, 6))}`;
    }

    get isCurrentWeek() {
        return toISO(this.state.monday) === toISO(getMonday(new Date()));
    }

    get loading() { return this.state.loading; }

    /**
     * Reload the action with the selected week's domain.
     * Using doAction() is the CORRECT approach — avoids SearchModel
     * internal API issues (filter accumulation, groupId mismatches, etc.)
     */
    _navigate() {
        const from  = toISO(this.state.monday);
        const to    = toISO(addDays(this.state.monday, 7));
        const cfg   = this._cfg;
        const field = cfg.domainField;

        // Persist selected week so setup() restores it after remount
        localStorage.setItem(cfg.storageKey, from);

        this.state.loading = true;

        this.actionService.doAction(
            {
                type      : "ir.actions.act_window",
                name      : cfg.actionName,
                res_model : this.env.searchModel.resModel,
                views     : cfg.views,
                domain    : [[field, ">=", from],
                             [field, "<",  to]],
                context   : cfg.context,
                target    : "current",
            },
            {
                // Replace current history entry so the Back button
                // doesn't loop through every week navigation step
                stackPosition: "replaceCurrentAction",
                onClose: () => { this.state.loading = false; },
            }
        ).then(() => { this.state.loading = false; })
         .catch(()  => { this.state.loading = false; });
    }

    prev()    { this.state.monday = addDays(this.state.monday, -7); this._navigate(); }
    next()    { this.state.monday = addDays(this.state.monday,  7); this._navigate(); }
    goToday() {
        // Clear storage so the current week is shown fresh
        localStorage.removeItem(this._cfg.storageKey);
        this.state.monday = getMonday(new Date());
        this._navigate();
    }
}

// ─── Patch ControlPanel ──────────────────────────────────────────────────────

ControlPanel.components = { ...ControlPanel.components, HgWeekNav };

patch(ControlPanel.prototype, {
    get showHgWeekNav() {
        const model = this.env.searchModel?.resModel;
        return model === "helpigo.visit" ||
               model === "helpigo.competitor.price.weekly";
    },
});

// ─── Image Zoom / Lightbox for Competitor Price Cards ────────────────────────

function openHgLightbox(src, title) {
    document.querySelector(".hg_lightbox_overlay")?.remove();

    const overlay = document.createElement("div");
    overlay.className = "hg_lightbox_overlay";
    overlay.innerHTML = `
        <div class="hg_lightbox_backdrop"></div>
        <div class="hg_lightbox_container">
            <button class="hg_lightbox_close" title="Cerrar (Esc)">&times;</button>
            <div class="hg_lightbox_card">
                <div class="hg_lightbox_img_wrap">
                    <img src="${src}" alt="${title}" class="hg_lightbox_img" />
                </div>
                <div class="hg_lightbox_caption">
                    <i class="fa fa-cube me-2 text-primary"></i>
                    <span>${title}</span>
                </div>
            </div>
        </div>
    `;

    document.body.appendChild(overlay);

    requestAnimationFrame(() => {
        overlay.classList.add("hg_lightbox_active");
    });

    function close() {
        overlay.classList.remove("hg_lightbox_active");
        setTimeout(() => overlay.remove(), 250);
        document.removeEventListener("keydown", onKeyDown);
    }

    function onKeyDown(e) {
        if (e.key === "Escape") {
            close();
        }
    }

    overlay.querySelector(".hg_lightbox_backdrop").addEventListener("click", close);
    overlay.querySelector(".hg_lightbox_close").addEventListener("click", close);
    overlay.querySelector(".hg_lightbox_card").addEventListener("click", (e) => e.stopPropagation());
    document.addEventListener("keydown", onKeyDown);
}

document.addEventListener("click", (e) => {
    const trigger = e.target.closest(".hg_price_avatar_wrap, .hg_price_avatar, .hg_competitor_detail_list td[name='photo'] img");
    if (!trigger) return;

    e.preventDefault();
    e.stopPropagation();

    const img = trigger.tagName === "IMG" ? trigger : trigger.querySelector("img");
    if (!img || !img.src) return;

    const row = trigger.closest("tr");
    const card = trigger.closest(".hg_price_card");
    const productName = card?.querySelector(".hg_price_product_name")?.textContent?.trim() ||
                        row?.querySelector("td[name='competitor_id']")?.textContent?.trim() ||
                        img.alt || "Evidencia";

    // Request full resolution image (image_1024)
    let fullSrc = trigger.dataset.fullSrc || img.getAttribute("data-full-src") || img.src;
    if (fullSrc.includes("field=image_128") || fullSrc.includes("field=image_256")) {
        fullSrc = fullSrc.replace(/field=image_(128|256)/, "field=image_1024");
    }

    openHgLightbox(fullSrc, productName);
});

// ─── Modal Fullscreen & Width Enhancer for Competitor Details ─────────────────

function setupDetailModalObserver() {
    function initDialog(dialog) {
        if (!dialog || !(dialog instanceof HTMLElement)) return;

        // Check if this modal contains competitor detail list, form, or pricelist wizard
        const isTarget = dialog.querySelector(
            ".hg_competitor_detail_list, .hg_competitor_detail_form, [name='product_list_price_sin_iva']"
        );
        if (!isTarget) return;

        dialog.classList.add("hg_detail_dialog_ready");

        const header = dialog.querySelector(".modal-header");
        if (!header || header.querySelector(".hg_modal_btn_toggle_fs")) return;

        // Create fullscreen toggle button
        const fsBtn = document.createElement("button");
        fsBtn.type = "button";
        fsBtn.className = "hg_modal_btn_toggle_fs";
        fsBtn.title = "Pantalla completa";
        fsBtn.setAttribute("aria-label", "Pantalla completa");
        fsBtn.innerHTML = '<i class="fa fa-expand"></i>';

        fsBtn.addEventListener("click", (e) => {
            e.preventDefault();
            e.stopPropagation();
            const isFull = dialog.classList.toggle("hg_fullscreen_modal");
            dialog.classList.toggle("modal-fullscreen", isFull);

            if (isFull) {
                fsBtn.innerHTML = '<i class="fa fa-compress"></i>';
                fsBtn.title = "Restaurar tamaño";
                fsBtn.setAttribute("aria-label", "Restaurar tamaño");
            } else {
                fsBtn.innerHTML = '<i class="fa fa-expand"></i>';
                fsBtn.title = "Pantalla completa";
                fsBtn.setAttribute("aria-label", "Pantalla completa");
            }
        });

        // Double clicking on modal header also toggles fullscreen
        header.addEventListener("dblclick", (e) => {
            if (e.target.closest("button") || e.target.closest("a") || e.target.closest("input")) return;
            fsBtn.click();
        });

        const closeBtn = header.querySelector(".btn-close");
        if (closeBtn) {
            header.insertBefore(fsBtn, closeBtn);
        } else {
            header.appendChild(fsBtn);
        }
    }

    // Process existing dialogs
    document.querySelectorAll(".modal-dialog").forEach(initDialog);

    // Observer for newly opened or updated dialogs
    const observer = new MutationObserver((mutations) => {
        for (const mutation of mutations) {
            for (const node of mutation.addedNodes) {
                if (node.nodeType !== Node.ELEMENT_NODE) continue;

                if (node.classList?.contains("modal-dialog")) {
                    initDialog(node);
                } else if (node.matches?.(".o_dialog, .modal, body")) {
                    node.querySelectorAll?.(".modal-dialog").forEach(initDialog);
                } else if (node.querySelector?.(".modal-dialog")) {
                    node.querySelectorAll(".modal-dialog").forEach(initDialog);
                } else if (
                    node.matches?.(".hg_competitor_detail_list, .hg_competitor_detail_form") ||
                    node.querySelector?.(".hg_competitor_detail_list, .hg_competitor_detail_form, [name='product_list_price_sin_iva']")
                ) {
                    const parentDialog = node.closest(".modal-dialog");
                    if (parentDialog) initDialog(parentDialog);
                }
            }
        }
    });

    observer.observe(document.body, { childList: true, subtree: true });
}

if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", setupDetailModalObserver);
} else {
    setupDetailModalObserver();
}


