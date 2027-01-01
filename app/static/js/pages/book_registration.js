/* ============================================================================
   Curevita Research – Book Publication Registration (P43)
   Up to 5 authors added into a non-editable grid with delete & corresponding
   author selection (first author selected by default), plus file validation.
   ========================================================================== */

(function () {
  "use strict";

  const MAX_AUTHORS = 5;
  const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = text;
    return node;
  }

  function hiddenInput(name, value) {
    const input = document.createElement("input");
    input.type = "hidden";
    input.name = name;
    input.value = value;
    return input;
  }

  function detailRow(label, value, isCode, extraClass) {
    const row = el("div", "d-flex gap-2 mb-1");
    const dt = el("dt", "text-muted fw-semibold mb-0", label);
    dt.style.minWidth = "78px";
    const dd = el("dd", "mb-0 text-break" + (extraClass ? " " + extraClass : ""));
    if (isCode) {
      dd.appendChild(el("code", "", value));
    } else {
      dd.textContent = value;
    }
    row.appendChild(dt);
    row.appendChild(dd);
    return row;
  }

  function buildAuthorCard(author, isCorresponding) {
    const col = el("div", "col");
    col.setAttribute("data-author-card", "");

    const box = el("div", "cv-card p-3 h-100 d-flex flex-column");
    box.setAttribute("data-author-card-box", "");

    const header = el("div", "d-flex justify-content-between align-items-start gap-2 mb-2");
    const titleWrap = el("div");
    const badges = el("div", "d-flex flex-wrap align-items-center gap-2 mb-1");

    const numBadge = el("span", "badge text-bg-light border text-dark", "Author #1");
    numBadge.setAttribute("data-author-heading", "");
    const corrBadge = el("span", "badge text-bg-primary d-none", "Corresponding");
    corrBadge.setAttribute("data-corresponding-badge", "");
    badges.appendChild(numBadge);
    badges.appendChild(corrBadge);

    titleWrap.appendChild(badges);
    titleWrap.appendChild(el("h3", "h6 fw-bold mb-0 text-cv-navy", author.name));
    titleWrap.appendChild(el("div", "small text-body-secondary", author.organization));

    const delBtn = el("button", "btn btn-sm btn-outline-danger flex-shrink-0");
    delBtn.type = "button";
    delBtn.setAttribute("data-remove-author", "");
    delBtn.title = "Delete author";
    delBtn.setAttribute("aria-label", "Delete author");
    const icon = el("i", "bi bi-trash");
    icon.setAttribute("aria-hidden", "true");
    delBtn.appendChild(icon);

    header.appendChild(titleWrap);
    header.appendChild(delBtn);

    const dl = el("dl", "small mb-2 flex-grow-1");
    dl.appendChild(detailRow("Email:", author.email, false));
    dl.appendChild(detailRow("WhatsApp:", author.whatsapp, false));
    if (author.orcid) {
      dl.appendChild(detailRow("ORCID:", author.orcid, true));
    }
    dl.appendChild(detailRow("Address:", author.mailing_address, false));
    dl.appendChild(detailRow("Profile:", author.short_profile, false, "text-body-secondary"));

    const footer = el("div", "pt-2 mt-auto border-top");
    const check = el("div", "form-check mb-0");
    const radio = el("input", "form-check-input");
    radio.type = "radio";
    radio.name = "corresponding_author_index";
    radio.checked = Boolean(isCorresponding);
    radio.setAttribute("data-corresponding-radio", "");
    const label = el("label", "form-check-label small fw-semibold", "Set as Corresponding Author");
    label.setAttribute("data-corresponding-label", "");
    check.appendChild(radio);
    check.appendChild(label);
    footer.appendChild(check);

    box.appendChild(header);
    box.appendChild(dl);
    box.appendChild(footer);

    box.appendChild(hiddenInput("author_name", author.name));
    box.appendChild(hiddenInput("author_organization", author.organization));
    box.appendChild(hiddenInput("author_orcid", author.orcid));
    box.appendChild(hiddenInput("author_email", author.email));
    box.appendChild(hiddenInput("author_whatsapp", author.whatsapp));
    box.appendChild(hiddenInput("author_mailing_address", author.mailing_address));
    box.appendChild(hiddenInput("author_profile", author.short_profile));

    col.appendChild(box);
    return col;
  }

  document.addEventListener("DOMContentLoaded", function () {
    const form = document.getElementById("book-registration-form");
    const grid = document.getElementById("authors-grid");
    const emptyState = document.getElementById("authors-empty-state");
    const countBadge = document.getElementById("authors-count-badge");
    const limitNote = document.getElementById("author-limit-note");
    const errorBox = document.getElementById("author-draft-error");
    const addBtn = document.getElementById("add-author-btn");

    const draftInputs = {
      name: document.getElementById("draft-author-name"),
      organization: document.getElementById("draft-author-org"),
      orcid: document.getElementById("draft-author-orcid"),
      email: document.getElementById("draft-author-email"),
      whatsapp: document.getElementById("draft-author-whatsapp"),
      mailing_address: document.getElementById("draft-author-address"),
      short_profile: document.getElementById("draft-author-profile"),
    };

    function showAuthorError(message) {
      if (!errorBox) return;
      if (!message) {
        errorBox.textContent = "";
        errorBox.classList.add("d-none");
        return;
      }
      errorBox.textContent = message;
      errorBox.classList.remove("d-none");
    }

    function updateCorrespondingHighlights() {
      if (!grid) return;
      const cards = grid.querySelectorAll("[data-author-card]");
      cards.forEach(function (card) {
        const box = card.querySelector("[data-author-card-box]") || card;
        const radio = card.querySelector("[data-corresponding-radio]");
        const badge = card.querySelector("[data-corresponding-badge]");
        const active = Boolean(radio && radio.checked);
        box.classList.toggle("border-primary", active);
        box.classList.toggle("bg-primary", active);
        box.classList.toggle("bg-opacity-10", active);
        if (badge) {
          badge.classList.toggle("d-none", !active);
        }
      });
    }

    function refreshAuthorGrid() {
      if (!grid) return;
      const cards = grid.querySelectorAll("[data-author-card]");
      const count = cards.length;

      // Guarantee first author is corresponding when none is selected.
      if (count > 0) {
        let hasChecked = false;
        cards.forEach(function (card) {
          const r = card.querySelector("[data-corresponding-radio]");
          if (r && r.checked) hasChecked = true;
        });
        if (!hasChecked) {
          const firstRadio = cards[0].querySelector("[data-corresponding-radio]");
          if (firstRadio) firstRadio.checked = true;
        }
      }

      cards.forEach(function (card, idx) {
        const heading = card.querySelector("[data-author-heading]");
        if (heading) heading.textContent = "Author #" + (idx + 1);
        const radio = card.querySelector("[data-corresponding-radio]");
        const label = card.querySelector("[data-corresponding-label]");
        const radioId = "corresponding-author-" + (idx + 1);
        if (radio) {
          radio.id = radioId;
          radio.value = String(idx);
        }
        if (label) {
          label.setAttribute("for", radioId);
        }
      });

      if (emptyState) emptyState.classList.toggle("d-none", count > 0);
      if (countBadge) countBadge.textContent = count + " / " + MAX_AUTHORS + " added";
      const atLimit = count >= MAX_AUTHORS;
      if (addBtn) addBtn.disabled = atLimit;
      if (limitNote) limitNote.classList.toggle("d-none", !atLimit);

      updateCorrespondingHighlights();
    }

    function readAndValidateDraft() {
      const author = {
        name: (draftInputs.name.value || "").trim(),
        organization: (draftInputs.organization.value || "").trim(),
        orcid: (draftInputs.orcid.value || "").trim(),
        email: (draftInputs.email.value || "").trim(),
        whatsapp: (draftInputs.whatsapp.value || "").trim(),
        mailing_address: (draftInputs.mailing_address.value || "").trim(),
        short_profile: (draftInputs.short_profile.value || "").trim(),
      };

      if (author.name.length < 2) {
        return { error: "Please enter Author's Name (at least 2 characters).", field: draftInputs.name };
      }
      if (author.organization.length < 2) {
        return { error: "Please enter Organization Name (at least 2 characters).", field: draftInputs.organization };
      }
      if (!EMAIL_RE.test(author.email)) {
        return { error: "Please enter a valid Email ID for the author.", field: draftInputs.email };
      }
      if (author.whatsapp.length < 7) {
        return { error: "Please enter a valid WhatsApp Number (at least 7 characters).", field: draftInputs.whatsapp };
      }
      if (author.mailing_address.length < 5) {
        return { error: "Please enter Author's Mailing Address (at least 5 characters).", field: draftInputs.mailing_address };
      }
      if (author.short_profile.length < 5) {
        return { error: "Please enter a Short Profile for the author (at least 5 characters).", field: draftInputs.short_profile };
      }
      return { author: author };
    }

    function clearDraft() {
      Object.keys(draftInputs).forEach(function (key) {
        if (draftInputs[key]) draftInputs[key].value = "";
      });
    }

    if (grid && addBtn && draftInputs.name) {
      addBtn.addEventListener("click", function () {
        const currentCount = grid.querySelectorAll("[data-author-card]").length;
        if (currentCount >= MAX_AUTHORS) {
          showAuthorError("You can add a maximum of " + MAX_AUTHORS + " authors.");
          return;
        }
        const res = readAndValidateDraft();
        if (res.error) {
          showAuthorError(res.error);
          if (res.field) res.field.focus();
          return;
        }
        showAuthorError("");
        const isFirst = currentCount === 0;
        grid.appendChild(buildAuthorCard(res.author, isFirst));
        clearDraft();
        refreshAuthorGrid();
        if (currentCount + 1 < MAX_AUTHORS) {
          draftInputs.name.focus();
        }
      });

      grid.addEventListener("change", function (ev) {
        if (ev.target && ev.target.matches("[data-corresponding-radio]")) {
          updateCorrespondingHighlights();
        }
      });

      grid.addEventListener("click", function (ev) {
        const btn = ev.target.closest("[data-remove-author]");
        if (!btn) return;
        const card = btn.closest("[data-author-card]");
        if (card) {
          card.remove();
          showAuthorError("");
          refreshAuthorGrid();
        }
      });

      refreshAuthorGrid();
    }

    if (form && grid) {
      form.addEventListener("submit", function (ev) {
        const count = grid.querySelectorAll("[data-author-card]").length;
        if (count < 1) {
          ev.preventDefault();
          showAuthorError("Please add at least 1 author using the 'Add Author' button before submitting.");
          if (draftInputs.name) draftInputs.name.focus();
          window.setTimeout(function () {
            form.querySelectorAll('button[type="submit"]').forEach(function (btn) {
              btn.disabled = false;
            });
          }, 0);
          return;
        }
        if (count > MAX_AUTHORS) {
          ev.preventDefault();
          showAuthorError("You can add a maximum of " + MAX_AUTHORS + " authors.");
          window.setTimeout(function () {
            form.querySelectorAll('button[type="submit"]').forEach(function (btn) {
              btn.disabled = false;
            });
          }, 0);
        }
      });
    }

    function attachFileValidation(inputId, allowedExts, maxBytes, label, maxLabel) {
      const input = document.getElementById(inputId);
      if (!input) return;
      input.addEventListener("change", function () {
        input.setCustomValidity("");
        const file = input.files && input.files[0];
        if (!file) return;
        const ext = (file.name.split(".").pop() || "").toLowerCase();
        if (allowedExts.indexOf(ext) === -1) {
          input.setCustomValidity(
            label + " must be one of: " + allowedExts.join(", ").toUpperCase() + "."
          );
          input.reportValidity();
          return;
        }
        if (file.size > maxBytes) {
          input.setCustomValidity(label + " must not exceed " + maxLabel + ".");
          input.reportValidity();
        }
      });
    }

    attachFileValidation(
      "field-document",
      ["doc", "docx"],
      400 * 1024 * 1024,
      "Proposal / Sample Chapter",
      "400 MB"
    );
    attachFileValidation(
      "field-payment_proof",
      ["pdf", "jpg", "jpeg", "png"],
      5 * 1024 * 1024,
      "Payment Proof",
      "5 MB"
    );
  });
})();
