(function () {
    "use strict";

    var button = document.getElementById("refresh-status");
    var countdown = document.getElementById("countdown");
    var seconds = 900;
    var palette = {
        operational: "#42e6a4",
        degraded: "#f5bd62",
        down: "#ff647c",
        unknown: "#8995a8",
        grid: "rgba(145,161,187,.16)",
        text: "#91a1bb",
        cyan: "#48d9ed",
        violet: "#a78bfa"
    };

    function readChartData() {
        var node = document.getElementById("status-chart-data");
        if (!node) return null;
        try {
            return JSON.parse(node.textContent);
        } catch (error) {
            return null;
        }
    }

    function setupCanvas(canvas) {
        if (!canvas) return null;
        var rect = canvas.getBoundingClientRect();
        if (!rect.width || !rect.height) return null;
        var ratio = window.devicePixelRatio || 1;
        canvas.width = Math.round(rect.width * ratio);
        canvas.height = Math.round(rect.height * ratio);
        var ctx = canvas.getContext("2d");
        ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
        return {ctx: ctx, width: rect.width, height: rect.height};
    }

    function drawBars(items) {
        var canvas = document.getElementById("latency-bars");
        var empty = document.getElementById("bars-empty");
        var surface = setupCanvas(canvas);
        if (!surface) return;

        var ctx = surface.ctx;
        var width = surface.width;
        var height = surface.height;
        var valid = (items || []).filter(function (item) {
            return item.latency !== null && item.latency !== undefined;
        });

        ctx.clearRect(0, 0, width, height);
        if (!valid.length) {
            empty.hidden = false;
            return;
        }
        empty.hidden = true;

        var left = 38, right = 12, top = 12, bottom = 39;
        var plotW = width - left - right;
        var plotH = height - top - bottom;
        var maxValue = Math.max(50, Math.ceil(Math.max.apply(null, valid.map(function (x) {
            return Number(x.latency) || 0;
        })) / 50) * 50);

        ctx.font = "10px Vazirmatn, Tahoma, sans-serif";
        ctx.textAlign = "right";
        ctx.textBaseline = "middle";
        ctx.strokeStyle = palette.grid;
        ctx.fillStyle = palette.text;

        for (var tick = 0; tick <= 4; tick++) {
            var y = top + plotH * tick / 4;
            var value = Math.round(maxValue * (4 - tick) / 4);
            ctx.beginPath();
            ctx.moveTo(left, y);
            ctx.lineTo(width - right, y);
            ctx.stroke();
            ctx.fillText(String(value), left - 8, y);
        }

        var slot = plotW / valid.length;
        var barW = Math.min(42, slot * 0.52);

        valid.forEach(function (item, index) {
            var value = Math.max(0, Number(item.latency) || 0);
            var barH = Math.max(2, value / maxValue * plotH);
            var x = left + slot * index + (slot - barW) / 2;
            var y = top + plotH - barH;
            var color = palette[item.status] || palette.unknown;
            var gradient = ctx.createLinearGradient(0, y, 0, top + plotH);
            gradient.addColorStop(0, color);
            gradient.addColorStop(1, color + "35");

            ctx.fillStyle = gradient;
            ctx.beginPath();
            if (ctx.roundRect) ctx.roundRect(x, y, barW, barH, 6);
            else ctx.rect(x, y, barW, barH);
            ctx.fill();

            ctx.fillStyle = "#edf4ff";
            ctx.textAlign = "center";
            ctx.fillText(String(value), x + barW / 2, Math.max(8, y - 9));

            ctx.fillStyle = palette.text;
            ctx.font = "9px Vazirmatn, Tahoma, sans-serif";
            ctx.fillText(item.label, x + barW / 2, height - 17);
            ctx.font = "10px Vazirmatn, Tahoma, sans-serif";
        });
    }

    function drawTrend(items) {
        var canvas = document.getElementById("database-trend");
        var empty = document.getElementById("trend-empty");
        var surface = setupCanvas(canvas);
        if (!surface) return;

        var ctx = surface.ctx;
        var width = surface.width;
        var height = surface.height;
        var valid = (items || []).filter(function (item) {
            return item.latency !== null && item.latency !== undefined;
        });

        ctx.clearRect(0, 0, width, height);
        if (!valid.length) {
            empty.hidden = false;
            return;
        }
        empty.hidden = true;

        var left = 34, right = 10, top = 15, bottom = 30;
        var plotW = width - left - right;
        var plotH = height - top - bottom;
        var maxValue = Math.max(50, Math.ceil(Math.max.apply(null, valid.map(function (x) {
            return Number(x.latency) || 0;
        })) / 50) * 50);

        ctx.strokeStyle = palette.grid;
        ctx.fillStyle = palette.text;
        ctx.font = "9px Vazirmatn, Tahoma, sans-serif";
        ctx.textAlign = "right";
        ctx.textBaseline = "middle";

        for (var tick = 0; tick <= 4; tick++) {
            var y = top + plotH * tick / 4;
            ctx.beginPath();
            ctx.moveTo(left, y);
            ctx.lineTo(width - right, y);
            ctx.stroke();
            ctx.fillText(String(Math.round(maxValue * (4 - tick) / 4)), left - 6, y);
        }

        var points = valid.map(function (item, index) {
            return {
                x: left + (valid.length === 1 ? plotW / 2 : plotW * index / (valid.length - 1)),
                y: top + plotH - (Number(item.latency) || 0) / maxValue * plotH,
                item: item
            };
        });

        if (points.length > 1) {
            ctx.beginPath();
            ctx.moveTo(points[0].x, points[0].y);
            points.forEach(function (point) {
                ctx.lineTo(point.x, point.y);
            });
            ctx.lineTo(points[points.length - 1].x, top + plotH);
            ctx.lineTo(points[0].x, top + plotH);
            ctx.closePath();
            var fill = ctx.createLinearGradient(0, top, 0, top + plotH);
            fill.addColorStop(0, "rgba(72,217,237,.22)");
            fill.addColorStop(1, "rgba(72,217,237,0)");
            ctx.fillStyle = fill;
            ctx.fill();

            ctx.beginPath();
            ctx.moveTo(points[0].x, points[0].y);
            points.forEach(function (point) {
                ctx.lineTo(point.x, point.y);
            });
            ctx.strokeStyle = palette.cyan;
            ctx.lineWidth = 2;
            ctx.shadowColor = palette.cyan;
            ctx.shadowBlur = 8;
            ctx.stroke();
            ctx.shadowBlur = 0;
        }

        points.forEach(function (point) {
            ctx.beginPath();
            ctx.arc(point.x, point.y, 3, 0, Math.PI * 2);
            ctx.fillStyle = palette.cyan;
            ctx.fill();
        });

        ctx.fillStyle = palette.text;
        ctx.textAlign = "left";
        ctx.fillText(valid[0].label, left, height - 10);
        ctx.textAlign = "right";
        ctx.fillText(valid[valid.length - 1].label, width - right, height - 10);
    }

    function renderCharts() {
        var data = readChartData();
        if (!data) return;
        drawBars(data.bars || []);
        drawTrend(data.history || []);
    }

    renderCharts();
    window.addEventListener("resize", renderCharts);

    if (button) {
        button.addEventListener("click", function () {
            var runUrl = button.getAttribute("data-run-url");
            var csrfNode = document.querySelector('meta[name="csrf-token"]');
            var csrfToken = csrfNode ? csrfNode.getAttribute("content") : "";

            if (!runUrl || !csrfToken) {
                if (countdown) {
                    countdown.textContent = "اطلاعات لازم برای ارسال درخواست موجود نیست؛ صفحه را تازه‌سازی کنید.";
                }
                return;
            }

            var originalText = button.textContent;
            button.disabled = true;
            button.textContent = "در حال بررسی...";

            if (countdown) {
                countdown.textContent = "درخواست اجرای چرخه پایش به سرور ارسال شد...";
            }

            window.fetch(runUrl, {
                method: "POST",
                credentials: "same-origin",
                headers: {
                    "X-CSRFToken": csrfToken,
                    "X-Requested-With": "XMLHttpRequest"
                }
            })
            .then(function (response) {
                return response.json().catch(function () {
                    return {};
                }).then(function (data) {
                    if (!response.ok || !data.ok) {
                        throw new Error(data.message || "اجرای بررسی با خطا مواجه شد.");
                    }
                    return data;
                });
            })
            .then(function (data) {
                if (countdown) {
                    countdown.textContent = data.message || "چرخه پایش اجرا شد؛ نتایج در حال بارگذاری هستند...";
                    if (data.complete === false) {
                        countdown.textContent += " لطفاً ناقص‌بودن نتایج را در جدول بررسی کنید.";
                    }
                }
                window.setTimeout(function () {
                    window.location.reload();
                }, 2000);
            })
            .catch(function (error) {
                if (countdown) {
                    countdown.textContent = error.message || "ارتباط با سرور برقرار نشد.";
                }
                button.disabled = false;
                button.textContent = originalText;
            });
        });
    }
}());
