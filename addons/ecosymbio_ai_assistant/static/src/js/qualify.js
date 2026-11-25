/* Assistant de qualification : propose des matieres, l'utilisateur choisit. Rien n'est enregistre ici. */
(function () {
    "use strict";
    function ready(fn) {
        if (document.readyState !== "loading") { fn(); } else { document.addEventListener("DOMContentLoaded", fn); }
    }
    ready(function () {
        var box = document.getElementById("qualify_box");
        if (!box) { return; }
        var input = document.getElementById("qualify_text");
        var btn = document.getElementById("qualify_btn");
        var out = document.getElementById("qualify_result");
        var select = document.getElementById("material_id");
        var form = box.closest("form");
        var csrf = form ? form.querySelector("input[name=csrf_token]") : null;

        function show(text, cls) {
            out.textContent = "";
            var p = document.createElement("div");
            p.className = cls || "";
            p.textContent = text;
            out.appendChild(p);
        }

        function render(suggestions) {
            out.textContent = "";
            if (!suggestions.length) {
                show("Aucune suggestion fiable : choisissez la matière dans la liste.", "text-muted");
                return;
            }
            suggestions.forEach(function (s) {
                var row = document.createElement("div");
                row.className = "d-flex align-items-start gap-2 mb-1";
                var pick = document.createElement("button");
                pick.type = "button";
                pick.className = "btn btn-sm btn-success";
                pick.textContent = "Choisir";
                pick.addEventListener("click", function () {
                    select.value = String(s.id);
                    select.dispatchEvent(new Event("change"));
                });
                var info = document.createElement("div");
                var title = document.createElement("strong");
                title.textContent = s.name + (s.hazardous ? " (dangereuse)" : "");
                var meta = document.createElement("div");
                meta.className = "text-muted";
                var llm = s.llm ? (s.llm.agrees ? " · confirmée par la vérification automatique" : "") : "";
                meta.textContent = s.category + " · confiance " + s.confidence + " (" + s.score + ") · " +
                    s.reasons.join(" ; ") + llm;
                info.appendChild(title);
                info.appendChild(meta);
                row.appendChild(pick);
                row.appendChild(info);
                out.appendChild(row);
            });
        }

        btn.addEventListener("click", function () {
            var text = input.value.trim();
            if (!text) { show("Saisissez une description.", "text-muted"); return; }
            show("Recherche…", "text-muted");
            var body = new FormData();
            body.append("description", text);
            if (csrf) { body.append("csrf_token", csrf.value); }
            fetch(box.dataset.url, { method: "POST", body: body, credentials: "same-origin" })
                .then(function (r) { if (!r.ok) { throw new Error(r.status); } return r.json(); })
                .then(function (data) { render(data.suggestions || []); })
                .catch(function () { show("Suggestion indisponible : choisissez la matière dans la liste.", "text-danger"); });
        });
    });
}());
