/* Charts and local-time display for the htmx-swapped fragments.
 * The server sends plain data; this file only draws it. */
(function () {
  "use strict";

  var DAY_MS = 24 * 60 * 60 * 1000;

  function formatTime(ms, spanMs) {
    var d = new Date(ms);
    if (spanMs <= DAY_MS / 4) {
      return d.toLocaleTimeString();
    }
    return d.toLocaleString([], { month: "short", day: "numeric",
                                  hour: "2-digit", minute: "2-digit" });
  }

  function drawCharts() {
    document.querySelectorAll("canvas[data-series]").forEach(function (canvas) {
      if (Chart.getChart(canvas)) {
        return; /* already drawn */
      }

      var spanMs = Number(canvas.dataset.spanMs);
      var points = JSON.parse(canvas.dataset.series);
      var colour = canvas.dataset.colour;

      new Chart(canvas, {
        type: "line",
        data: { datasets: [{ data: points, borderColor: colour,
                             borderWidth: 1.5, pointRadius: 0,
                             spanGaps: false }] },
        options: {
          animation: false,
          responsive: true,
          maintainAspectRatio: false,
          parsing: false,
          plugins: {
            legend: { display: false },
            tooltip: { callbacks: { title: function (items) {
              return formatTime(items[0].parsed.x, spanMs);
            } } }
          },
          scales: {
            x: { type: "linear",
                 ticks: { maxTicksLimit: 6,
                          callback: function (v) { return formatTime(v, spanMs); } } }
          }
        }
      });
    });
  }

  function showLocalTimes() {
    document.querySelectorAll("time[data-ms]").forEach(function (el) {
      el.textContent = new Date(Number(el.dataset.ms)).toLocaleString();
    });
  }

  /* Fires on first load and after every htmx swap. */
  document.addEventListener("htmx:load", function () {
    drawCharts();
    showLocalTimes();
  });

  /* A swapped-out canvas still owns a Chart instance. Free it. */
  document.addEventListener("htmx:beforeCleanupElement", function (e) {
    if (e.target.tagName === "CANVAS") {
      var chart = Chart.getChart(e.target);
      if (chart) {
        chart.destroy();
      }
    }
  });
})();
