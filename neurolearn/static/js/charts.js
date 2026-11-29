/* NeuroLearn AI - analytics charts (Chart.js, data from /api/analytics) */
(function () {
  "use strict";
  if (typeof Chart === "undefined") return;
  var C = { navy: "#12305a", blue: "#2f6db5", green: "#1fa971", amber: "#f59e0b", red: "#e5484d", teal: "#0f766e", grid: "#e6edf6", text: "#64748b" };
  var BAND = { foundation: C.red, developing: C.amber, proficient: C.green, mastered: C.teal };
  Chart.defaults.font.family = '"Inter", system-ui, sans-serif';
  Chart.defaults.color = C.text;
  Chart.defaults.plugins.legend.labels.usePointStyle = true;
  Chart.defaults.maintainAspectRatio = false;

  function scales(max) {
    return {
      x: { grid: { display: false }, ticks: { maxRotation: 0, autoSkip: false } },
      y: { beginAtZero: true, max: max || 100, grid: { color: C.grid }, ticks: { callback: function (v) { return v + "%"; } } }
    };
  }
  function short(label, n) { return label.length > n ? label.slice(0, n - 1) + "…" : label; }

  function hscales() {
    return { x: { beginAtZero: true, max: 100, grid: { color: C.grid }, ticks: { callback: function (v) { return v + "%"; } } },
             y: { grid: { display: false } } };
  }

  var builders = {
    masteryTopics: function (ctx, d, horizontal) {
      return new Chart(ctx, { type: "bar", data: {
        labels: d.topics.map(function (t) { return short(t.topic, 18); }),
        datasets: [{ label: "Mastery", data: d.topics.map(function (t) { return t.mastery; }),
          backgroundColor: d.topics.map(function (t) { return BAND[t.band]; }), borderRadius: 8, maxBarThickness: 46 }] },
        options: { indexAxis: horizontal ? "y" : "x", scales: horizontal ? hscales() : scales(), plugins: { legend: { display: false }, tooltip: { callbacks: {
          label: function (c) { return "Mastery: " + (horizontal ? c.parsed.x : c.parsed.y) + "% (" + d.topics[c.dataIndex].band_label + ")"; } } } } } });
    },
    attemptTrend: function (ctx, d) {
      return new Chart(ctx, { type: "line", data: {
        labels: d.attempts.map(function (a, i) { return "#" + (i + 1); }),
        datasets: [
          { label: "Quiz accuracy", data: d.attempts.map(function (a) { return a.accuracy; }), borderColor: C.blue, backgroundColor: C.blue, tension: .3, pointRadius: 5 },
          { label: "Topic mastery after quiz", data: d.attempts.map(function (a) { return a.mastery; }), borderColor: C.green, backgroundColor: C.green, tension: .3, pointRadius: 5, borderDash: [6, 4] }] },
        options: { scales: scales(), plugins: { tooltip: { callbacks: { title: function (items) {
          var a = d.attempts[items[0].dataIndex]; return a.topic + " (" + a.correct + "/" + a.total + ")"; } } } } } });
    },
    subjectMastery: function (ctx, d, horizontal) {
      return new Chart(ctx, { type: "bar", data: { labels: d.subjects.map(function (s) { return s.subject; }),
        datasets: [{ label: "Average mastery", data: d.subjects.map(function (s) { return s.avg_mastery; }),
          backgroundColor: d.subjects.map(function (s) { return s.color; }), borderRadius: 8, maxBarThickness: 56 }] },
        options: { indexAxis: horizontal ? "y" : "x", scales: horizontal ? hscales() : scales(), plugins: { legend: { display: false }, tooltip: { callbacks: { afterLabel: function (c) {
          var s = d.subjects[c.dataIndex]; return s.topics_attempted + " of " + s.topics_total + " topics attempted"; } } } } } });
    },
    difficulty: function (ctx, d) {
      return new Chart(ctx, { type: "bar", data: { labels: d.difficulty.map(function (x) { return x.level; }),
        datasets: [{ label: "Accuracy", data: d.difficulty.map(function (x) { return x.accuracy; }),
          backgroundColor: [C.green, C.amber, C.red], borderRadius: 8, maxBarThickness: 64 }] },
        options: { scales: scales(), plugins: { legend: { display: false }, tooltip: { callbacks: { afterLabel: function (c) {
          var x = d.difficulty[c.dataIndex]; return x.correct + " of " + x.answered + " answers correct"; } } } } } });
    },
    retention: function (ctx, d) {
      return new Chart(ctx, { type: "bar", data: { labels: d.topics.map(function (t) { return short(t.topic, 18); }),
        datasets: [{ label: "Estimated retention now", data: d.topics.map(function (t) { return t.retention; }),
          backgroundColor: d.topics.map(function (t) { return t.retention >= 70 ? C.green : t.retention >= 50 ? C.amber : C.red; }),
          borderRadius: 8, maxBarThickness: 46 }] },
        options: { indexAxis: "y", scales: { x: { beginAtZero: true, max: 100, grid: { color: C.grid }, ticks: { callback: function (v) { return v + "%"; } } }, y: { grid: { display: false } } },
          plugins: { legend: { display: false } } } });
    }
  };

  document.addEventListener("DOMContentLoaded", function () {
    var canvases = document.querySelectorAll("canvas[data-chart]");
    if (!canvases.length) return;
    fetch("/api/analytics", { credentials: "same-origin", headers: { Accept: "application/json" } })
      .then(function (r) { if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); })
      .then(function (data) {
        canvases.forEach(function (cv) {
          var build = builders[cv.getAttribute("data-chart")];
          if (build && data.attempts.length) build(cv.getContext("2d"), data, cv.hasAttribute("data-horizontal"));
        });
      })
      .catch(function () {
        canvases.forEach(function (cv) { cv.insertAdjacentHTML("afterend", '<p class="text-muted-2 small mb-0">Charts could not be loaded. Please refresh the page.</p>'); });
      });
  });
})();
