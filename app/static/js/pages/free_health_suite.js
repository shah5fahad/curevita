/* ============================================================================
   Curevita Research – Free Digital Health Risk Assessment Suite (/free)
   Pure client-side calculations for Modules 01–04. Zero data leaves the browser.
   ========================================================================== */
(function () {
  "use strict";

  var root = document.getElementById("health-suite");
  if (!root) return;

  function $(id) {
    return document.getElementById(id);
  }

  function num(val, fallback) {
    var n = parseFloat(val);
    return Number.isFinite(n) ? n : fallback;
  }

  function clamp(v, min, max) {
    return Math.min(max, Math.max(min, v));
  }

  function setText(id, text) {
    var el = $(id);
    if (el) el.textContent = text;
  }

  function setPill(id, text, level) {
    var el = $(id);
    if (!el) return;
    el.textContent = text;
    el.className = "cv-free-metric-pill cv-free-metric-pill--" + level;
  }

  var state = {
    m1: {},
    m2: {},
    m3: {},
  };

  /* -------------------------------------------------------------------------
     Module 01: Anthropometric & Metabolic Calculators
     ------------------------------------------------------------------------- */
  function icmrCategory(bmi) {
    if (bmi < 18.5) return { label: "Underweight", level: "info" };
    if (bmi < 23.0) return { label: "Normal", level: "ok" };
    if (bmi < 25.0) return { label: "Overweight", level: "warn" };
    return { label: "Obese", level: "high" };
  }

  function whoCategory(bmi) {
    if (bmi < 18.5) return { label: "Underweight", level: "info" };
    if (bmi < 25.0) return { label: "Normal", level: "ok" };
    if (bmi < 30.0) return { label: "Overweight", level: "warn" };
    return { label: "Obese", level: "high" };
  }

  function computeModule1() {
    var sex = $("fr-sex").value === "female" ? "female" : "male";
    var age = clamp(num($("fr-age").value, 28), 10, 110);
    var heightCm = clamp(num($("fr-height").value, 170), 90, 240);
    var weightKg = clamp(num($("fr-weight").value, 68), 20, 260);
    var activity = num($("fr-activity").value, 1.55);
    var unit = $("fr-circ-unit").value === "in" ? "in" : "cm";
    var factor = unit === "in" ? 2.54 : 1;

    var waistCm = clamp(num($("fr-waist").value, unit === "in" ? 32 : 82) * factor, 40, 200);
    var hipCm = clamp(num($("fr-hip").value, unit === "in" ? 38 : 96) * factor, 50, 220);
    var neckRaw = $("fr-neck").value.trim();
    var neckCm = neckRaw ? clamp(num(neckRaw, 0) * factor, 20, 80) : 0;

    // Update unit labels
    document.querySelectorAll("[data-fr-unit-label]").forEach(function (el) {
      el.textContent = unit === "in" ? "in" : "cm";
    });

    // BMI & Healthy target weight (Asian-Indian 18.5–22.9 & WHO 18.5–24.9)
    var hM = heightCm / 100;
    var bmi = weightKg / (hM * hM);
    var icmr = icmrCategory(bmi);
    var who = whoCategory(bmi);
    var targetMinIcmr = 18.5 * hM * hM;
    var targetMaxIcmr = 22.9 * hM * hM;
    var targetMaxWho = 24.9 * hM * hM;

    setText("fr-bmi-val", bmi.toFixed(1));
    setPill("fr-bmi-icmr", "ICMR: " + icmr.label, icmr.level);
    setPill("fr-bmi-who", "WHO: " + who.label, who.level);
    setText(
      "fr-bmi-range",
      targetMinIcmr.toFixed(1) +
        "–" +
        targetMaxIcmr.toFixed(1) +
        " kg (ICMR) · up to " +
        targetMaxWho.toFixed(1) +
        " kg (WHO)"
    );

    // Spectrum marker (maps BMI 15..38 -> 4%..96%)
    var markerPct = clamp(((bmi - 15) / (38 - 15)) * 100, 3, 97);
    var marker = $("fr-bmi-marker");
    if (marker) marker.style.left = markerPct.toFixed(1) + "%";

    // BMR & TDEE (Mifflin-St Jeor)
    var bmr =
      sex === "male"
        ? 10 * weightKg + 6.25 * heightCm - 5 * age + 5
        : 10 * weightKg + 6.25 * heightCm - 5 * age - 161;
    var tdee = bmr * activity;

    // Balanced macro split: 25% Protein, 50% Carbs, 25% Healthy Fats
    var proteinG = Math.round((tdee * 0.25) / 4);
    var carbsG = Math.round((tdee * 0.5) / 4);
    var fatG = Math.round((tdee * 0.25) / 9);

    setText("fr-bmr-val", Math.round(bmr).toLocaleString() + " kcal/day");
    setText("fr-tdee-val", Math.round(tdee).toLocaleString() + " kcal/day");
    setText("fr-macro-protein", proteinG + " g (25%)");
    setText("fr-macro-carbs", carbsG + " g (50%)");
    setText("fr-macro-fat", fatG + " g (25%)");

    // WHR & Sex-specific cardiometabolic risk
    var whr = waistCm / hipCm;
    var whrRisk = { label: "Low Cardiometabolic Risk", level: "ok" };
    if (sex === "male") {
      if (whr >= 0.95) whrRisk = { label: "High Cardiometabolic Risk", level: "high" };
      else if (whr >= 0.9) whrRisk = { label: "Moderate Cardiometabolic Risk", level: "warn" };
    } else {
      if (whr >= 0.85) whrRisk = { label: "High Cardiometabolic Risk", level: "high" };
      else if (whr >= 0.8) whrRisk = { label: "Moderate Cardiometabolic Risk", level: "warn" };
    }

    setText("fr-whr-val", whr.toFixed(2));
    setPill("fr-whr-risk", whrRisk.label, whrRisk.level);
    setText(
      "fr-whr-note",
      sex === "male"
        ? "WHO reference for men: <0.90 low, 0.90–0.94 moderate, ≥0.95 elevated risk."
        : "WHO reference for women: <0.80 low, 0.80–0.84 moderate, ≥0.85 elevated risk."
    );

    // Body Fat % (US Navy if neck circumference supplied, else Deurenberg BMI estimate)
    var bfPct;
    var bfMethod;
    if (sex === "male" && neckCm > 0 && waistCm > neckCm) {
      bfPct =
        495 / (1.0324 - 0.19077 * Math.log10(waistCm - neckCm) + 0.15456 * Math.log10(heightCm)) -
        450;
      bfMethod = "US Navy circumference formula";
    } else if (sex === "female" && neckCm > 0 && waistCm + hipCm > neckCm) {
      bfPct =
        495 /
          (1.29579 -
            0.35004 * Math.log10(waistCm + hipCm - neckCm) +
            0.221 * Math.log10(heightCm)) -
        450;
      bfMethod = "US Navy circumference formula";
    } else {
      var sexFlag = sex === "male" ? 1 : 0;
      bfPct = 1.2 * bmi + 0.23 * age - 10.8 * sexFlag - 5.4;
      bfMethod = "Deurenberg BMI-based estimate (add neck measurement for US Navy)";
    }
    bfPct = clamp(bfPct, 3, 60);

    var bfCat = { label: "Fitness / Healthy", level: "ok" };
    if (sex === "male") {
      if (bfPct < 6) bfCat = { label: "Very Low", level: "info" };
      else if (bfPct <= 24) bfCat = { label: "Healthy Range", level: "ok" };
      else if (bfPct <= 29) bfCat = { label: "Elevated", level: "warn" };
      else bfCat = { label: "High", level: "high" };
    } else {
      if (bfPct < 14) bfCat = { label: "Very Low", level: "info" };
      else if (bfPct <= 31) bfCat = { label: "Healthy Range", level: "ok" };
      else if (bfPct <= 36) bfCat = { label: "Elevated", level: "warn" };
      else bfCat = { label: "High", level: "high" };
    }

    setText("fr-bf-val", bfPct.toFixed(1) + "%");
    setPill("fr-bf-cat", bfCat.label, bfCat.level);
    setText("fr-bf-method", bfMethod);

    state.m1 = {
      sex: sex === "male" ? "Male" : "Female",
      age: Math.round(age),
      heightCm: Math.round(heightCm),
      weightKg: Number(weightKg.toFixed(1)),
      bmi: bmi.toFixed(1),
      icmrLabel: icmr.label,
      whoLabel: who.label,
      targetRange: targetMinIcmr.toFixed(1) + "–" + targetMaxIcmr.toFixed(1) + " kg (ICMR)",
      bmr: Math.round(bmr),
      tdee: Math.round(tdee),
      proteinG: proteinG,
      carbsG: carbsG,
      fatG: fatG,
      whr: whr.toFixed(2),
      whrRisk: whrRisk.label,
      bodyFat: bfPct.toFixed(1) + "%",
      bfLabel: bfCat.label,
    };

    // Update live top bar
    setText("fr-live-bmi", bmi.toFixed(1) + " (" + icmr.label + ")");
    setText("fr-live-tdee", Math.round(tdee).toLocaleString() + " kcal");
    renderReport();
  }

  /* -------------------------------------------------------------------------
     Module 02: Mental Health & Wellbeing Screening (9-Item Self-Check)
     ------------------------------------------------------------------------- */
  function pillarAdvice(name, score) {
    if (score >= 75) {
      return name + ": Thriving. Maintain consistent boundaries, rest, and social connection.";
    }
    if (score >= 50) {
      return name + ": Moderate strain. Add daily 10-minute breathing pauses and evening wind-down.";
    }
    return (
      name +
      ": Elevated burden. Prioritize structured recovery, workload triage, and consider speaking with a qualified professional."
    );
  }

  function computeModule2() {
    var groups = {
      stress: ["fr-q1", "fr-q2", "fr-q3"],
      mood: ["fr-q4", "fr-q5", "fr-q6"],
      sleep: ["fr-q7", "fr-q8", "fr-q9"],
    };

    var scores = {};
    var totalDistress = 0;

    Object.keys(groups).forEach(function (k) {
      var sum = 0;
      groups[k].forEach(function (id) {
        sum += num($(id).value, 1);
      });
      totalDistress += sum;
      // 0 distress -> 100 wellbeing; max 9 distress -> 0 wellbeing
      scores[k] = Math.round(((9 - sum) / 9) * 100);
    });

    var overall = Math.round(((27 - totalDistress) / 27) * 100);
    var band;
    if (overall >= 75) band = { label: "Optimal Wellbeing", level: "ok" };
    else if (overall >= 50) band = { label: "Moderate — Monitor & Restore", level: "warn" };
    else band = { label: "Low — Active Recovery Recommended", level: "high" };

    setText("fr-wb-score", String(overall));
    var ring = $("fr-wb-ring");
    if (ring) ring.style.setProperty("--score", String(overall));
    setPill("fr-wb-band", band.label, band.level);

    setText("fr-wb-stress-val", scores.stress + " / 100");
    setText("fr-wb-mood-val", scores.mood + " / 100");
    setText("fr-wb-sleep-val", scores.sleep + " / 100");

    $("fr-wb-stress-bar").style.width = scores.stress + "%";
    $("fr-wb-mood-bar").style.width = scores.mood + "%";
    $("fr-wb-sleep-bar").style.width = scores.sleep + "%";

    setText("fr-wb-adv-stress", pillarAdvice("Stress & Burnout", scores.stress));
    setText("fr-wb-adv-mood", pillarAdvice("Emotional & Mood Balance", scores.mood));
    setText("fr-wb-adv-sleep", pillarAdvice("Cognitive & Sleep Recovery", scores.sleep));

    state.m2 = {
      overall: overall,
      band: band.label,
      stress: scores.stress,
      mood: scores.mood,
      sleep: scores.sleep,
      guidance: [
        pillarAdvice("Stress & Burnout", scores.stress),
        pillarAdvice("Emotional & Mood Balance", scores.mood),
        pillarAdvice("Cognitive & Sleep Recovery", scores.sleep),
      ],
    };

    setText("fr-live-wb", overall + " / 100");
    renderReport();
  }

  /* -------------------------------------------------------------------------
     Module 03: Holistic & Integrative Lifestyle Audit
     ------------------------------------------------------------------------- */
  function computeModule3() {
    var posture = $("fr-posture").value;
    var agni = $("fr-agni").value;
    var prakriti = $("fr-prakriti").value;
    var energy = $("fr-energy").value;

    var checkedHabits = Array.prototype.slice
      .call(document.querySelectorAll('input[name="fr-dinacharya"]:checked'))
      .map(function (el) {
        return el.value;
      });
    var totalHabits = document.querySelectorAll('input[name="fr-dinacharya"]').length;
    var routinePct = totalHabits ? Math.round((checkedHabits.length / totalHabits) * 100) : 0;

    // Tailored recommendations across the 4 integrative pillars
    var yogaMap = {
      Vata: "Grounding Hatha Yoga, gentle Sun Salutations, and Nadi Shodhana (alternate nostril breathing) for 15 minutes daily.",
      Pitta: "Cooling Chandra Namaskar, gentle hip openers, and Sheetali / Sheetkari Pranayama to calm internal heat.",
      Kapha: "Energizing Vinyasa flow, brisk Surya Namaskar, and Kapalabhati breathing to stimulate metabolism.",
      Tridoshic: "Balanced 20-minute Surya Namaskar with Bhramari and Nadi Shodhana to sustain harmony.",
    };

    var medMap = {
      low: "Short 5–8 minute guided Yoga Nidra or box breathing mid-afternoon to reset mental clarity.",
      variable: "Consistent morning 10-minute mindfulness anchor before checking screens or emails.",
      steady: "15-minute Vipassana or loving-kindness meditation to deepen focus and emotional resilience.",
      wired: "Evening body-scan meditation and 4-7-8 breathing 30 minutes before sleep.",
    };

    var physioMap = {
      poor: "Immediate desk reset: monitor at eye level, lumbar support, 20-20-20 eye breaks, plus chin-tucks & thoracic stretches every 45 min.",
      fair: "Add hourly micro-mobility breaks (shoulder rolls, wrist glides, hip flexor stretch) and core activation twice weekly.",
      good: "Maintain ergonomic alignment and progress strength training for upper back, glutes, and spinal endurance.",
    };

    var agniMap = {
      Sama: "Balanced digestive fire (Sama Agni): continue warm, freshly cooked seasonal meals at consistent intervals.",
      Tikshna: "Sharp/intense digestion (Tikshna Agni): favor cooling, hydrating foods, avoid skipping meals, and limit excess spice/caffeine.",
      Manda: "Sluggish digestion (Manda Agni): emphasize warm ginger-infused water, lighter dinners before 7:30 PM, and a 15-min post-meal walk.",
      Vishama: "Irregular digestion (Vishama Agni): prioritize warm cooked soups, healthy ghee/oils, and strict meal timing to stabilize Vata.",
    };

    setText("fr-rec-yoga", yogaMap[prakriti] || yogaMap.Tridoshic);
    setText("fr-rec-meditation", medMap[energy] || medMap.steady);
    setText("fr-rec-physio", physioMap[posture] || physioMap.fair);
    setText("fr-rec-ayurveda", agniMap[agni] || agniMap.Sama);
    setText("fr-routine-score", checkedHabits.length + " / " + totalHabits + " habits (" + routinePct + "%)");

    state.m3 = {
      posture: posture,
      agni: agni,
      prakriti: prakriti,
      energy: energy,
      dinacharyaCount: checkedHabits.length,
      dinacharyaTotal: totalHabits,
      routinePct: routinePct,
      yoga: yogaMap[prakriti] || yogaMap.Tridoshic,
      meditation: medMap[energy] || medMap.steady,
      physio: physioMap[posture] || physioMap.fair,
      ayurveda: agniMap[agni] || agniMap.Sama,
    };

    setText("fr-live-prakriti", prakriti + " · " + agni);
    renderReport();
  }

  /* -------------------------------------------------------------------------
     Module 04: Unified Curevita Research Health Report
     ------------------------------------------------------------------------- */
  function renderReport() {
    if (!state.m1.bmi || state.m2.overall === undefined || !state.m3.prakriti) return;

    var now = new Date();
    setText(
      "fr-rpt-date",
      now.toLocaleDateString(undefined, { day: "2-digit", month: "short", year: "numeric" })
    );

    setText(
      "fr-rpt-profile",
      state.m1.sex + ", " + state.m1.age + " yrs · " + state.m1.heightCm + " cm · " + state.m1.weightKg + " kg"
    );
    setText("fr-rpt-bmi", state.m1.bmi + " kg/m²");
    setText("fr-rpt-bmi-cat", "ICMR: " + state.m1.icmrLabel + " | WHO: " + state.m1.whoLabel);
    setText("fr-rpt-target", state.m1.targetRange);
    setText(
      "fr-rpt-energy",
      "BMR " + state.m1.bmr.toLocaleString() + " kcal · TDEE " + state.m1.tdee.toLocaleString() + " kcal"
    );
    setText(
      "fr-rpt-macros",
      "Protein " + state.m1.proteinG + "g · Carbs " + state.m1.carbsG + "g · Fat " + state.m1.fatG + "g"
    );
    setText("fr-rpt-whr", state.m1.whr + " — " + state.m1.whrRisk);
    setText("fr-rpt-bf", state.m1.bodyFat + " (" + state.m1.bfLabel + ")");

    setText("fr-rpt-wb", state.m2.overall + " / 100 — " + state.m2.band);
    setText(
      "fr-rpt-wb-pillars",
      "Stress & Burnout: " +
        state.m2.stress +
        " · Mood Balance: " +
        state.m2.mood +
        " · Cognitive & Sleep: " +
        state.m2.sleep
    );

    setText(
      "fr-rpt-holistic-meta",
      "Prakriti: " +
        state.m3.prakriti +
        " | Agni: " +
        state.m3.agni +
        " | Dinacharya: " +
        state.m3.dinacharyaCount +
        "/" +
        state.m3.dinacharyaTotal +
        " (" +
        state.m3.routinePct +
        "%)"
    );
    setText("fr-rpt-yoga", state.m3.yoga);
    setText("fr-rpt-meditation", state.m3.meditation);
    setText("fr-rpt-physio", state.m3.physio);
    setText("fr-rpt-ayurveda", state.m3.ayurveda);
  }

  function buildCopyText() {
    return [
      "CUREVITA RESEARCH — UNIFIED PREVENTIVE HEALTH SUMMARY",
      "Generated: " + ($("fr-rpt-date").textContent || ""),
      "----------------------------------------------------",
      "Profile: " + state.m1.sex + ", " + state.m1.age + " yrs | " + state.m1.heightCm + " cm | " + state.m1.weightKg + " kg",
      "BMI: " + state.m1.bmi + " kg/m² (ICMR: " + state.m1.icmrLabel + " | WHO: " + state.m1.whoLabel + ")",
      "Target Weight: " + state.m1.targetRange,
      "BMR / TDEE: " + state.m1.bmr + " / " + state.m1.tdee + " kcal/day",
      "Suggested Macros: Protein " + state.m1.proteinG + "g | Carbs " + state.m1.carbsG + "g | Fat " + state.m1.fatG + "g",
      "WHR: " + state.m1.whr + " (" + state.m1.whrRisk + ")",
      "Estimated Body Fat: " + state.m1.bodyFat + " (" + state.m1.bfLabel + ")",
      "",
      "WELLBEING INDEX: " + state.m2.overall + "/100 (" + state.m2.band + ")",
      "  Stress & Burnout: " + state.m2.stress + "/100",
      "  Emotional & Mood Balance: " + state.m2.mood + "/100",
      "  Cognitive & Sleep Recovery: " + state.m2.sleep + "/100",
      "",
      "HOLISTIC & INTEGRATIVE LIFESTYLE AUDIT",
      "  Prakriti: " + state.m3.prakriti + " | Agni: " + state.m3.agni + " | Dinacharya: " + state.m3.dinacharyaCount + "/" + state.m3.dinacharyaTotal,
      "  Yoga & Pranayama: " + state.m3.yoga,
      "  Meditation: " + state.m3.meditation,
      "  Physiotherapy: " + state.m3.physio,
      "  Ayurveda: " + state.m3.ayurveda,
      "",
      "Disclaimer: The Free Health Risk Assessment Suite is designed solely for educational, preventive health, and self-awareness purposes. It does not constitute a medical diagnosis, prescription, or substitute for professional clinical consultation. For medical concerns, please consult a qualified healthcare provider.",
    ].join("\n");
  }

  /* -------------------------------------------------------------------------
     Wire listeners
     ------------------------------------------------------------------------- */
  ["fr-sex", "fr-age", "fr-height", "fr-weight", "fr-activity", "fr-circ-unit", "fr-waist", "fr-hip", "fr-neck"].forEach(
    function (id) {
      var el = $(id);
      if (el) {
        el.addEventListener("input", computeModule1);
        el.addEventListener("change", computeModule1);
      }
    }
  );

  for (var i = 1; i <= 9; i++) {
    var q = $("fr-q" + i);
    if (q) q.addEventListener("change", computeModule2);
  }

  ["fr-posture", "fr-agni", "fr-prakriti", "fr-energy"].forEach(function (id) {
    var el = $(id);
    if (el) el.addEventListener("change", computeModule3);
  });

  document.querySelectorAll('input[name="fr-dinacharya"]').forEach(function (el) {
    el.addEventListener("change", computeModule3);
  });

  var copyBtn = $("fr-btn-copy-report");
  if (copyBtn) {
    copyBtn.addEventListener("click", function () {
      var text = buildCopyText();
      var orig = copyBtn.innerHTML;
      function done() {
        copyBtn.innerHTML = '<i class="bi bi-check2 me-1" aria-hidden="true"></i>Copied!';
        setTimeout(function () {
          copyBtn.innerHTML = orig;
        }, 2000);
      }
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(done).catch(function () {
          done();
        });
      } else {
        var ta = document.createElement("textarea");
        ta.value = text;
        ta.style.position = "fixed";
        ta.style.opacity = "0";
        document.body.appendChild(ta);
        ta.select();
        try {
          document.execCommand("copy");
        } catch (_e) {}
        document.body.removeChild(ta);
        done();
      }
    });
  }

  var printBtn = $("fr-btn-print-report");
  if (printBtn) {
    printBtn.addEventListener("click", function () {
      window.print();
    });
  }

  // Smooth jump buttons for modules (from hero & live summary bar)
  document.querySelectorAll("[data-free-jump]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var tabId = btn.getAttribute("data-free-jump");
      var trigger = document.querySelector('[data-bs-target="#' + tabId + '"]');
      if (trigger && window.bootstrap && window.bootstrap.Tab) {
        window.bootstrap.Tab.getOrCreateInstance(trigger).show();
      }
      root.scrollIntoView({ behavior: "smooth", block: "start" });
    });
  });

  // Initial calculation on load
  computeModule1();
  computeModule2();
  computeModule3();
})();
