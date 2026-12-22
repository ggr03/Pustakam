/*
 * Pustakam (पुस्तकम्) — weather and clock in the status bar. Taken over from WWW-Xterm.
 *
 * Closed, it is one card that slides through your cities every 30 seconds (the dots under
 * it jump straight to a city). Click it and a popup opens: a tab per city, today's forecast
 * with animated icons, the city's local time, and a sky that follows its weather and
 * day/night. Cities are added at the bottom left of the popup; drag the tabs to reorder.
 *
 * Data: Open-Meteo (no API key), fetched by the browser. Cities and °C/°F are saved on the
 * server, so they follow you to every browser.
 */
const PustakamWeather = (() => {
    const CACHE_MS = 15 * 60 * 1000, SLIDE_MS = 30 * 1000, MAX_CITIES = 12;
    let I;                                               // PustakamWeatherIcons (not loaded in the offline app)
    let cities = [], units = 'metric', cache = {}, idx = 0, tab = 0, open = false;
    let slideTimer = null, popClock = null, geoTimer = null, geoResults = {}, dragIndex = null;
    let widget, slideBox, dotsBox, pop;

    // Still symbols for the closed card; the popup has the animated icons
    const EMOJI = [[[0], '☀️', '🌙'], [[1], '🌤️', '🌙'], [[2], '⛅', '☁️'], [[3], '☁️', '☁️'], [[45, 48], '🌫️', '🌫️'],
        [[51, 53, 55, 56, 57], '🌦️', '🌧️'], [[61, 63, 65, 66, 67, 80, 81, 82], '🌧️', '🌧️'],
        [[71, 73, 75, 77, 85, 86], '❄️', '❄️'], [[95, 96, 99], '⛈️', '⛈️']];
    const emojiFor = (code, isDay) => { const hit = EMOJI.find(([codes]) => codes.includes(code)); return hit ? hit[isDay ? 1 : 2] : '🌡️'; };

    function el(tag, className, text) {
        const n = document.createElement(tag);
        if (className) n.className = className;
        if (text !== undefined) n.textContent = text;
        return n;
    }
    const isNum = v => typeof v === 'number' && Number.isFinite(v);
    const key = c => `${c.lat.toFixed(3)},${c.lon.toFixed(3)}`;
    const shortName = c => (c.city || '').split(',')[0].trim();
    const metric = () => units !== 'imperial';
    const cToF = c => Math.round(c * 1.8 + 32);
    // The main unit first, the other one smaller after it
    const pair = (a, b) => (metric() ? [a, b] : [b, a]);
    const degrees = c => (isNum(c) ? pair(`${Math.round(c)}°C`, `${cToF(c)}°F`) : ['--', '']);
    const wind = k => (isNum(k) ? pair(`${Math.round(k)} km/h`, `${Math.round(k / 1.60934)} mph`) : ['--', '']);
    const clockOf = s => (typeof s === 'string' && s.length >= 16 ? s.slice(11, 16) : '--:--');
    const inZone = (c, how) => { try { return how(c.tz); } catch (e) { return ''; } };       // unknown time zone
    const localTime = c => inZone(c, timeZone => new Date().toLocaleTimeString('en-GB', { timeZone, hour: '2-digit', minute: '2-digit' }));
    const localDate = c => inZone(c, timeZone => `${new Date().toLocaleDateString('en-US', { timeZone, weekday: 'long' })}, ${new Intl.DateTimeFormat('en-CA', { timeZone, year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date())}`);
    const stillness = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    // ================================================================ data
    async function fetchWeather(c) {
        const cached = cache[key(c)];
        if (cached && Date.now() - cached.at < CACHE_MS) return cached.data;
        const place = `latitude=${c.lat}&longitude=${c.lon}&timezone=${encodeURIComponent(c.tz || 'auto')}`;
        try {
            const [w, a] = await Promise.all([
                fetch(`https://api.open-meteo.com/v1/forecast?${place}&current=temperature_2m,apparent_temperature,relative_humidity_2m,wind_speed_10m,wind_gusts_10m,uv_index,is_day,weather_code&daily=temperature_2m_max,temperature_2m_min,precipitation_probability_max,sunrise,sunset&forecast_days=1`),
                fetch(`https://air-quality-api.open-meteo.com/v1/air-quality?${place}&current=us_aqi`).catch(() => null)]);
            if (!w.ok) throw new Error(`HTTP ${w.status}`);
            const data = await w.json();
            data.airQuality = a && a.ok ? await a.json().catch(() => null) : null;
            cache[key(c)] = { data, at: Date.now() };
            return data;
        } catch (e) { return cached ? cached.data : null; }
    }

    const save = json => P.api('/api/weather/cities', { method: 'POST', json }).catch(() => P.toast('Could not save the weather settings', 'error'));

    // ================================================================ closed card
    function buildCard(c) {
        const card = el('div', 'ww-card sky'), text = el('span', 'ww-text');
        if (!c) {
            text.append(el('b', 'ww-name', 'Weather'), el('span', 'ww-line2', 'Click to add a city'));
            card.append(el('span', 'ww-icon', '🌍'), text);
            return card;
        }
        const icon = el('span', 'ww-icon', '⏳'), line2 = el('span', 'ww-line2', 'Loading…'), row = el('span', 'ww-row');
        row.append(el('b', 'ww-name', shortName(c)), el('small', 'ww-cc', c.cc || ''));
        text.append(row, line2);
        card.append(icon, text, el('span', 'ww-time', localTime(c)));
        fetchWeather(c).then(data => {
            if (!data || !data.current) { icon.textContent = '⚠️'; line2.textContent = 'Weather unavailable'; return; }
            const cur = data.current, isDay = cur.is_day === 1;
            icon.textContent = emojiFor(cur.weather_code, isDay);
            line2.textContent = `${degrees(cur.temperature_2m)[0]} · ${I.getCondition(cur.weather_code, isDay, cur.wind_speed_10m, cur.wind_gusts_10m).text}`;
            card.dataset.sky = I.skyTheme(cur.weather_code, isDay);
        });
        return card;
    }

    function showCity(i, animate) {
        const n = cities.length;
        idx = n ? ((i % n) + n) % n : 0;
        const card = buildCard(cities[idx]), old = slideBox.querySelector('.ww-card:not(.out)');
        if (old && animate && !stillness()) {
            old.classList.add('out'); card.classList.add('in'); slideBox.append(card);
            setTimeout(() => { old.remove(); card.classList.remove('in'); }, 600);
        } else slideBox.replaceChildren(card);
        dotsBox.replaceChildren(...(n < 2 ? [] : cities.map((c, j) => {
            const dot = el('button', `ww-dot${j === idx ? ' on' : ''}`);
            dot.type = 'button'; dot.title = shortName(c); dot.setAttribute('aria-label', `Show ${shortName(c)}`);
            dot.addEventListener('click', e => { e.stopPropagation(); showCity(j, true); startSlides(); });
            return dot;
        })));
    }

    function startSlides() {
        clearInterval(slideTimer);
        slideTimer = setInterval(() => {                 // stays put while the popup is open or nobody can see it
            if (!open && !document.hidden && cities.length > 1) showCity(idx + 1, true);
        }, SLIDE_MS);
    }

    // ================================================================ popup
    function openPopup() {
        open = true; tab = idx;
        pop.hidden = false; widget.classList.add('open'); widget.setAttribute('aria-expanded', 'true');
        renderPopup();
        popClock = setInterval(tickPopup, 1000);
        if (!cities.length) pop.querySelector('.wp-search input').focus();
    }
    function closePopup() {
        if (!open) return;
        open = false;
        pop.hidden = true; widget.classList.remove('open'); widget.setAttribute('aria-expanded', 'false');
        clearInterval(popClock); startSlides();
    }

    /** Tells the stylesheet where the chosen tab sits, so the panel's outline goes round it. */
    function alignTab() {
        const chosen = pop.querySelector('.wp-tab.on'), panel = pop.querySelector('.wp-panel');
        if (!panel) return;
        const p = panel.getBoundingClientRect(), t = chosen ? chosen.getBoundingClientRect() : { top: p.top, bottom: p.top };
        const inside = y => Math.min(p.height, Math.max(0, y - p.top));
        panel.style.setProperty('--tab-top', `${inside(t.top)}px`);
        panel.style.setProperty('--tab-bottom', `${inside(t.bottom)}px`);
    }
    function placePopup() {
        const r = widget.getBoundingClientRect();
        pop.style.left = `${Math.max(8, Math.min(r.left, window.innerWidth - pop.offsetWidth - 8))}px`;
        pop.style.bottom = `${window.innerHeight - r.top + 10}px`;
        pop.style.maxHeight = `${r.top - 18}px`;
        alignTab();
    }
    function tickPopup() {
        const c = cities[tab], t = pop.querySelector('.wp-time');
        if (c && t) { t.textContent = localTime(c); pop.querySelector('.wp-date').textContent = localDate(c); }
    }

    function metricRow(icon, title, value, second) {
        const row = el('div', 'wp-metric'), v = el('span', 'wp-metric-value', value);
        row.title = title;
        if (second) v.append(el('span', 'wp-sec', second));
        row.append(I.mcImg(icon, 'wp-metric-icon'), el('span', 'wp-sr', `${title}: `), v);
        return row;
    }
    function detail(label, value, second) {
        const d = el('div', 'wp-detail', `${label} `);
        d.append(el('b', '', value));
        if (second) d.append(el('span', 'wp-sec', second));
        return d;
    }

    function fillBody(body, c, data) {
        if (!data || !data.current) { body.replaceChildren(el('div', 'wp-note', 'Weather is unavailable right now.')); return; }
        const cur = data.current, day = data.daily || {}, isDay = cur.is_day === 1;
        const cond = I.getCondition(cur.weather_code, isDay, cur.wind_speed_10m, cur.wind_gusts_10m);
        pop.dataset.sky = I.skyTheme(cur.weather_code, isDay);

        const left = el('div', 'wp-left'), city = el('h3', 'wp-city', shortName(c)), main = el('div', 'wp-main');
        city.title = c.city;
        if (c.cc) city.append(el('small', '', ` (${c.cc})`));
        const [t1, t2] = degrees(cur.temperature_2m), temp = el('span', 'wp-temp', t1);
        if (t2) temp.append(el('span', 'wp-sec', t2));
        main.append(I.mcImg(cond.icon, 'wp-icon'), temp);
        const range = detail('High', degrees(day.temperature_2m_max?.[0])[0]);
        range.append(' · Low ', el('b', '', degrees(day.temperature_2m_min?.[0])[0]));
        const chance = day.precipitation_probability_max?.[0], rain = detail('Precipitation', isNum(chance) ? `${chance}%` : '--');
        rain.append(' chance today');
        left.append(city, el('div', 'wp-time', localTime(c)), el('div', 'wp-date', localDate(c)), main, el('div', 'wp-cond', cond.text),
            detail('Feels like', ...degrees(cur.apparent_temperature)), range, rain);

        const right = el('div', 'wp-right'), aqi = data.airQuality?.current?.us_aqi ?? null, uv = cur.uv_index;
        right.append(metricRow('humidity', 'Humidity', `${cur.relative_humidity_2m ?? '--'}%`),
            metricRow('wind', 'Wind speed', ...wind(cur.wind_speed_10m)),
            metricRow('uv-index', `UV index (${I.uvLabel(uv) || 'unknown'})`, isNum(uv) ? uv.toFixed(1) : '--'),
            metricRow('smoke', `Air quality, US AQI (${I.aqiLabel(aqi) || 'unknown'})`, String(aqi ?? '--')),
            metricRow('sunrise', 'Sunrise', clockOf(day.sunrise?.[0])), metricRow('sunset', 'Sunset', clockOf(day.sunset?.[0])));
        body.replaceChildren(left, right);
    }

    /** Fills the panel for the chosen city; leaves the search box alone. */
    function refreshBody() {
        const body = pop.querySelector('.wp-body'), c = cities[tab];
        if (!c) { delete pop.dataset.sky; body.replaceChildren(el('div', 'wp-note', 'No cities yet. Search for one below.')); placePopup(); return; }
        if (!body.childElementCount) body.append(el('div', 'wp-note', 'Fetching weather…'));
        fetchWeather(c).then(data => { if (open && cities[tab] === c && body.isConnected) { fillBody(body, c, data); placePopup(); } });
    }

    function choose(i) { tab = i; showCity(i, false); renderPopup(); }
    function changed(i) { save({ cities }); choose(Math.min(i, Math.max(0, cities.length - 1))); }

    function buildTab(c, i) {
        const t = el('div', `wp-tab${i === tab ? ' on' : ''}`), x = el('button', 'wp-tab-x', '×');
        t.draggable = true; t.tabIndex = 0; t.title = `${c.city} — drag to reorder`;
        t.setAttribute('role', 'tab'); t.setAttribute('aria-selected', String(i === tab));
        x.type = 'button'; x.title = `Remove ${shortName(c)}`; x.setAttribute('aria-label', x.title);
        x.addEventListener('click', e => { e.stopPropagation(); const chosen = cities[tab]; cities.splice(i, 1); changed(cities.includes(chosen) ? cities.indexOf(chosen) : i); });
        t.append(el('span', 'wp-tab-name', shortName(c)), x);
        t.addEventListener('click', () => choose(i));
        t.addEventListener('keydown', e => { if (e.target === t && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); choose(i); pop.querySelector('.wp-tab.on').focus(); } });
        t.addEventListener('dragstart', e => { dragIndex = i; e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', shortName(c)); setTimeout(() => t.classList.add('dragging'), 0); });
        t.addEventListener('dragend', () => { dragIndex = null; t.classList.remove('dragging'); });
        t.addEventListener('dragover', e => { if (dragIndex !== null) { e.preventDefault(); t.classList.add('drag-over'); } });
        t.addEventListener('dragleave', () => t.classList.remove('drag-over'));
        t.addEventListener('drop', e => {
            e.preventDefault();
            if (dragIndex === null || dragIndex === i) return;
            const chosen = cities[tab]; cities.splice(i, 0, ...cities.splice(dragIndex, 1)); dragIndex = null;
            changed(cities.indexOf(chosen));
        });
        return t;
    }

    function renderPopup() {
        const side = el('div', `wp-side${cities.length > 6 ? ' many' : ''}`), panel = el('div', 'wp-panel'), layout = el('div', 'wp-layout');
        side.setAttribute('role', 'tablist'); side.setAttribute('aria-label', 'Cities'); side.addEventListener('scroll', alignTab);
        side.append(...cities.map(buildTab));
        const sw = el('div', 'wp-units');
        for (const [value, label, title] of [['metric', '°C', 'Celsius first'], ['imperial', '°F', 'Fahrenheit first']]) {
            const b = el('button', units === value ? 'on' : '', label);
            b.type = 'button'; b.title = title; b.setAttribute('aria-pressed', String(units === value));
            b.addEventListener('click', () => { units = value; save({ units }); choose(tab); });
            sw.append(b);
        }
        panel.setAttribute('role', 'tabpanel'); panel.append(sw, el('div', 'wp-body'));
        layout.append(side, panel);

        const foot = el('div', 'wp-foot'), search = el('div', 'wp-search'), input = el('input'), list = el('datalist');
        input.type = 'text'; input.placeholder = '🌍 Add city…'; input.autocomplete = 'off'; input.setAttribute('aria-label', 'Add a city');
        list.id = 'wp-city-list'; input.setAttribute('list', list.id);
        search.append(input, list); wireSearch(input, list);
        foot.append(search, el('span', 'wp-credit', 'Open-Meteo'));
        pop.replaceChildren(layout, foot);
        refreshBody(); placePopup();
        side.querySelector('.on')?.scrollIntoView({ block: 'nearest' }); alignTab();
    }

    // ================================================================ adding a city
    function wireSearch(input, list) {
        input.addEventListener('input', () => {
            const q = input.value.trim(), picked = geoResults[q.toLowerCase()];
            clearTimeout(geoTimer);
            if (picked) addCity(picked);
            else if (q.length >= 2) geoTimer = setTimeout(() => geocode(q, list), 300);
        });
        input.addEventListener('keydown', e => {
            if (e.key !== 'Enter') return;
            e.preventDefault();
            const q = input.value.trim().toLowerCase(), hit = q && (geoResults[q] || Object.entries(geoResults).find(([k]) => k.startsWith(q))?.[1]);
            if (hit) addCity(hit); else if (q) P.toast('Pick a city from the suggestions list', 'warn');
        });
    }
    async function geocode(q, list) {
        try {
            const d = await (await fetch(`https://geocoding-api.open-meteo.com/v1/search?name=${encodeURIComponent(q)}&count=10&language=en&format=json`)).json();
            geoResults = {};
            list.replaceChildren(...(d.results || []).filter(x => x.timezone).map(x => {
                const city = [x.name, x.admin1, x.country].filter(Boolean).join(', ');
                geoResults[city.toLowerCase()] = { city, country: x.country || '', cc: x.country_code || '', tz: x.timezone, lat: x.latitude, lon: x.longitude };
                return Object.assign(el('option'), { value: city });
            }));
        } catch (e) { /* no connection: try again later */ }
    }
    function addCity(c) {
        if (cities.some(x => key(x) === key(c))) { P.toast(`${shortName(c)} is already there`, 'warn'); return; }
        if (cities.length >= MAX_CITIES) { P.toast(`Up to ${MAX_CITIES} cities can be shown`, 'warn'); return; }
        geoResults = {};
        cities.push(c); changed(cities.length - 1);
    }

    // ================================================================ start
    function tickClock() {
        const now = new Date();
        document.getElementById('sb-date-day').textContent = P.isoDate(now);
        document.getElementById('sb-date-time').textContent = now.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' });
        const t = slideBox?.querySelector('.ww-card:not(.out) .ww-time');
        if (t && cities[idx]) t.textContent = localTime(cities[idx]);
    }

    function init(saved, savedUnits) {
        tickClock(); setInterval(tickClock, 15000);
        if (P.offline()) return;                         // needs a connection
        I = PustakamWeatherIcons;
        cities = (Array.isArray(saved) ? saved : []).filter(c => c && c.city && isNum(c.lat) && isNum(c.lon));
        units = savedUnits === 'imperial' ? 'imperial' : 'metric';
        widget = document.getElementById('weather-widget'); pop = document.getElementById('weather-pop');
        slideBox = el('div', 'ww-slide'); dotsBox = el('div', 'ww-dots'); widget.append(slideBox, dotsBox);
        showCity(0, false); startSlides();
        widget.addEventListener('click', () => (open ? closePopup() : openPopup()));
        widget.addEventListener('keydown', e => { if (e.target === widget && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); widget.click(); } });
        // the path of the click, because the clicked element may have been drawn anew since
        document.addEventListener('click', e => { if (open && !e.composedPath().some(n => n === pop || n === widget)) closePopup(); });
        document.addEventListener('keydown', e => { if (e.key === 'Escape' && open) { e.preventDefault(); closePopup(); widget.focus(); } });
        window.addEventListener('resize', () => { if (open) placePopup(); });
        setInterval(() => { showCity(idx, false); if (open) refreshBody(); }, CACHE_MS + 1000);
    }

    return { init };
})();
