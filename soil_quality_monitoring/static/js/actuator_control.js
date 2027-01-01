document.addEventListener('DOMContentLoaded', function () {
    const canvas = document.getElementById('farmMap');
    const overlay = document.getElementById('actuator-modal-overlay');
    if (!canvas || !overlay) return;

    const ICONS = {IRRIGATION: 'ri-drop-line', FERTILIZING: 'ri-seedling-line'};
    const BADGES = {running: 'badge-active', idle: 'badge-idle', offline: 'badge-offline'};

    const durationInput = document.getElementById('am-duration');
    const startBtn = document.getElementById('am-start');
    const stopBtn = document.getElementById('am-stop');
    const hint = document.getElementById('am-hint');
    const errorBox = document.getElementById('am-error');
    const canControl = startBtn !== null;

    let actuators = [];
    let openId = null;
    let timer = null;

    function byId(id) {
        return actuators.find(a => a.id === id);
    }

    function formatTime(iso) {
        if (!iso) return '—';
        return new Date(iso).toLocaleString('uk-UA', {
            day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit',
        });
    }

    function stateText(a) {
        if (a.state === 'offline') return a.status_display;
        if (a.stopping) return 'Зупиняється…';
        if (a.active_command && a.active_command.status === 'PENDING') return 'Запускається…';
        return a.state === 'running' ? 'Працює' : 'Готовий';
    }

    function drawMarkers() {
        canvas.querySelectorAll('.actuator-pin').forEach(pin => pin.remove());
        actuators.filter(a => !a.valve_id).forEach(a => {
            const pin = document.createElement('div');
            pin.className = 'actuator-pin ' + a.state;
            pin.style.left = a.x + '%';
            pin.style.top = a.y + '%';
            pin.title = `${a.serial} — ${stateText(a)}`;
            const icon = document.createElement('i');
            icon.className = ICONS[a.type];
            pin.appendChild(icon);
            const doser = byId(a.doser_id);
            if (doser) {
                const badge = document.createElement('span');
                badge.className = 'doser-badge ' + doser.state;
                badge.title = `${doser.serial} — ${stateText(doser)}`;
                badge.innerHTML = '<i class="ri-flask-line"></i>';
                badge.addEventListener('click', e => { e.stopPropagation(); openModal(doser.id); });
                pin.appendChild(badge);
                pin.title += ` · дозатор ${doser.serial}`;
            }
            pin.addEventListener('click', e => { e.stopPropagation(); openModal(a.id); });
            canvas.appendChild(pin);
        });
    }

    function durationText(c) {
        if (c.worked === null) return `на ${c.duration} хв`;
        const worked = c.worked === 0 ? 'працював менше хвилини' : `працював ${c.worked} хв`;
        return `${worked} · ${formatAmount(c.amount)} л`;
    }

    function formatAmount(amount) {
        return Number(amount).toLocaleString('uk-UA', {maximumFractionDigits: 1});
    }

    function renderCommands(commands) {
        const list = document.getElementById('am-commands');
        list.replaceChildren();
        if (commands.length === 0) {
            const p = document.createElement('p');
            p.className = 'no-sensors';
            p.textContent = 'Команд ще не було.';
            list.appendChild(p);
            return;
        }
        commands.forEach(c => {
            const item = document.createElement('div');
            item.className = 'sensor-item';
            const info = document.createElement('div');
            info.className = 'sensor-info';
            const textWrap = document.createElement('div');
            const status = document.createElement('strong');
            status.textContent = c.status_display;
            const details = document.createElement('span');
            details.textContent = `${formatTime(c.created_at)} · ${c.who} · ${durationText(c)}`;
            textWrap.append(status, details);
            info.appendChild(textWrap);
            const reason = document.createElement('span');
            reason.className = 'sensor-status';
            reason.textContent = c.stop_reason;
            item.append(info, reason);
            list.appendChild(item);
        });
    }

    function renderModal() {
        const a = byId(openId);
        if (!a) {
            closeModal();
            return;
        }
        document.getElementById('am-serial').textContent = a.serial;
        const badge = document.getElementById('am-state');
        badge.textContent = stateText(a);
        badge.className = 'badge ' + BADGES[a.state];
        document.getElementById('am-type').textContent = a.type_display;
        document.getElementById('am-sector').textContent = a.sector;
        document.getElementById('am-mode').textContent = a.mode_display;
        document.getElementById('am-last-seen').textContent = formatTime(a.last_seen_at);

        const running = document.getElementById('am-running');
        const command = a.active_command;
        running.textContent = command
            ? `Запущено ${formatTime(command.executed_at || command.created_at)} на ${command.duration} хв · ${command.who}`
            : '';
        running.style.display = command ? '' : 'none';

        if (canControl) {
            durationInput.max = a.max_duration;
            startBtn.style.display = command ? 'none' : '';
            stopBtn.style.display = command ? '' : 'none';
            durationInput.disabled = Boolean(command);
            startBtn.disabled = a.state === 'offline';
            stopBtn.disabled = a.stopping;
            if (a.status === 'FAULTY') {
                hint.textContent = 'Актуатор несправний. Після ремонту адміністратор поверне його в роботу на сторінці «Актуатори».';
            } else if (a.state === 'offline' && !command) {
                hint.textContent = "Актуатор не на зв'язку, запустити його зараз не можна.";
            } else if (a.valve_id) {
                hint.textContent = `Від 1 до ${a.max_duration} хв. Разом із дозатором увімкнеться полив цієї зони, якщо він зараз не працює.`;
            } else if (a.mode === 'AUTOMATIC') {
                hint.textContent = 'Актуатор працює в автоматичному режимі: ручний запуск треба буде підтвердити.';
            } else {
                hint.textContent = `Від 1 до ${a.max_duration} хв.`;
            }
        }

        const linked = byId(a.valve_id || a.doser_id);
        const link = document.getElementById('am-link');
        link.style.display = linked ? '' : 'none';
        if (linked) {
            const role = a.valve_id ? 'Встановлено на клапані' : 'Дозатор добрив';
            document.getElementById('am-link-text').textContent = `${role}: ${linked.serial} · ${stateText(linked)}`;
            document.getElementById('am-link-open').onclick = () => openModal(linked.id);
        }

        const advice = document.getElementById('am-advice');
        advice.textContent = a.advice;
        advice.style.display = a.advice ? '' : 'none';

        renderCommands(a.commands);
    }

    async function refresh() {
        clearTimeout(timer);
        try {
            const response = await fetch('/actuators/state');
            if (response.ok) {
                actuators = (await response.json()).actuators;
                drawMarkers();
                if (openId !== null) renderModal();
            }
        } catch (error) {
            console.error('Не вдалося оновити актуатори:', error);
        }
        timer = setTimeout(refresh, openId !== null ? 5000 : 30000);
    }

    function showError(message) {
        errorBox.textContent = message;
        errorBox.style.display = message ? '' : 'none';
    }

    function openModal(id) {
        openId = id;
        if (canControl) {
            durationInput.value = Math.min(10, byId(id).max_duration);
            showError('');
        }
        renderModal();
        overlay.classList.add('active');
        refresh();
    }

    function closeModal() {
        openId = null;
        overlay.classList.remove('active');
    }

    async function sendCommand(action, confirmHumidity = false) {
        const a = byId(openId);
        const body = new FormData();
        if (confirmHumidity) body.append('confirm_humidity', 'true');
        if (action === 'start') {
            if (a.mode === 'AUTOMATIC' && !confirm(`${a.serial} працює в автоматичному режимі. Запустити вручну?`)) {
                return;
            }
            body.append('duration', durationInput.value);
            body.append('confirm', 'true');
        }

        startBtn.disabled = stopBtn.disabled = true;
        showError('');
        try {
            const response = await fetch(`/actuators/${a.id}/${action}`, {
                method: 'POST',
                body: body,
                headers: {'X-CSRFToken': overlay.querySelector('[name=csrfmiddlewaretoken]').value},
            });
            const data = await response.json();
            if (response.status === 409 && data.confirm) {
                if (confirm(data.confirm)) return sendCommand(action, true);
                startBtn.disabled = stopBtn.disabled = false;
                return;
            }
            if (!response.ok) showError(data.error);
        } catch (error) {
            showError("Немає зв'язку із сервером.");
        }
        refresh();
    }

    if (canControl) {
        startBtn.addEventListener('click', () => sendCommand('start'));
        stopBtn.addEventListener('click', () => sendCommand('stop'));
    }
    document.getElementById('am-close').addEventListener('click', closeModal);
    overlay.addEventListener('click', e => { if (e.target === overlay) closeModal(); });

    refresh();
});
