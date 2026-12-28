const chartData = JSON.parse(document.getElementById('chartData').textContent);

Chart.defaults.font.family = "'Manrope', sans-serif";
Chart.defaults.color = '#666';
Chart.defaults.plugins.legend.labels.usePointStyle = true;
Chart.defaults.plugins.legend.labels.boxWidth = 8;
Chart.defaults.plugins.tooltip.backgroundColor = '#333';
Chart.defaults.plugins.tooltip.padding = 10;
Chart.defaults.plugins.tooltip.cornerRadius = 8;

const formatNumber = value => value.toLocaleString('uk-UA', {maximumFractionDigits: 2});

function showEmpty(canvasId) {
    const box = document.getElementById(canvasId).parentElement;
    box.innerHTML = '<div class="chart-empty"><i class="ri-bar-chart-2-line"></i>Немає даних за цей період</div>';
}

function drawResourceChart(canvasId, bySector, unit) {
    const sectors = Object.keys(chartData.colors).filter(name => name in bySector);
    if (sectors.length === 0) {
        showEmpty(canvasId);
        return;
    }

    new Chart(document.getElementById(canvasId), {
        type: 'bar',
        data: {
            labels: chartData.resources.labels,
            datasets: sectors.map(name => ({
                label: name,
                data: bySector[name],
                backgroundColor: chartData.colors[name],
                borderColor: '#fff',
                borderWidth: 1,
                borderRadius: 3,
                maxBarThickness: 28,
            })),
        },
        options: {
            maintainAspectRatio: false,
            interaction: {mode: 'index', intersect: false},
            scales: {
                x: {stacked: true, grid: {display: false}, ticks: {maxRotation: 0, autoSkipPadding: 12}},
                y: {stacked: true, grid: {color: '#eee'}, border: {display: false},
                    ticks: {callback: value => formatNumber(value) + ' ' + unit}},
            },
            plugins: {
                tooltip: {
                    filter: item => item.raw > 0,
                    callbacks: {
                        label: item => ` ${item.dataset.label}: ${formatNumber(item.raw)} ${unit}`,
                        footer: items => 'Разом: ' + formatNumber(items.reduce((sum, item) => sum + item.raw, 0)) + ' ' + unit,
                    },
                },
            },
        },
    });
}

function drawMetricChart() {
    const metric = chartData.metric;
    if (metric.labels.length === 0) {
        showEmpty('metricChart');
        return;
    }

    const line = (label, data, options) => ({label, data, pointRadius: 0, pointHoverRadius: 0, ...options});
    const hasNorm = metric.norm_low.some(value => value !== null);
    new Chart(document.getElementById('metricChart'), {
        type: 'line',
        data: {
            labels: metric.labels,
            datasets: [
                line(hasNorm ? 'Норма' : '', metric.norm_high, {
                    borderColor: 'rgba(0, 138, 23, 0.6)', borderWidth: 1, borderDash: [5, 4],
                    backgroundColor: 'rgba(0, 138, 23, 0.07)', fill: '+1', spanGaps: false,
                }),
                line('', metric.norm_low, {
                    borderColor: 'rgba(0, 138, 23, 0.6)', borderWidth: 1, borderDash: [5, 4], spanGaps: false,
                }),
                line('Розкид між сенсорами', metric.high, {
                    borderWidth: 0, backgroundColor: 'rgba(97, 102, 87, 0.16)', fill: '+1',
                }),
                line('', metric.low, {borderWidth: 0}),
                line('Середнє', metric.average, {
                    borderColor: '#616657', backgroundColor: '#616657', borderWidth: 2, tension: 0.3,
                    pointHoverRadius: 5,
                }),
            ],
        },
        options: {
            maintainAspectRatio: false,
            interaction: {mode: 'index', intersect: false},
            scales: {
                x: {grid: {display: false}, ticks: {maxTicksLimit: 12, maxRotation: 0}},
                y: {grid: {color: '#eee'}, border: {display: false},
                    ticks: {callback: value => formatNumber(value) + ' ' + metric.unit}},
            },
            plugins: {
                legend: {labels: {filter: item => item.text !== ''}},
                tooltip: {
                    callbacks: {
                        label: item => {
                            const value = item.raw;
                            if (value === null) return null;
                            const names = ['Норма до', 'Норма від', 'Максимум', 'Мінімум', 'Середнє'];
                            return ` ${names[item.datasetIndex]}: ${formatNumber(value)} ${metric.unit}`;
                        },
                    },
                    itemSort: (a, b) => b.datasetIndex - a.datasetIndex,
                },
            },
        },
    });
}

const resourceBoxes = {
    waterChart: document.getElementById('waterChart').parentElement,
    fertilizerChart: document.getElementById('fertilizerChart').parentElement,
};

document.querySelectorAll('.chart-switch button').forEach(button => {
    button.addEventListener('click', () => {
        document.querySelectorAll('.chart-switch button').forEach(other => other.classList.remove('active'));
        button.classList.add('active');
        document.getElementById('resourceTitle').textContent = button.dataset.title;
        for (const [id, box] of Object.entries(resourceBoxes)) {
            box.hidden = id !== button.dataset.chart;
        }
    });
});

drawResourceChart('waterChart', chartData.resources.water, 'м³');
drawResourceChart('fertilizerChart', chartData.resources.fertilizer, 'л');
drawMetricChart();
