document.addEventListener("DOMContentLoaded", function () {
    const canvas = document.getElementById('farmMap');
    if (!canvas) return;
    const MODE = canvas.dataset.mode;
    const DEVICE_NAME = canvas.dataset.deviceName;
    const svg = canvas.querySelector('.farm-overlay');

    function escapeHtml(str) {
        const div = document.createElement('div');
        div.textContent = str == null ? '' : String(str);
        return div.innerHTML;
    }

    function pctFromEvent(e) {
        const rect = canvas.getBoundingClientRect();
        const cx = (e.touches ? e.touches[0].clientX : e.clientX) - rect.left;
        const cy = (e.touches ? e.touches[0].clientY : e.clientY) - rect.top;
        return {
            x: Math.max(0, Math.min(100, (cx / rect.width) * 100)),
            y: Math.max(0, Math.min(100, (cy / rect.height) * 100)),
        };
    }

    if (MODE === 'view') {
        const sectors = svg ? svg.querySelectorAll('polygon.farm-sector') : [];
        const sensorPins = document.querySelectorAll('.sensor-pin');
        const tooltip = document.getElementById('sensor-tooltip');
        const modalOverlay = document.getElementById('sector-modal-overlay');
        const closeBtn = document.getElementById('close-modal-btn');
        const mName = document.getElementById('modal-sector-name');
        const mStatus = document.getElementById('modal-sector-status');
        const mCrop = document.getElementById('modal-sector-crop');
        const mSensorsCount = document.getElementById('modal-sensors-count');
        const mSensorsList = document.getElementById('modal-sensors-list');
        const mEditBtn = document.getElementById('modal-edit-btn');
        const mDeleteBtn = document.getElementById('modal-delete-btn');

        if (!tooltip) return;

        const ttType = document.getElementById('tt-sensor-type');
        const ttSerial = document.getElementById('tt-sensor-serial');
        const ttValue = document.getElementById('tt-sensor-value');
        const ttStatus = document.getElementById('tt-sensor-status');

        let currentOpenSectorId = null;

        function renderSensorsList(sensorsInfo) {
            mSensorsList.replaceChildren();
            if (sensorsInfo.length === 0) {
                const p = document.createElement('p');
                p.className = 'no-sensors';
                p.textContent = 'У цьому секторі ще немає встановлених сенсорів.';
                mSensorsList.appendChild(p);
                return;
            }
            sensorsInfo.forEach(sensor => {
                const item = document.createElement('div');
                item.className = sensor.is_critical ? 'sensor-item critical' : 'sensor-item';

                const info = document.createElement('div');
                info.className = 'sensor-info';
                const icon = document.createElement('i');
                icon.className = sensor.is_critical ? 'ri-error-warning-line text-danger' : 'ri-checkbox-circle-line text-success';
                const textWrap = document.createElement('div');
                const typeEl = document.createElement('strong');
                typeEl.textContent = sensor.type;
                const serialEl = document.createElement('span');
                serialEl.textContent = sensor.serial;
                if (sensor.calibration_overdue) {
                    const calibration = document.createElement('span');
                    calibration.className = 'info-warning';
                    calibration.textContent = ' · час калібрувати';
                    serialEl.appendChild(calibration);
                }
                textWrap.append(typeEl, serialEl);
                info.append(icon, textWrap);

                const valueBox = document.createElement('div');
                valueBox.className = 'sensor-value-box ' + (sensor.is_critical ? 'value-critical' : 'value-normal');
                valueBox.textContent = sensor.latest_value !== '—' ? `${sensor.latest_value} ${sensor.unit}` : 'Немає даних';

                item.append(info, valueBox);
                mSensorsList.appendChild(item);
            });
        }

        sensorPins.forEach(pin => {
            pin.addEventListener('mouseenter', function () {
                ttType.textContent = this.getAttribute('data-type');
                ttSerial.textContent = this.getAttribute('data-serial');
                ttValue.textContent = this.getAttribute('data-value');

                const statusText = this.getAttribute('data-status');
                ttStatus.textContent = statusText;

                if (this.classList.contains('critical') || statusText === 'Критичний') {
                    ttStatus.className = 'status-badge critical-badge';
                    ttStatus.style.background = '#fdf3f1';
                    ttStatus.style.color = '#b84731';
                } else if (this.classList.contains('inactive')) {
                    ttStatus.className = 'status-badge';
                    ttStatus.style.background = '#e0e0e0';
                    ttStatus.style.color = '#555';
                } else {
                    ttStatus.className = 'status-badge';
                    ttStatus.style.background = '#e8f5e9';
                    ttStatus.style.color = '#2e7d32';
                }

                tooltip.classList.add('show');
            });

            pin.addEventListener('mousemove', function (e) {
                const xOffset = 15, yOffset = 15;
                let x = e.clientX + xOffset;
                let y = e.clientY + yOffset;
                const rect = tooltip.getBoundingClientRect();
                if (x + rect.width > window.innerWidth) x = e.clientX - rect.width - xOffset;
                if (y + rect.height > window.innerHeight) y = e.clientY - rect.height - yOffset;
                tooltip.style.left = x + 'px';
                tooltip.style.top = y + 'px';
            });

            pin.addEventListener('mouseleave', () => tooltip.classList.remove('show'));
            pin.addEventListener('click', e => e.stopPropagation());
        });

        function openModal(polygonElem) {
            const sectorId = polygonElem.getAttribute('data-id');
            currentOpenSectorId = sectorId;
            const isCritical = polygonElem.classList.contains('critical');

            mName.textContent = polygonElem.getAttribute('data-name');
            mCrop.textContent = polygonElem.getAttribute('data-crop');
            mSensorsCount.textContent = polygonElem.getAttribute('data-sensors-count');

            mStatus.textContent = polygonElem.getAttribute('data-status');
            if (isCritical) {
                mStatus.className = 'status-badge critical-badge';
            } else {
                mStatus.className = 'status-badge';
                mStatus.style.background = '';
                mStatus.style.color = '';
            }

            try {
                renderSensorsList(JSON.parse(polygonElem.getAttribute('data-sensors-info') || '[]'));
            } catch (e) {
                console.error("Помилка парсингу сенсорів", e);
            }

            if (mEditBtn && mDeleteBtn) {
                mEditBtn.href = `/sectors/update/${sectorId}`;
                mDeleteBtn.onclick = function (e) {
                    e.preventDefault();
                    closeModal();
                    const sectorName = polygonElem.getAttribute('data-name');
                    if (typeof openDeleteModal === 'function') {
                        openDeleteModal(`/sectors/delete/${sectorId}`, sectorName);
                    }
                };
            }

            tooltip.classList.remove('show');
            modalOverlay.classList.add('active');
        }

        function closeModal() {
            modalOverlay.classList.remove('active');
            currentOpenSectorId = null;
        }

        sectors.forEach(p => p.addEventListener('click', function () { openModal(this); }));
        closeBtn.addEventListener('click', closeModal);
        modalOverlay.addEventListener('click', e => { if (e.target === modalOverlay) closeModal(); });

        async function fetchRealTimeData() {
            try {
                const response = await fetch('/api/sectors/realtime/');
                if (!response.ok) return;
                const data = await response.json();

                data.sectors.forEach(serverSector => {
                    const polygonEl = svg.querySelector(`polygon.farm-sector[data-id="${serverSector.id}"]`);
                    if (!polygonEl) return;

                    polygonEl.classList.toggle('critical', serverSector.is_critical);
                    polygonEl.setAttribute('data-status', serverSector.status_text);
                    polygonEl.setAttribute('data-sensors-info', JSON.stringify(serverSector.sensors_info));

                    serverSector.sensors_info.forEach(sensor => {
                        const pin = document.querySelector(`.sensor-pin[data-serial="${CSS.escape(sensor.serial)}"]`);
                        if (!pin) return;
                        if (sensor.is_critical) {
                            pin.classList.add('critical');
                            pin.classList.remove('inactive');
                            pin.setAttribute('data-status', 'Критичний');
                        } else if (!sensor.is_active || !sensor.is_online) {
                            pin.classList.add('inactive');
                            pin.classList.remove('critical');
                            pin.setAttribute('data-status', sensor.is_active ? sensor.status_display : 'Вимкнений');
                        } else {
                            pin.classList.remove('critical', 'inactive');
                            pin.setAttribute('data-status', 'В нормі');
                        }
                        const valDisplay = sensor.latest_value !== '—' ? `${sensor.latest_value} ${sensor.unit}` : '—';
                        pin.setAttribute('data-value', valDisplay);
                    });

                    if (currentOpenSectorId === String(serverSector.id) && modalOverlay.classList.contains('active')) {
                        mStatus.textContent = serverSector.status_text;
                        mStatus.className = serverSector.is_critical ? 'status-badge critical-badge' : 'status-badge';
                        if (!serverSector.is_critical) { mStatus.style.background = ''; mStatus.style.color = ''; }

                        renderSensorsList(serverSector.sensors_info);
                    }
                });
            } catch (error) {
                console.error("Помилка AJAX:", error);
            }
        }

        setInterval(fetchRealTimeData, 30000);
        return;
    }

    if (MODE === 'draw_sector') {
        const SVG_NS = 'http://www.w3.org/2000/svg';
        const ghostLine = svg.querySelector('polyline.ghost-line');
        const ghostPoly = svg.querySelector('polygon.ghost-polygon');
        const ghostVerticesGroup = svg.querySelector('.ghost-vertices');
        const hiddenInput = document.getElementById('id_polygon_coords');
        const counterEl = document.getElementById('vertices-counter');
        const resetBtn = document.getElementById('reset-drawing-btn');

        const CLOSE_THRESHOLD = 3.5;
        let vertices = [];
        let finished = false;
        let cursor = null;

        try {
            if (hiddenInput && hiddenInput.value) {
                const initial = JSON.parse(hiddenInput.value);
                if (Array.isArray(initial) && initial.length >= 3) {
                    vertices = initial.map(p => [Number(p[0]), Number(p[1])]);
                    finished = true;
                }
            }
        } catch (e) { vertices = []; finished = false; }

        function updateCounter() {
            if (counterEl) counterEl.textContent = vertices.length;
        }

        function clearVertexHandles() {
            while (ghostVerticesGroup.firstChild) ghostVerticesGroup.removeChild(ghostVerticesGroup.firstChild);
        }

        function pointsAttr(points) {
            return points.map(p => `${p[0]},${p[1]}`).join(' ');
        }

        function redraw() {
            clearVertexHandles();
            updateCounter();

            if (vertices.length === 0) {
                ghostLine.setAttribute('points', '');
                ghostPoly.setAttribute('points', '');
                return;
            }

            if (finished) {
                ghostPoly.setAttribute('points', pointsAttr(vertices));
                ghostLine.setAttribute('points', '');
            } else {
                ghostPoly.setAttribute('points', '');
                let linePoints = vertices.slice();
                if (cursor) linePoints = linePoints.concat([cursor]);
                ghostLine.setAttribute('points', pointsAttr(linePoints));
            }

            vertices.forEach((v, i) => {
                const c = document.createElementNS(SVG_NS, 'circle');
                c.setAttribute('cx', v[0]);
                c.setAttribute('cy', v[1]);
                c.setAttribute('r', '0.9');
                c.setAttribute('vector-effect', 'non-scaling-stroke');
                c.setAttribute('class', 'ghost-vertex' + (i === 0 ? ' first' : ''));
                ghostVerticesGroup.appendChild(c);
            });
        }

        function commitToInput() {
            if (hiddenInput) {
                hiddenInput.value = finished && vertices.length >= 3 ? JSON.stringify(vertices) : '';
            }
        }

        function finishPolygon() {
            if (vertices.length < 3) return;
            finished = true;
            cursor = null;
            commitToInput();
            redraw();
        }

        function resetDrawing() {
            vertices = [];
            finished = false;
            cursor = null;
            commitToInput();
            redraw();
        }

        function distance(a, b) {
            return Math.hypot(a[0] - b[0], a[1] - b[1]);
        }

        canvas.addEventListener('click', function (e) {
            if (e.target.closest('polygon.farm-sector')) return;
            const {x, y} = pctFromEvent(e);

            if (finished) return;

            if (vertices.length >= 3 && distance(vertices[0], [x, y]) < CLOSE_THRESHOLD) {
                finishPolygon();
                return;
            }

            vertices.push([x, y]);
            redraw();
        });

        canvas.addEventListener('dblclick', function (e) {
            e.preventDefault();
            if (!finished && vertices.length >= 3) finishPolygon();
        });

        canvas.addEventListener('mousemove', function (e) {
            if (finished || vertices.length === 0) return;
            const {x, y} = pctFromEvent(e);
            cursor = [x, y];
            redraw();
        });

        document.addEventListener('keydown', function (e) {
            if (finished) return;
            if (e.key === 'Escape') { resetDrawing(); }
            else if (e.key === 'Backspace' && vertices.length > 0 && !e.target.closest('input,textarea')) {
                e.preventDefault();
                vertices.pop();
                redraw();
            }
        });

        if (resetBtn) {
            resetBtn.addEventListener('click', resetDrawing);
        }

        redraw();
        return;
    }

    if (MODE === 'place_sensor') {
        const offsetXInput = document.getElementById('id_offset_x');
        const offsetYInput = document.getElementById('id_offset_y');
        const sectorSelect = document.querySelector('select[name="sector"]');
        const ghostPin = document.getElementById('ghost-pin');
        const hint = document.getElementById('placement-hint');
        const polygons = svg ? svg.querySelectorAll('polygon.farm-sector') : [];

        const polyData = Array.from(polygons).map(p => {
            const pts = (p.getAttribute('points') || '').trim().split(/\s+/)
                .map(s => s.split(',').map(Number))
                .filter(pair => pair.length === 2 && !isNaN(pair[0]) && !isNaN(pair[1]));
            return {id: p.getAttribute('data-id'), el: p, points: pts};
        });

        function pointInPolygon(x, y, poly) {
            let inside = false;
            for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
                const xi = poly[i][0], yi = poly[i][1];
                const xj = poly[j][0], yj = poly[j][1];
                const intersect = ((yi > y) !== (yj > y)) &&
                    (x < (xj - xi) * (y - yi) / (yj - yi + 1e-12) + xi);
                if (intersect) inside = !inside;
            }
            return inside;
        }

        function findSectorAt(x, y) {
            for (const pd of polyData) {
                if (pointInPolygon(x, y, pd.points)) return pd;
            }
            return null;
        }

        function highlightSector(sectorId) {
            polygons.forEach(p => {
                if (!sectorId) {
                    p.classList.remove('dimmed', 'highlighted');
                } else if (p.getAttribute('data-id') === String(sectorId)) {
                    p.classList.add('highlighted');
                    p.classList.remove('dimmed');
                } else {
                    p.classList.add('dimmed');
                    p.classList.remove('highlighted');
                }
            });
        }

        function setHint(html, type) {
            if (!hint) return;
            hint.classList.remove('hint-error', 'hint-success');
            if (type) hint.classList.add('hint-' + type);
            hint.innerHTML = html;
        }

        function showPin(x, y) {
            if (!ghostPin) return;
            ghostPin.style.left = x + '%';
            ghostPin.style.top = y + '%';
            ghostPin.style.display = 'flex';
        }

        function hidePin() {
            if (ghostPin) ghostPin.style.display = 'none';
        }

        if (offsetXInput && offsetYInput && offsetXInput.value && offsetYInput.value) {
            const ix = parseFloat(offsetXInput.value);
            const iy = parseFloat(offsetYInput.value);
            showPin(ix, iy);
            if (sectorSelect && sectorSelect.value) highlightSector(sectorSelect.value);
        } else if (sectorSelect && sectorSelect.value) {
            highlightSector(sectorSelect.value);
        }

        if (sectorSelect) {
            sectorSelect.addEventListener('change', () => {
                highlightSector(sectorSelect.value);
            });
        }

        const typeSelect = document.querySelector('select[name="type"]');
        if (typeSelect && ghostPin && ghostPin.classList.contains('actuator-pin')) {
            const showActuatorType = () => {
                const fertilizing = typeSelect.value === 'FERTILIZING';
                ghostPin.querySelector('i').className = fertilizing ? 'ri-seedling-line' : 'ri-drop-line';
                const neededSensor = fertilizing ? 'NIT' : 'HUM';
                document.querySelectorAll('.sensor-pin.reference').forEach(pin => {
                    pin.classList.toggle('faded', !!typeSelect.value && pin.dataset.sensorType !== neededSensor);
                });
            };
            typeSelect.addEventListener('change', showActuatorType);
            showActuatorType();
        }

        canvas.addEventListener('mousemove', function (e) {
            if (polyData.length === 0) return;
            const {x, y} = pctFromEvent(e);
            const hit = findSectorAt(x, y);
            if (hit) {
                canvas.style.cursor = 'crosshair';
                polygons.forEach(p => {
                    if (p === hit.el) {
                        p.classList.add('hover-target');
                    } else {
                        p.classList.remove('hover-target');
                    }
                });
            } else {
                canvas.style.cursor = 'not-allowed';
                polygons.forEach(p => p.classList.remove('hover-target'));
            }
        });

        canvas.addEventListener('mouseleave', function () {
            polygons.forEach(p => p.classList.remove('hover-target'));
        });

        canvas.addEventListener('click', function (e) {
            if (polyData.length === 0) return;
            const {x, y} = pctFromEvent(e);
            const hit = findSectorAt(x, y);

            if (!hit) {
                setHint('<i class="ri-error-warning-line"></i> Тут немає сектора. Натисніть всередині однієї з виділених областей.', 'error');
                return;
            }

            if (sectorSelect && sectorSelect.value !== hit.id) {
                sectorSelect.value = hit.id;
                sectorSelect.dispatchEvent(new Event('change', {bubbles: true}));
            }
            highlightSector(hit.id);

            if (offsetXInput) offsetXInput.value = x.toFixed(2);
            if (offsetYInput) offsetYInput.value = y.toFixed(2);
            showPin(x, y);

            const sectorName = hit.el.getAttribute('data-name') ||
                (sectorSelect ? sectorSelect.options[sectorSelect.selectedIndex].text : 'обраного сектора');
            setHint('<i class="ri-checkbox-circle-line"></i> ' + DEVICE_NAME + ' встановлено в секторі <strong>' + escapeHtml(sectorName) + '</strong>. Натисніть в іншому місці, щоб перемістити.', 'success');
        });
    }
});
