export async function submitResult(result) {
    const runId = new URL(location.href).searchParams.get('run');
    if (runId === null) return;
    if (!/^[a-f0-9]{32}$/.test(runId)) throw new Error('测试编号无效');
    const response = await fetch('/results/' + runId, {
        method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({runId, page: location.pathname, result, userAgent: navigator.userAgent,
            viewport: [innerWidth, innerHeight], dpr: devicePixelRatio})
    });
    if (!response.ok) throw new Error('无法保存验收记录，HTTP ' + response.status);
}
