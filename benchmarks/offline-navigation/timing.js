window.addEventListener('load', () => setTimeout(async () => {
    const params = new URLSearchParams(location.search);
    const entry = performance.getEntriesByType?.('navigation')[0];
    const clock = entry || performance.timing;
    const origin = entry ? entry.startTime : clock?.navigationStart;
    const fields = ['fetchStart', 'domainLookupStart', 'domainLookupEnd', 'connectStart',
        'connectEnd', 'requestStart', 'responseStart', 'responseEnd', 'domInteractive',
        'domContentLoadedEventStart', 'domContentLoadedEventEnd', 'domComplete',
        'loadEventStart', 'loadEventEnd'];
    const timing = {};
    for (const field of fields) {
        const value = clock?.[field];
        timing[field] = Number.isFinite(value) && Number.isFinite(origin) && value >= origin
            ? value - origin : null;
    }
    const type = entry ? entry.type : (performance.navigation?.type === 0 ? 'navigate' : 'other');
    const milestones = ['responseStart', 'responseEnd', 'domInteractive',
        'domContentLoadedEventEnd', 'loadEventEnd'].map(field => timing[field]);
    const valid = type === 'navigate' && timing.loadEventEnd > 0 &&
        milestones.every((value, index) => value !== null && (!index || value >= milestones[index - 1]));
    const record = {browser: params.get('browser'), pair: params.get('pair'),
        page: location.pathname.slice(1, -5), api: entry ? 'L2' : (clock ? 'L1' : null),
        type, valid, timing, userAgent: navigator.userAgent, viewport: [innerWidth, innerHeight]};
    if (params.has('run')) record.runId = params.get('run');
    try {
        const response = await fetch('/result', {method: 'POST',
            headers: {'Content-Type': 'application/json'}, body: JSON.stringify(record)});
        if (!response.ok) throw new Error('HTTP ' + response.status);
        document.title = (valid ? '已记录 · ' : '无效样本 · ') + document.title;
    } catch (error) {
        document.title = '记录失败 · ' + error.message;
    }
    if (params.get('warm') === '1' && /^[a-f0-9]{32}$/.test(record.runId)) {
        for (let attempt = 0; attempt < 600; ++attempt) {
            const reply = await fetch('/return/' + record.runId, {cache:'no-store'});
            if (await reply.text() === 'return') { history.back(); break; }
            await new Promise(resolve => setTimeout(resolve, 500));
        }
    }
}, 0), {once: true});
